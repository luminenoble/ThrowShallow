"""owner: MAP —— MapNode（含 version 乐观锁）/ MapEdge / SyncEvent。"""

from __future__ import annotations

from sqlalchemy import JSON, BigInteger, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, new_uuid


class MapNode(Base, TimestampMixin):
    __tablename__ = "map_nodes"
    __table_args__ = (
        UniqueConstraint("kb_id", "idempotency_key", name="uq_map_nodes_kb_idempotency_key"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)  # 乐观锁
    title: Mapped[str] = mapped_column(String)
    summary_md: Mapped[str] = mapped_column(Text, default="")
    node_type: Mapped[str] = mapped_column(String, default="concept")
    chunk_refs: Mapped[list] = mapped_column(JSON, default=list)
    image_refs: Mapped[list] = mapped_column(JSON, default=list)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    position: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String, nullable=True)


class MapEdge(Base, TimestampMixin):
    __tablename__ = "map_edges"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"), index=True)
    src: Mapped[str] = mapped_column(ForeignKey("map_nodes.id"), index=True)
    dst: Mapped[str] = mapped_column(ForeignKey("map_nodes.id"), index=True)
    relation: Mapped[str] = mapped_column(String, default="contains")


class SyncEvent(Base, TimestampMixin):
    """协同事件表；``cursor`` 全局自增，作为轮询游标。"""

    __tablename__ = "sync_events"

    # SQLite 仅 INTEGER 主键别名 ROWID 才自增；Postgres 用 BIGINT
    cursor: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"), index=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    event_type: Mapped[str] = mapped_column(String)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
