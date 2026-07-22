"""摄取管线运行器：stage 链 + 幂等记录 + 进度上报。

每个 stage 以 ``IngestStageRecord(doc_id, stage)`` 记录完成状态——重复触发同一文档时
已完成 stage 直接跳过，失败可从断点重跑（幂等验收项）。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.ai_gateway import AiGateway, UsageContext, get_ai_gateway
from app.core.db import async_session_maker
from app.core.storage import StoragePort, get_storage
from app.models import Document, IngestStageRecord

# 进度回调：async (progress: 0..1, stage 名) -> None
ProgressFn = Callable[[float, str], Awaitable[None]]


@dataclass
class IngestContext:
    doc_id: str
    kb_id: str
    actor_id: str | None = None
    session_factory: async_sessionmaker = async_session_maker
    storage: StoragePort = field(default_factory=get_storage)
    gateway: AiGateway = field(default_factory=get_ai_gateway)

    @property
    def usage(self) -> UsageContext:
        return UsageContext(user_id=self.actor_id, kb_id=self.kb_id, module="extraction")


# stage 函数签名：async def stage(ctx) -> dict | None（detail 落库）
StageFn = Callable[[IngestContext], Awaitable[dict | None]]


@dataclass
class Stage:
    name: str
    fn: StageFn
    weight: float


async def _stage_done(ctx: IngestContext, name: str) -> bool:
    async with ctx.session_factory() as session:
        stmt = select(IngestStageRecord).where(
            IngestStageRecord.doc_id == ctx.doc_id,
            IngestStageRecord.stage == name,
            IngestStageRecord.status == "done",
        )
        return (await session.execute(stmt)).scalar_one_or_none() is not None


async def _record_stage(
    ctx: IngestContext, name: str, status: str, detail: dict | None = None
) -> None:
    async with ctx.session_factory() as session:
        await session.execute(
            delete(IngestStageRecord).where(
                IngestStageRecord.doc_id == ctx.doc_id, IngestStageRecord.stage == name
            )
        )
        session.add(
            IngestStageRecord(doc_id=ctx.doc_id, stage=name, status=status, detail=detail)
        )
        await session.commit()


async def _set_doc_status(ctx: IngestContext, status: str) -> None:
    async with ctx.session_factory() as session:
        doc = await session.get(Document, ctx.doc_id)
        if doc is not None:
            doc.status = status
            await session.commit()


async def run_stages(
    ctx: IngestContext, stages: list[Stage], report: ProgressFn | None = None
) -> dict:
    """顺序执行 stage 链；返回各 stage detail 汇总。失败标记文档 failed 后重新抛出。"""
    total = sum(s.weight for s in stages) or 1.0
    done_weight = 0.0
    details: dict[str, dict | None] = {}
    await _set_doc_status(ctx, "running")
    for stage in stages:
        if report is not None:
            await report(done_weight / total, stage.name)
        if await _stage_done(ctx, stage.name):
            done_weight += stage.weight
            continue
        try:
            detail = await stage.fn(ctx)
        except Exception as exc:
            await _record_stage(ctx, stage.name, "failed", {"error": str(exc)})
            await _set_doc_status(ctx, "failed")
            raise
        await _record_stage(ctx, stage.name, "done", detail)
        details[stage.name] = detail
        done_weight += stage.weight
    await _set_doc_status(ctx, "done")
    return {k: v for k, v in details.items() if v}
