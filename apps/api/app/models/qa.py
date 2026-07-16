"""owner: QA —— QaThread / QaMessage。"""

from __future__ import annotations

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, new_uuid


class QaThread(Base, TimestampMixin):
    __tablename__ = "qa_threads"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"), index=True)
    title: Mapped[str] = mapped_column(String, default="新对话")
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class QaMessage(Base, TimestampMixin):
    __tablename__ = "qa_messages"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"), index=True)
    thread_id: Mapped[str] = mapped_column(ForeignKey("qa_threads.id"), index=True)
    role: Mapped[str] = mapped_column(String)  # user | assistant
    content_md: Mapped[str] = mapped_column(Text, default="")
    citations: Mapped[list] = mapped_column(JSON, default=list)
    adopted_node_id: Mapped[str | None] = mapped_column(
        ForeignKey("map_nodes.id"), nullable=True
    )
