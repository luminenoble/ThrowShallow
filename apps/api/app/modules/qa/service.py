"""QA 线程与消息的数据库持久化服务。"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import async_session_maker
from app.core.errors import ForbiddenError, NotFoundError, PipelineError, ValidationFailed
from app.core.protocols import (
    MapWriter,
    QaNodeCreateCommand,
    QuestionIngestCommand,
    QuestionIngestor,
)
from app.core.schemas import Citation
from app.core.schemas import QaMessage as QaMessageSchema
from app.models import QaMessage, QaThread
from app.modules.qa.schemas import AdoptIn


@dataclass(frozen=True)
class QaExchange:
    thread_id: str
    assistant_message_id: str


@dataclass(frozen=True)
class QaAdoption:
    adopted_node_id: str
    message: dict
    kb_id: str
    created: bool


class QaService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession] = async_session_maker,
        question_ingestor: QuestionIngestor | None = None,
        map_writer: MapWriter | None = None,
    ) -> None:
        self._sf = session_factory
        self._question_ingestor = question_ingestor
        self._map_writer = map_writer

    def configure_adoption(
        self, question_ingestor: QuestionIngestor, map_writer: MapWriter
    ) -> None:
        self._question_ingestor = question_ingestor
        self._map_writer = map_writer

    async def threads_for(self, kb_id: str) -> list[dict]:
        async with self._sf() as session:
            stmt = (
                select(QaThread)
                .where(QaThread.kb_id == kb_id)
                .order_by(QaThread.created_at.desc(), QaThread.id)
            )
            rows = (await session.execute(stmt)).scalars().all()
            return [_thread_dict(row) for row in rows]

    async def messages_for(self, thread_id: str) -> list[dict]:
        async with self._sf() as session:
            stmt = (
                select(QaMessage)
                .where(QaMessage.thread_id == thread_id)
                .order_by(QaMessage.sequence_no)
            )
            rows = (await session.execute(stmt)).scalars().all()
            return [_message_schema(row).model_dump(mode="json") for row in rows]

    async def create_thread(self, kb_id: str, title: str, created_by: str) -> dict:
        async with self._sf() as session:
            thread = QaThread(kb_id=kb_id, title=title or "新对话", created_by=created_by)
            session.add(thread)
            await session.commit()
            await session.refresh(thread)
            return _thread_dict(thread)

    async def start_exchange(
        self, kb_id: str, question: str, user_id: str, thread_id: str | None
    ) -> QaExchange:
        async with self._sf() as session:
            thread: QaThread | None = None
            if thread_id:
                stmt = select(QaThread).where(QaThread.id == thread_id, QaThread.kb_id == kb_id)
                thread = (await session.execute(stmt)).scalar_one_or_none()
                if thread is None:
                    raise NotFoundError("问答线程不存在", code="QA_THREAD_NOT_FOUND")
                if thread.created_by != user_id:
                    raise ForbiddenError("他人的问答线程只读", code="QA_THREAD_READ_ONLY")
            else:
                thread = QaThread(
                    kb_id=kb_id,
                    title=question[:20].strip() or "新对话",
                    created_by=user_id,
                )
                session.add(thread)
                await session.flush()

            next_sequence = (
                await session.scalar(
                    select(func.max(QaMessage.sequence_no)).where(
                        QaMessage.thread_id == thread.id
                    )
                )
                or 0
            )
            session.add(
                QaMessage(
                    kb_id=kb_id,
                    thread_id=thread.id,
                    sequence_no=next_sequence + 1,
                    role="user",
                    content_md=question,
                )
            )
            assistant = QaMessage(
                kb_id=kb_id,
                thread_id=thread.id,
                sequence_no=next_sequence + 2,
                role="assistant",
                content_md="",
            )
            session.add(assistant)
            await session.commit()
            return QaExchange(thread_id=thread.id, assistant_message_id=assistant.id)

    async def finish_assistant(
        self,
        message_id: str,
        content_md: str,
        citations: list[Citation],
        evidence_chunk_ids: list[str],
    ) -> None:
        async with self._sf() as session:
            message = await session.get(QaMessage, message_id)
            if message is None:
                raise NotFoundError("消息不存在", code="MESSAGE_NOT_FOUND")
            message.content_md = content_md
            message.citations = [citation.model_dump(mode="json") for citation in citations]
            message.evidence_chunk_ids = list(dict.fromkeys(evidence_chunk_ids))
            await session.commit()

    async def discard_assistant(self, message_id: str) -> None:
        async with self._sf() as session:
            await session.execute(delete(QaMessage).where(QaMessage.id == message_id))
            await session.commit()

    async def adopt(self, message_id: str, body: AdoptIn, actor_id: str) -> QaAdoption:
        """同步编排 EXT 问题摄取、MAP 幂等入图与 QA 回写。"""

        if self._question_ingestor is None or self._map_writer is None:
            raise PipelineError("沉淀服务尚未装配", code="QA_ADOPT_NOT_READY")
        async with self._sf() as session:
            message = await session.get(QaMessage, message_id)
            if message is None:
                raise NotFoundError("消息不存在", code="MESSAGE_NOT_FOUND")
            if message.role != "assistant":
                raise NotFoundError("只能采纳助手回答", code="MESSAGE_NOT_ADOPTABLE")
            if message.adopted_node_id:
                return QaAdoption(
                    message.adopted_node_id,
                    _message_schema(message).model_dump(mode="json"),
                    message.kb_id,
                    False,
                )

            question = (
                await session.execute(
                    select(QaMessage)
                    .where(
                        QaMessage.thread_id == message.thread_id,
                        QaMessage.sequence_no < message.sequence_no,
                        QaMessage.role == "user",
                    )
                    .order_by(QaMessage.sequence_no.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            if question is None:
                raise PipelineError("回答缺少对应问题", code="QA_QUESTION_NOT_FOUND")

            title = (body.title or question.content_md[:80]).strip()
            summary_md = (body.summary_md or message.content_md).strip()
            if not title:
                raise ValidationFailed("节点标题不能为空")
            if len(title) > 200:
                raise ValidationFailed("节点标题不能超过 200 个字符")
            if not summary_md:
                raise ValidationFailed("节点摘要不能为空")
            parent_node_id = body.parent_node_id or _first_citation_node(message.citations or [])
            context = {
                "kb_id": message.kb_id,
                "thread_id": message.thread_id,
                "question_id": question.id,
                "question": question.content_md,
                "answer_id": message.id,
                "evidence_chunk_ids": list(message.evidence_chunk_ids or []),
                "title": title,
                "summary_md": summary_md,
                "parent_node_id": parent_node_id,
            }

        idempotency_key = f"qa-message:{context['question_id']}"
        ingested = await self._question_ingestor.ingest_question(
            QuestionIngestCommand(
                idempotency_key=idempotency_key,
                kb_id=context["kb_id"],
                text=context["question"],
                origin="qa",
                thread_id=context["thread_id"],
                question_message_id=context["question_id"],
                answer_message_id=context["answer_id"],
                cited_chunk_ids=context["evidence_chunk_ids"],
            )
        )
        mapped = await self._map_writer.create_qa_node(
            QaNodeCreateCommand(
                idempotency_key=idempotency_key,
                kb_id=context["kb_id"],
                title=context["title"],
                summary_md=context["summary_md"],
                qa_chunk_id=ingested.chunk_id,
                thread_id=context["thread_id"],
                answer_message_id=context["answer_id"],
                created_by=actor_id,
                parent_node_id=context["parent_node_id"],
            )
        )

        async with self._sf() as session:
            result = await session.execute(
                update(QaMessage)
                .where(QaMessage.id == message_id, QaMessage.adopted_node_id.is_(None))
                .values(adopted_node_id=mapped.node.id)
            )
            created = result.rowcount == 1
            await session.commit()
            message = await session.get(QaMessage, message_id)
            if message is None or message.adopted_node_id is None:
                raise PipelineError("沉淀结果回写失败", code="QA_ADOPT_WRITEBACK_FAILED")
            return QaAdoption(
                message.adopted_node_id,
                _message_schema(message).model_dump(mode="json"),
                message.kb_id,
                created,
            )


async def resolve_thread_kb(session: AsyncSession, thread_id: str) -> str | None:
    return await session.scalar(select(QaThread.kb_id).where(QaThread.id == thread_id))


async def resolve_message_kb(session: AsyncSession, message_id: str) -> str | None:
    return await session.scalar(select(QaMessage.kb_id).where(QaMessage.id == message_id))


def _thread_dict(thread: QaThread) -> dict:
    return {
        "id": thread.id,
        "kb_id": thread.kb_id,
        "title": thread.title,
        "created_by": thread.created_by,
    }


def _message_schema(message: QaMessage) -> QaMessageSchema:
    return QaMessageSchema(
        id=message.id,
        thread_id=message.thread_id,
        role=message.role,
        content_md=message.content_md,
        citations=message.citations or [],
        adopted_node_id=message.adopted_node_id,
    )


def _first_citation_node(citations: list[dict]) -> str | None:
    for citation in citations:
        node_id = citation.get("node_id")
        if isinstance(node_id, str) and node_id:
            return node_id
    return None


_service = QaService()


def get_qa_service() -> QaService:
    return _service


def configure_qa_adoption(
    question_ingestor: QuestionIngestor, map_writer: MapWriter
) -> None:
    _service.configure_adoption(question_ingestor, map_writer)
