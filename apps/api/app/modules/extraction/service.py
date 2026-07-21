"""EXT 服务层：问题 Chunk 摄取、幂等校验与检索过滤。"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import demo_data
from app.core.db import async_session_maker
from app.core.errors import ConflictError, PipelineError
from app.core.protocols import QuestionIngestCommand, QuestionIngestResult
from app.core.schemas import Chunk as ChunkSchema
from app.core.schemas import SourceAnchor
from app.models import Chunk

DEFAULT_SEARCH_KINDS = ("concept", "example", "exam_question")
ALL_CHUNK_KINDS = {*DEFAULT_SEARCH_KINDS, "qa"}


class QuestionIngestService:
    def __init__(
        self, session_factory: async_sessionmaker[AsyncSession] = async_session_maker
    ) -> None:
        self._sf = session_factory

    async def ingest_question(self, command: QuestionIngestCommand) -> QuestionIngestResult:
        text = command.text.strip()
        if not text:
            raise PipelineError("摄取文本不能为空", code="PIPELINE_INGEST_FAILED")

        cited_chunk_ids = list(dict.fromkeys(command.cited_chunk_ids))
        provenance = {
            "origin": command.origin,
            "thread_id": command.thread_id,
            "message_id": command.question_message_id,
            "answer_message_id": command.answer_message_id,
            "cited_chunk_ids": cited_chunk_ids,
        }

        async with self._sf() as session:
            existing = await _chunk_by_idempotency(
                session, command.kb_id, command.idempotency_key
            )
            if existing is not None:
                return _existing_result(existing, text, provenance)

            cited = await _validated_cited_chunks(session, command.kb_id, cited_chunk_ids)
            anchors = _dedupe_anchors(
                SourceAnchor(**anchor) for chunk in cited for anchor in (chunk.anchors or [])
            )
            chunk = Chunk(
                kb_id=command.kb_id,
                doc_id=None,
                readable_md=text,
                summary=text[:200],
                anchors=[anchor.model_dump(mode="json") for anchor in anchors],
                image_refs=[],
                kind="qa",
                token_len=max(1, (len(text) + 3) // 4),
                idempotency_key=command.idempotency_key,
                provenance=provenance,
            )
            session.add(chunk)
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                existing = await _chunk_by_idempotency(
                    session, command.kb_id, command.idempotency_key
                )
                if existing is None:
                    raise
                return _existing_result(existing, text, provenance)
            await session.refresh(chunk)
            demo_data.register_kb(chunk.id, command.kb_id)
            return QuestionIngestResult(chunk.id, True, anchors)

    async def search(
        self,
        kb_id: str,
        query: str,
        k: int,
        kinds: list[str] | None = None,
    ) -> list[ChunkSchema]:
        selected_kinds = tuple(kinds) if kinds is not None else DEFAULT_SEARCH_KINDS
        invalid = set(selected_kinds) - ALL_CHUNK_KINDS
        if invalid:
            raise PipelineError(
                "包含不支持的 Chunk 类型",
                code="VALIDATION_CHUNK_KIND",
                detail={"kinds": sorted(invalid)},
                status_code=400,
            )

        async with self._sf() as session:
            rows = list(
                (
                    await session.execute(
                        select(Chunk).where(
                            Chunk.kb_id == kb_id,
                            Chunk.kind.in_(selected_kinds),
                        )
                    )
                )
                .scalars()
                .all()
            )

        by_id = {row.id: _chunk_schema(row) for row in rows}
        for raw in demo_data.chunks_fixture:
            if raw["kb_id"] == kb_id and raw["kind"] in selected_kinds:
                by_id.setdefault(raw["id"], ChunkSchema(**raw))

        needle = query.strip().lower()
        items = list(by_id.values())
        if needle:
            matched = [
                chunk
                for chunk in items
                if needle in chunk.readable_md.lower() or needle in chunk.summary.lower()
            ]
            items = matched or items
        items.sort(key=lambda chunk: chunk.id)
        return items[: max(k, 0)]


async def _chunk_by_idempotency(
    session: AsyncSession, kb_id: str, idempotency_key: str
) -> Chunk | None:
    return (
        await session.execute(
            select(Chunk).where(
                Chunk.kb_id == kb_id,
                Chunk.idempotency_key == idempotency_key,
            )
        )
    ).scalar_one_or_none()


async def _validated_cited_chunks(
    session: AsyncSession, kb_id: str, chunk_ids: list[str]
) -> list[Chunk]:
    if not chunk_ids:
        return []
    rows = list(
        (await session.execute(select(Chunk).where(Chunk.id.in_(chunk_ids)))).scalars().all()
    )
    by_id = {row.id: row for row in rows if row.kb_id == kb_id}
    missing = [chunk_id for chunk_id in chunk_ids if chunk_id not in by_id]
    if missing:
        raise PipelineError(
            "引用 Chunk 不存在或不属于当前知识库",
            code="INGEST_INVALID_CITATION",
            detail={"chunk_ids": missing},
        )
    return [by_id[chunk_id] for chunk_id in chunk_ids]


def _existing_result(
    chunk: Chunk, text: str, provenance: dict
) -> QuestionIngestResult:
    if chunk.kind != "qa" or chunk.readable_md != text or chunk.provenance != provenance:
        raise ConflictError(
            "相同幂等键已用于不同摄取内容",
            code="IDEMPOTENCY_CONFLICT",
        )
    anchors = [SourceAnchor(**anchor) for anchor in (chunk.anchors or [])]
    return QuestionIngestResult(chunk.id, False, anchors)


def _dedupe_anchors(anchors: Iterable[SourceAnchor]) -> list[SourceAnchor]:
    unique: dict[tuple, SourceAnchor] = {}
    for anchor in anchors:
        key = (anchor.doc_id, anchor.page_no, tuple(anchor.bbox or []), anchor.quote)
        unique.setdefault(key, anchor)
    return list(unique.values())


def _chunk_schema(chunk: Chunk) -> ChunkSchema:
    return ChunkSchema(
        id=chunk.id,
        kb_id=chunk.kb_id,
        doc_id=chunk.doc_id,
        readable_md=chunk.readable_md,
        summary=chunk.summary,
        anchors=chunk.anchors or [],
        image_refs=chunk.image_refs or [],
        kind=chunk.kind,
        token_len=chunk.token_len,
    )


_question_ingestor = QuestionIngestService()


def get_question_ingestor() -> QuestionIngestService:
    return _question_ingestor
