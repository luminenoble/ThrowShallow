"""owner: EXT（基座）—— ApiUsage / TaskRecord。"""

from __future__ import annotations

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, new_uuid


class ApiUsage(Base, TimestampMixin):
    """LiteLLM 网关记账：每次云调用一行。"""

    __tablename__ = "api_usage"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    kb_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_bases.id"), nullable=True, index=True
    )
    channel: Mapped[str] = mapped_column(String)  # ocr | rewrite | vlm | embed | qa
    model: Mapped[str] = mapped_column(String)
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_est: Mapped[float] = mapped_column(Float, default=0.0)
    module: Mapped[str | None] = mapped_column(String, nullable=True)


class TaskRecord(Base, TimestampMixin):
    """异步任务状态表（BackgroundTasks 占位，接口兼容 ARQ）。"""

    __tablename__ = "task_records"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    kb_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_bases.id"), nullable=True, index=True
    )
    module: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="queued")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    stage: Mapped[str | None] = mapped_column(String, nullable=True)
    result_ref: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
