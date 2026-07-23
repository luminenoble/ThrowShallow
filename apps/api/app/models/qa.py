"""owner: QA —— QaThread / QaMessage。"""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, new_uuid


class QaThread(Base, TimestampMixin):
    __tablename__ = "qa_threads"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"), index=True)
    title: Mapped[str] = mapped_column(String, default="新对话")
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    forked_from_thread_id: Mapped[str | None] = mapped_column(
        ForeignKey("qa_threads.id"), nullable=True, index=True
    )


class QaMessage(Base, TimestampMixin):
    __tablename__ = "qa_messages"
    __table_args__ = (
        UniqueConstraint("thread_id", "sequence_no", name="uq_qa_messages_thread_sequence"),
        UniqueConstraint(
            "kb_id", "request_id", "role", name="uq_qa_messages_kb_request_role"
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"), index=True)
    thread_id: Mapped[str] = mapped_column(ForeignKey("qa_threads.id"), index=True)
    sequence_no: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String)  # user | assistant
    content_md: Mapped[str] = mapped_column(Text, default="")
    citations: Mapped[list] = mapped_column(JSON, default=list)
    evidence_chunk_ids: Mapped[list] = mapped_column(JSON, default=list)
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    generation_status: Mapped[str] = mapped_column(String(16), default="completed")
    snapshot_of_message_id: Mapped[str | None] = mapped_column(
        ForeignKey("qa_messages.id"), nullable=True
    )
    asked_event_emitted: Mapped[bool] = mapped_column(Boolean, default=False)
    adopted_node_id: Mapped[str | None] = mapped_column(
        ForeignKey("map_nodes.id"), nullable=True
    )
