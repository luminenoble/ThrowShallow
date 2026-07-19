"""向量化 stage：无 embedding 的 Chunk 批量走 embed 通道入 pgvector。"""

from __future__ import annotations

from sqlalchemy import select

from app.models import Chunk

from .base import IngestContext

BATCH_SIZE = 32
MAX_CHARS = 2000


def embed_input(chunk: Chunk) -> str:
    return f"{chunk.summary}\n{chunk.readable_md}"[:MAX_CHARS]


def _vectors_of(response) -> list[list[float]]:
    data = getattr(response, "data", None)
    if data is None and isinstance(response, dict):
        data = response.get("data", [])
    out = []
    for item in data or []:
        emb = getattr(item, "embedding", None)
        if emb is None and isinstance(item, dict):
            emb = item.get("embedding")
        out.append(list(emb or []))
    return out


async def stage_embed(ctx: IngestContext) -> dict:
    async with ctx.session_factory() as session:
        stmt = select(Chunk).where(Chunk.doc_id == ctx.doc_id, Chunk.embedding.is_(None))
        pending = list((await session.execute(stmt)).scalars())
    embedded = 0
    for start in range(0, len(pending), BATCH_SIZE):
        batch = pending[start : start + BATCH_SIZE]
        response = await ctx.gateway.embed([embed_input(c) for c in batch], usage=ctx.usage)
        vectors = _vectors_of(response)
        async with ctx.session_factory() as session:
            for chunk, vector in zip(batch, vectors, strict=False):
                if not vector:
                    continue
                row = await session.get(Chunk, chunk.id)
                row.embedding = vector
                embedded += 1
            await session.commit()
    return {"embedded": embedded}
