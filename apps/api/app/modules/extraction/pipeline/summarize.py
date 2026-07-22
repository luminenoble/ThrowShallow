"""树节点层级摘要 stage（RAPTOR 式自底向上）+ 节点向量化。

leaf 摘要由 chunk summary 拼接（0 次 LLM）；section/doc 层每节点一次便宜 LLM
汇总子节点摘要，失败降级为拼接截断。全部节点摘要批量 embed，供检索期
在摘要向量上先定位子树。
"""

from __future__ import annotations

from sqlalchemy import select

from app.models import Chunk, ChunkTreeNode

from .base import IngestContext
from .embed import _vectors_of
from .util import message_content

CHILD_INPUT_CHARS = 3000
LEAF_SUMMARY_CHARS = 800
EMBED_BATCH = 32

SUMMARY_PROMPT = (
    "请为资料的一个章节生成层级摘要：综合下列子节摘要，用 3–5 句话概括本章节的"
    "核心知识点与结构，输出纯文本（不要列表、不要解释）。"
)


async def _llm_summary(ctx: IngestContext, title: str, children_text: str) -> str:
    try:
        response = await ctx.gateway.complete(
            "rewrite",
            [
                {
                    "role": "user",
                    "content": (
                        f"{SUMMARY_PROMPT}\n章节标题：{title}\n\n"
                        f"{children_text[:CHILD_INPUT_CHARS]}"
                    ),
                }
            ],
            usage=ctx.usage,
        )
        text = message_content(response).strip()
        if text:
            return text
    except Exception:
        pass
    return children_text[:LEAF_SUMMARY_CHARS]  # 降级：拼接截断


def _depth_order(nodes: list[ChunkTreeNode]) -> list[ChunkTreeNode]:
    """按深度从深到浅排序（子节点先于父节点被汇总）。"""
    by_id = {n.id: n for n in nodes}

    def depth(node: ChunkTreeNode) -> int:
        d = 0
        cur = node
        while cur.parent_id is not None and cur.parent_id in by_id:
            cur = by_id[cur.parent_id]
            d += 1
        return d

    return sorted(nodes, key=depth, reverse=True)


async def stage_summarize(ctx: IngestContext) -> dict:
    async with ctx.session_factory() as session:
        stmt = select(ChunkTreeNode).where(ChunkTreeNode.doc_id == ctx.doc_id)
        nodes = list((await session.execute(stmt)).scalars())
        stmt = select(Chunk).where(Chunk.doc_id == ctx.doc_id)
        chunk_summary = {c.id: c.summary for c in (await session.execute(stmt)).scalars()}

    if not nodes:
        return {"summarized": 0, "skipped": "no_tree"}
    root = next((n for n in nodes if n.level == "doc"), None)
    if root is not None and root.summary_md and root.embedding is not None:
        return {"summarized": 0, "skipped": "already_summarized"}  # 幂等

    children_of: dict[str | None, list[ChunkTreeNode]] = {}
    for node in nodes:
        children_of.setdefault(node.parent_id, []).append(node)
    for siblings in children_of.values():
        siblings.sort(key=lambda n: n.seq)

    llm_calls = 0
    summaries: dict[str, str] = {}
    for node in _depth_order(nodes):
        if node.level == "leaf":
            parts = [chunk_summary.get(cid, "") for cid in (node.chunk_refs or [])]
            summaries[node.id] = "\n".join(p for p in parts if p)[:LEAF_SUMMARY_CHARS]
        else:
            children = children_of.get(node.id, [])
            child_text = "\n".join(
                f"- {c.title}：{summaries.get(c.id, '')}" for c in children
            )
            if not child_text.strip():
                summaries[node.id] = node.title
                continue
            summaries[node.id] = await _llm_summary(ctx, node.title, child_text)
            llm_calls += 1

    # 批量向量化（标题 + 摘要）并落库
    ordered = [n for n in nodes]
    embedded = 0
    for start in range(0, len(ordered), EMBED_BATCH):
        batch = ordered[start : start + EMBED_BATCH]
        inputs = [f"{n.title}\n{summaries.get(n.id, n.title)}" for n in batch]
        response = await ctx.gateway.embed(inputs, usage=ctx.usage)
        vectors = _vectors_of(response)
        async with ctx.session_factory() as session:
            for node, vector in zip(batch, vectors, strict=False):
                row = await session.get(ChunkTreeNode, node.id)
                row.summary_md = summaries.get(node.id, "")
                if vector:
                    row.embedding = vector
                    embedded += 1
            await session.commit()
    return {"summarized": len(nodes), "embedded": embedded, "llm_calls": llm_calls}
