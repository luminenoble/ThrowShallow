"""EXT 服务层：Retriever 实现 + 模块单例出口。

DbRetriever：优先向量检索（chunk 已 embed 时对 query 走 embed 通道 + 余弦排序，
Demo/fixtures 规模在 Python 侧计算，sqlite/pg 行为一致；量大后可切 pgvector SQL 排序）；
库内无向量或 embed 失败时退化为关键词计分，保证检索端点始终可用且不强制产生云调用。
"""

from __future__ import annotations

import math

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.ai_gateway import AiGateway, UsageContext, get_ai_gateway
from app.core.db import async_session_maker
from app.core.schemas import Chunk as ChunkSchema
from app.models import Chunk

from .optimize import LlmContextCompressor, RuleImageGate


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


class DbRetriever:
    """实现 core.protocols.Retriever。"""

    def __init__(
        self,
        session_factory: async_sessionmaker = async_session_maker,
        gateway: AiGateway | None = None,
    ) -> None:
        self._sf = session_factory
        self._gateway = gateway or get_ai_gateway()

    async def search(
        self, kb_id: str, query: str, k: int, kinds: list[str] | None = None
    ) -> list[ChunkSchema]:
        async with self._sf() as session:
            stmt = select(Chunk).where(Chunk.kb_id == kb_id)
            if kinds:
                stmt = stmt.where(Chunk.kind.in_(kinds))
            rows = list((await session.execute(stmt)).scalars())
        if not query:
            return [to_chunk_schema(r) for r in rows[:k]]

        embedded = [r for r in rows if r.embedding]
        query_vec: list[float] | None = None
        if embedded:
            try:
                response = await self._gateway.embed(
                    [query], usage=UsageContext(kb_id=kb_id, module="extraction")
                )
                data = getattr(response, "data", None) or (
                    response.get("data", []) if isinstance(response, dict) else []
                )
                first = data[0] if data else {}
                query_vec = list(
                    getattr(first, "embedding", None)
                    or (first.get("embedding") if isinstance(first, dict) else [])
                )
            except Exception:
                query_vec = None  # 降级为关键词

        if query_vec:
            scored = [(_cosine(list(r.embedding), query_vec), r) for r in embedded]
            rest = [r for r in rows if not r.embedding]
            scored += [(-0.5 + _keyword_score(r, query) * 1e-3, r) for r in rest]
        else:
            scored = [(_keyword_score(r, query), r) for r in rows]
            if not any(s > 0 for s, _ in scored):
                scored = [(0.0, r) for r in rows]  # 无命中时保底返回（stub 兼容行为）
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
