"""UI workspace 服务层。"""

from __future__ import annotations

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ApiUsage,
    Chunk,
    Document,
    ExamQuestion,
    ImageAsset,
    Invite,
    KbMember,
    KnowledgeBase,
    MapEdge,
    MapNode,
    Page,
    QaMessage,
    QaThread,
    SyncEvent,
    TaskRecord,
)


async def delete_knowledge_base(session: AsyncSession, kb_id: str) -> None:
    """按外键依赖顺序删除知识库及其全部归属数据。"""

    models = (
        QaMessage,
        QaThread,
        MapEdge,
        MapNode,
        ImageAsset,
        ExamQuestion,
        Chunk,
        Page,
        Document,
        SyncEvent,
        TaskRecord,
        ApiUsage,
        Invite,
        KbMember,
    )
    for model in models:
        await session.execute(delete(model).where(model.kb_id == kb_id))
    await session.execute(delete(KnowledgeBase).where(KnowledgeBase.id == kb_id))
    await session.commit()
