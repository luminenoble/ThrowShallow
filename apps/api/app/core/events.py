"""协同事件基座（owner: MAP）：EventBus 写 SyncEvent（自增 cursor）+ 轮询端点。

正式化时前端切 WebSocket ``/ws/kbs/{id}``，本端点与 EventBus 语义保持不变。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.db import async_session_maker
from app.core.rbac import RoleContext, require_role
from app.core.schemas import SyncEvent as SyncEventSchema
from app.models import SyncEvent


class EventBus:
    """写 SyncEvent 表；``emit`` 结构兼容 protocols.EventBus。"""

    def __init__(self, session_factory: async_sessionmaker = async_session_maker) -> None:
        self._sf = session_factory

    async def emit(
        self, kb_id: str, event_type: str, payload: dict | None = None, actor_id: str | None = None
    ) -> int:
        async with self._sf() as session:
            event = SyncEvent(
                kb_id=kb_id, actor_id=actor_id, event_type=event_type, payload=payload or {}
            )
            session.add(event)
            await session.commit()
            await session.refresh(event)
            return event.cursor

    async def list_since(self, kb_id: str, since: int, limit: int = 200) -> list[SyncEvent]:
        async with self._sf() as session:
            stmt = (
                select(SyncEvent)
                .where(SyncEvent.kb_id == kb_id, SyncEvent.cursor > since)
                .order_by(SyncEvent.cursor)
                .limit(limit)
            )
            return list((await session.execute(stmt)).scalars().all())


_bus = EventBus()


def get_event_bus() -> EventBus:
    return _bus


router = APIRouter(tags=["events"])


@router.get("/kbs/{kb_id}/events")
async def get_events(
    kb_id: str, since: int = 0, ctx: RoleContext = Depends(require_role("viewer"))
) -> dict:
    rows = await _bus.list_since(kb_id, since)
    events = [
        SyncEventSchema(
            cursor=row.cursor,
            kb_id=row.kb_id,
            actor_id=row.actor_id,
            event_type=row.event_type,
            payload=row.payload,
            created_at=row.created_at.isoformat(),
        )
        for row in rows
    ]
    cursor = events[-1].cursor if events else since
    return {"events": [e.model_dump() for e in events], "cursor": cursor}
