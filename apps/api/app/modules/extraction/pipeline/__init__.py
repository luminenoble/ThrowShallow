"""摄取管线装配：stage 链定义 + 入口 ``run_ingest``。

上传落盘(router) → normalize → ocr → images → chunking → exam → embed → emit doc.ingested
"""

from __future__ import annotations

from app.core.events import get_event_bus

from .base import IngestContext, ProgressFn, Stage, run_stages
from .chunking import stage_chunking
from .embed import stage_embed
from .exam import stage_exam
from .images import stage_images
from .normalize import stage_normalize
from .ocr import stage_ocr

STAGES: list[Stage] = [
    Stage("normalize", stage_normalize, 0.10),
    Stage("ocr", stage_ocr, 0.30),
    Stage("images", stage_images, 0.15),
    Stage("chunking", stage_chunking, 0.25),
    Stage("exam", stage_exam, 0.10),
    Stage("embed", stage_embed, 0.10),
]


async def run_ingest(
    doc_id: str, kb_id: str, actor_id: str | None = None, report: ProgressFn | None = None
) -> dict:
    """执行完整摄取；完成后 emit ``doc.ingested``。重复调用幂等（stage 级跳过）。"""
    ctx = IngestContext(doc_id=doc_id, kb_id=kb_id, actor_id=actor_id)
    details = await run_stages(ctx, STAGES, report=report)
    await get_event_bus().emit(kb_id, "doc.ingested", {"doc_id": doc_id, **details}, actor_id)
    return {"doc_id": doc_id, "stages": details}


__all__ = ["IngestContext", "STAGES", "run_ingest"]
