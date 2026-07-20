"""QA 线程与消息的数据库持久化服务。"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import async_session_maker
from app.core.errors import ForbiddenError, NotFoundError, PipelineError
from app.core.schemas import Citation
from app.core.schemas import QaMessage as QaMessageSchema
from app.demo_data import DEMO_KB, ids
from app.models import MapNode, QaMessage, QaThread


@dataclass(frozen=True)
class QaExchange:
    thread_id: str
    assistant_message_id: str


class QaService:
    def __init__(
        self, session_factory: async_sessionmaker[AsyncSession] = async_session_maker
    ) -> None:
        self._sf = session_factory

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
                .order_by(QaMessage.created_at, QaMessage.id)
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

            session.add(
                QaMessage(
                    kb_id=kb_id,
                    thread_id=thread.id,
                    role="user",
                    content_md=question,
                )
            )
            assistant = QaMessage(
                kb_id=kb_id,
                thread_id=thread.id,
                role="assistant",
                content_md="",
            )
            session.add(assistant)
            await session.commit()
            return QaExchange(thread_id=thread.id, assistant_message_id=assistant.id)

    async def finish_assistant(
        self, message_id: str, content_md: str, citations: list[Citation]
    ) -> None:
        async with self._sf() as session:
            message = await session.get(QaMessage, message_id)
            if message is None:
                raise NotFoundError("消息不存在", code="MESSAGE_NOT_FOUND")
            message.content_md = content_md
            message.citations = [citation.model_dump(mode="json") for citation in citations]
            await session.commit()

    async def discard_assistant(self, message_id: str) -> None:
        async with self._sf() as session:
            await session.execute(delete(QaMessage).where(QaMessage.id == message_id))
            await session.commit()

    async def adopt(self, message_id: str) -> dict:
        """第一阶段保留 demo adopt；正式 MAP 写入在后续阶段替换。"""

        async with self._sf() as session:
            message = await session.get(QaMessage, message_id)
            if message is None:
                raise NotFoundError("消息不存在", code="MESSAGE_NOT_FOUND")
            if message.role != "assistant":
                raise NotFoundError("只能采纳助手回答", code="MESSAGE_NOT_ADOPTABLE")
            if message.adopted_node_id:
                return {
                    "adopted_node_id": message.adopted_node_id,
                    "message": _message_schema(message).model_dump(mode="json"),
                }
            node = await session.get(MapNode, ids["QA_NODE"])
            if message.kb_id != DEMO_KB or node is None:
                raise PipelineError(
                    "图谱沉淀将在下一阶段接入 MAP 服务",
                    code="QA_ADOPT_NOT_READY",
                )
            message.adopted_node_id = node.id
            await session.commit()
            return {
                "adopted_node_id": node.id,
                "message": _message_schema(message).model_dump(mode="json"),
            }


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


_service = QaService()


def get_qa_service() -> QaService:
    return _service
