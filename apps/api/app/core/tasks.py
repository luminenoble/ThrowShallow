"""异步任务基座：TaskPort（BackgroundTasks 占位，接口兼容 ARQ）+ 任务状态表 + /tasks/{id}。

正式化时替换为 ARQ + Redis，``enqueue`` 语义不变。
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import async_session_maker, get_session
from app.core.errors import NotFoundError
from app.core.rbac import assert_member, get_current_user
from app.core.schemas import TaskStatus
from app.models import TaskRecord, User

# 任务函数签名：async def fn(ctx: TaskContext, payload: dict) -> dict | None
TaskFn = Callable[["TaskContext", dict], Awaitable[dict | None]]


@dataclass
class TaskContext:
    task_id: str
    service: TaskService

    async def update(self, *, progress: float | None = None, stage: str | None = None) -> None:
        await self.service.update(self.task_id, progress=progress, stage=stage)


class TaskService:
    def __init__(self, session_factory: async_sessionmaker = async_session_maker) -> None:
        self._sf = session_factory
        self._running: dict[str, asyncio.Task] = {}

    async def create(self, *, kb_id: str | None = None, module: str | None = None) -> str:
        async with self._sf() as session:
            rec = TaskRecord(
                kb_id=kb_id, module=module, status="queued", progress=0.0, stage="queued"
            )
            session.add(rec)
            await session.commit()
            return rec.id

    async def enqueue(
        self,
        fn: TaskFn,
        payload: dict,
        *,
        kb_id: str | None = None,
        module: str | None = None,
        background: BackgroundTasks | None = None,
    ) -> str:
        task_id = await self.create(kb_id=kb_id, module=module)
        if background is not None:
            background.add_task(self._run, task_id, fn, payload)
        else:
            self._running[task_id] = asyncio.create_task(self._run(task_id, fn, payload))
        return task_id

    async def _run(self, task_id: str, fn: TaskFn, payload: dict) -> None:
        await self.update(task_id, status="running")
        try:
            ctx = TaskContext(task_id=task_id, service=self)
            result = await fn(ctx, payload)
            await self.update(task_id, status="done", progress=1.0, result_ref=result or {})
        except Exception as exc:  # noqa: BLE001 —— 任务失败落库，不抛出到调用方
            await self.update(task_id, status="failed", error=str(exc))

    async def update(self, task_id: str, **fields: Any) -> None:
        async with self._sf() as session:
            rec = await session.get(TaskRecord, task_id)
            if rec is None:
                return
            for key, value in fields.items():
                if value is not None:
                    setattr(rec, key, value)
            await session.commit()

    async def get(self, task_id: str) -> TaskRecord | None:
        async with self._sf() as session:
            return await session.get(TaskRecord, task_id)

    async def wait(self, task_id: str) -> None:
        """测试辅助：等待以 asyncio 调度的任务完成。"""
        task = self._running.get(task_id)
        if task is not None:
            await task


_service = TaskService()


def get_task_service() -> TaskService:
    return _service


router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("/{task_id}", response_model=TaskStatus)
async def get_task(
    task_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TaskStatus:
    rec = await _service.get(task_id)
    if rec is None:
        raise NotFoundError("任务不存在", code="TASK_NOT_FOUND")
    if rec.kb_id:
        await assert_member(session, rec.kb_id, user.id, "viewer")
    return TaskStatus(
        status=rec.status,
        progress=rec.progress,
        stage=rec.stage,
        result_ref=rec.result_ref,
        error=rec.error,
    )
