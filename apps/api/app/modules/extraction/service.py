"""EXT 服务层：Retriever 实现 + 模块单例出口。

DbRetriever（coarse-to-fine）：库内存在文档逻辑树时，先在 section 摘要向量上
定位 top-m 子树（少量候选），再只对命中子树叶节点挂接的 chunk 精排；无树的
文档（历史数据/树构建失败）自动并入候选，行为与扁平检索一致。库内无向量或
embed 失败时退化为关键词计分，保证检索端点始终可用且不强制产生云调用。
Demo/fixtures 规模在 Python 侧计算，sqlite/pg 行为一致；量大后可切 pgvector SQL 排序。
"""

from __future__ import annotations

import math

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.ai_gateway import AiGateway, UsageContext, get_ai_gateway
from app.core.db import async_session_maker
from app.core.schemas import Chunk as ChunkSchema
from app.models import Chunk, ChunkTreeNode

from .optimize import LlmContextCompressor, RuleImageGate

# 定位阶段保留的子树数
LOCATE_TOP_M = 3

# 默认检索的 kind 集合：排除 qa，避免「用过去的问题回答当前问题」的自引用
DEFAULT_SEARCH_KINDS = ("concept", "example", "exam_question")


def to_chunk_schema(row: Chunk) -> ChunkSchema:
    return ChunkSchema(
        id=row.id,
        kb_id=row.kb_id,
        doc_id=row.doc_id,
        readable_md=row.readable_md,
        summary=row.summary,
        anchors=row.anchors or [],
        image_refs=row.image_refs or [],
        kind=row.kind,
        token_len=row.token_len,
    )


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return -1.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else -1.0


def _keyword_score(row: Chunk, query: str) -> float:
    text = f"{row.readable_md}\n{row.summary}".lower()
    terms = [t for t in query.lower().split() if t] or ([query.lower()] if query else [])
    return float(sum(text.count(t) for t in terms))


def _descendant_chunk_ids(
    located: list[ChunkTreeNode], nodes: list[ChunkTreeNode]
) -> set[str]:
    """收集命中节点子树下所有 leaf 挂接的 chunk id。"""
    children_of: dict[str | None, list[ChunkTreeNode]] = {}
    for node in nodes:
        children_of.setdefault(node.parent_id, []).append(node)
    chunk_ids: set[str] = set()
    stack = list(located)
    seen: set[str] = set()
    while stack:
        node = stack.pop()
        if node.id in seen:
            continue
        seen.add(node.id)
        if node.level == "leaf":
            chunk_ids.update(node.chunk_refs or [])
        stack.extend(children_of.get(node.id, []))
    return chunk_ids


class DbRetriever:
    """实现 core.protocols.Retriever。"""

    def __init__(
        self,
        session_factory: async_sessionmaker = async_session_maker,
        gateway: AiGateway | None = None,
    ) -> None:
        self._sf = session_factory
        self._gateway = gateway or get_ai_gateway()

    async def _embed_query(self, kb_id: str, query: str) -> list[float] | None:
        try:
            response = await self._gateway.embed(
                [query], usage=UsageContext(kb_id=kb_id, module="extraction")
            )
            data = getattr(response, "data", None) or (
                response.get("data", []) if isinstance(response, dict) else []
            )
            first = data[0] if data else {}
            vector = list(
                getattr(first, "embedding", None)
                or (first.get("embedding") if isinstance(first, dict) else [])
            )
            return vector or None
        except Exception:
            return None  # 降级为关键词

    async def locate(
        self, kb_id: str, query_vec: list[float], nodes: list[ChunkTreeNode], m: int = LOCATE_TOP_M
    ) -> list[ChunkTreeNode]:
        """定位阶段：在 section 摘要向量上取 top-m 子树（无 section 时退到 doc 根）。"""
        pool = [n for n in nodes if n.level == "section" and n.embedding is not None]
        if not pool:
            pool = [n for n in nodes if n.level == "doc" and n.embedding is not None]
        scored = [(_cosine(list(n.embedding), query_vec), n) for n in pool]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [n for _, n in scored[:m]]

    async def search(
        self, kb_id: str, query: str, k: int, kinds: list[str] | None = None
    ) -> list[ChunkSchema]:
        # kinds=None → 默认集合（排除 qa）；显式传入（含 ["qa"]）→ 严格按传入过滤
        effective_kinds = list(kinds) if kinds is not None else list(DEFAULT_SEARCH_KINDS)
        async with self._sf() as session:
            stmt = select(Chunk).where(
                Chunk.kb_id == kb_id, Chunk.kind.in_(effective_kinds)
            )
            rows = list((await session.execute(stmt)).scalars())
            stmt = select(ChunkTreeNode).where(ChunkTreeNode.kb_id == kb_id)
            nodes = list((await session.execute(stmt)).scalars())
        if not query:
            return [to_chunk_schema(r) for r in rows[:k]]

        has_vectors = any(r.embedding is not None for r in rows) or any(
            n.embedding is not None for n in nodes
        )
        query_vec = await self._embed_query(kb_id, query) if has_vectors else None

        # ① 定位：命中子树内的 chunk + 无树文档的全部 chunk（历史数据兜底）
        candidates = rows
        if query_vec and nodes:
            located = await self.locate(kb_id, query_vec, nodes)
            if located:
                scoped = _descendant_chunk_ids(located, nodes)
                tree_doc_ids = {n.doc_id for n in nodes}
                candidates = [
                    r for r in rows if r.id in scoped or r.doc_id not in tree_doc_ids
                ]
                if not candidates:
                    candidates = rows  # 定位落空保底回全量

        # ② 读取：候选内精排（向量优先，关键词兜底）
        if query_vec:
            scored = [
                (_cosine(list(r.embedding), query_vec), r)
                for r in candidates
                if r.embedding is not None
            ]
            scored += [
                (-0.5 + _keyword_score(r, query) * 1e-3, r)
                for r in candidates
                if r.embedding is None
            ]
        else:
            scored = [(_keyword_score(r, query), r) for r in candidates]
            if not any(s > 0 for s, _ in scored):
                scored = [(0.0, r) for r in candidates]  # 无命中时保底返回（stub 兼容行为）
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [to_chunk_schema(r) for _, r in scored[:k]]


_retriever = DbRetriever()
_image_gate = RuleImageGate()
_compressor = LlmContextCompressor()


def get_retriever() -> DbRetriever:
    return _retriever


def get_image_gate() -> RuleImageGate:
    return _image_gate


def get_compressor() -> LlmContextCompressor:
    return _compressor
