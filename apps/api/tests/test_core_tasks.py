"""core/tasks：任务状态流转（queued→running→done）与失败落库。"""

from __future__ import annotations

from app.core.tasks import TaskContext, TaskService


async def test_task_success_flow(db_setup):
    service = TaskService()

    async def job(ctx: TaskContext, payload: dict) -> dict:
        await ctx.update(progress=0.5, stage="working")
        return {"echo": payload["x"]}

    task_id = await service.enqueue(job, {"x": 42})
    await service.wait(task_id)

    rec = await service.get(task_id)
    assert rec is not None
    assert rec.status == "done"
    assert rec.progress == 1.0
    assert rec.result_ref == {"echo": 42}


async def test_task_failure_flow(db_setup):
    service = TaskService()

    async def bad(ctx: TaskContext, payload: dict) -> dict:
        raise RuntimeError("boom")

    task_id = await service.enqueue(bad, {})
    await service.wait(task_id)

    rec = await service.get(task_id)
    assert rec is not None
    assert rec.status == "failed"
    assert "boom" in (rec.error or "")
