"""问题摄取迷你管线：用户问题 / AI 自主提问 → 可检索的 kind=qa Chunk。

对称于 `/internal/compress`，但跳过 normalize/ocr/images：改写为问题卡片 → embed →
按 cited_chunk_ids 继承并去重 anchors → 用问题向量定位所属 ChunkTree section 挂载。
契约见 `docs/develop/qa-ingest.md`；幂等/校验/降级规则同步在该文档。
"""

from __future__ import annotations

import hashlib
import json
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ai_gateway import AiGateway, UsageContext, get_ai_gateway
from app.core.config import get_settings
from app.core.db import new_uuid
from app.core.errors import ConflictError, PipelineError
from app.models import Chunk, ChunkTreeNode

from .pipeline.embed import _vectors_of
from .pipeline.util import estimate_tokens, message_content
from .service import _cosine

# 提示词含「问题卡片」关键词，供测试 Mock 路由
REWRITE_PROMPT = (
    "把用户的问题规整为一张可检索的问题卡片：用简洁 Markdown 复述问题及其关注点，"
    "不要给出答案。\n问题："
)
logger = logging.getLogger(__name__)


def payload_hash(text: str, kind: str, cited: list[str]) -> str:
    """幂等载荷指纹：文本 + kind + 去序引用集合。"""
    canonical = json.dumps(
        {"text": text, "kind": kind, "cited": sorted(cited)},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _validate_citations(
    session: AsyncSession, kb_id: str, cited_ids: list[str]
) -> list[Chunk]:
    if not cited_ids:
        return []
    rows = list(
        (await session.execute(select(Chunk).where(Chunk.id.in_(cited_ids)))).scalars()
    )
    found = {r.id for r in rows}
    if any(cid not in found for cid in cited_ids) or any(r.kb_id != kb_id for r in rows):
        raise PipelineError(
            "引用的 Chunk 不存在或不属于该知识库", code="INGEST_INVALID_CITATION"
        )
    return rows


def _dedup_anchors(cited_rows: list[Chunk]) -> list[dict]:
    """继承被引用 chunk 的 anchors 并按 (doc_id, page_no, bbox, quote) 去重。"""
    seen: set = set()
    out: list[dict] = []
    for row in cited_rows:
        for anchor in row.anchors or []:
            key = (
                anchor.get("doc_id"),
                anchor.get("page_no"),
                tuple(anchor.get("bbox") or []),
                anchor.get("quote"),
            )
            if key not in seen:
                seen.add(key)
                out.append(anchor)
    return out


async def _rewrite(gateway: AiGateway, text: str, usage: UsageContext) -> str:
    try:
        response = await gateway.complete(
            "rewrite", [{"role": "user", "content": REWRITE_PROMPT + text}], usage=usage
        )
        return message_content(response).strip() or text
    except Exception:
        return text  # 改写是增强项，失败降级为原问题文本（embedding 才是硬门槛）


async def _embed(gateway: AiGateway, text: str, usage: UsageContext) -> list[float]:
    try:
        response = await gateway.embed([text], usage=usage)
        vectors = _vectors_of(response)
        if vectors and vectors[0]:
            return vectors[0]
    except Exception as exc:
        if not get_settings().qa_use_fixture:
            raise PipelineError(
                "问题向量化失败，原问答已保留", code="PIPELINE_INGEST_FAILED"
            ) from exc
        logger.warning("fixture 模式 embedding 不可用，使用确定性本地向量")
        return _fixture_embedding(text, get_settings().embed_dim)
    raise PipelineError("问题向量化失败，原问答已保留", code="PIPELINE_INGEST_FAILED")


def _fixture_embedding(text: str, dim: int) -> list[float]:
    """仅用于默认 Demo 的确定性向量；生产模式不启用。"""

    values: list[float] = []
    counter = 0
    while len(values) < dim:
        digest = hashlib.sha256(f"{counter}:{text}".encode()).digest()
        values.extend((byte / 127.5) - 1.0 for byte in digest)
        counter += 1
    return values[:dim]


async def _locate_section(
    session: AsyncSession, kb_id: str, vector: list[float]
) -> tuple[str | None, float]:
    stmt = select(ChunkTreeNode).where(
        ChunkTreeNode.kb_id == kb_id,
        ChunkTreeNode.level == "section",
        ChunkTreeNode.embedding.is_not(None),
    )
    nodes = list((await session.execute(stmt)).scalars())
    best: ChunkTreeNode | None = None
    best_score = -1.0
    for node in nodes:
        score = _cosine(list(node.embedding), vector)
        if score > best_score:
            best_score, best = score, node
    if best is None:
        return None, 0.0
    return best.id, best_score


async def ingest_question(
    session: AsyncSession, body, gateway: AiGateway | None = None
) -> tuple[Chunk, bool, float]:
    """返回 (chunk, created, attach_score)。幂等：同键同载荷回既有；同键异载荷 409。"""
    gateway = gateway or get_ai_gateway()
    usage = UsageContext(kb_id=body.kb_id, module="extraction")
    phash = payload_hash(body.text, body.kind, body.provenance.cited_chunk_ids)

    existing = (
        await session.execute(
            select(Chunk).where(
                Chunk.kb_id == body.kb_id,
                Chunk.idempotency_key == body.idempotency_key,
            )
        )
    ).scalars().first()
    if existing is not None:
        if existing.source_hash != phash:
            raise ConflictError("幂等键已存在但载荷不同", code="IDEMPOTENCY_CONFLICT")
        return existing, False, 0.0

    cited_rows = await _validate_citations(session, body.kb_id, body.provenance.cited_chunk_ids)
    anchors = _dedup_anchors(cited_rows)
    readable = await _rewrite(gateway, body.text, usage)
    vector = await _embed(gateway, f"{body.text}\n{readable}", usage)
    section_id, score = await _locate_section(session, body.kb_id, vector)

    chunk = Chunk(
        id=new_uuid(),
        kb_id=body.kb_id,
        doc_id=None,  # 问题不属于某文档，来源经 anchors[].doc_id 表达
        readable_md=readable,
        summary=body.text[:200],
        anchors=anchors,
        image_refs=[],
        kind=body.kind,
        token_len=estimate_tokens(readable),
        embedding=vector,
        origin=body.provenance.origin,
        idempotency_key=body.idempotency_key,
        source_hash=phash,
        qa_thread_id=body.provenance.thread_id,
        qa_message_id=body.provenance.message_id,
        qa_answer_message_id=body.provenance.answer_message_id,
        section_id=section_id,
    )
    session.add(chunk)
    await session.commit()
    return chunk, True, score
