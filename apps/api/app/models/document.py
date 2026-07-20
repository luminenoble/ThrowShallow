"""owner: EXT —— Document / Page / Chunk / ImageAsset / ExamQuestion / 管线与门控日志。"""

from __future__ import annotations

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import get_settings
from app.core.db import Base, TimestampMixin, new_uuid

_EMBED_DIM = get_settings().embed_dim


class Document(Base, TimestampMixin):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"), index=True)
    uploader_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    filename: Mapped[str] = mapped_column(String)
    type: Mapped[str] = mapped_column(String)  # pdf | pptx | image | md
    storage_key: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="queued")
    page_count: Mapped[int] = mapped_column(Integer, default=0)


class Page(Base, TimestampMixin):
    __tablename__ = "pages"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"), index=True)
    doc_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    page_no: Mapped[int] = mapped_column(Integer)
    ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    layout_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    render_key: Mapped[str | None] = mapped_column(String, nullable=True)


class Chunk(Base, TimestampMixin):
    __tablename__ = "chunks"
    # 同一知识库内 idempotency_key 唯一（多数 chunk 该键为 null，NULL 不参与唯一约束）
    __table_args__ = (
        UniqueConstraint("kb_id", "idempotency_key", name="uq_chunk_kb_idem"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"), index=True)
    # kind=qa 的问题块不唯一属于某文档 → 允许为 null；资料类 chunk 由生产方保证非空
    doc_id: Mapped[str | None] = mapped_column(
        ForeignKey("documents.id"), index=True, nullable=True
    )
    readable_md: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text, default="")
    anchors: Mapped[list] = mapped_column(JSON, default=list)
    image_refs: Mapped[list] = mapped_column(JSON, default=list)
    kind: Mapped[str] = mapped_column(String, default="concept")
    token_len: Mapped[int] = mapped_column(Integer, default=0)
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(_EMBED_DIM).with_variant(JSON(), "sqlite"), nullable=True
    )

    # QA / AI 自主提问派生块的溯源与挂载（EXT 私有，不进核心 Chunk 契约）
    origin: Mapped[str | None] = mapped_column(String, nullable=True)  # None=资料 | qa | ext_auto
    idempotency_key: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    source_hash: Mapped[str | None] = mapped_column(String, nullable=True)  # 幂等载荷指纹
    qa_thread_id: Mapped[str | None] = mapped_column(String, nullable=True)
    qa_message_id: Mapped[str | None] = mapped_column(String, nullable=True)
    qa_answer_message_id: Mapped[str | None] = mapped_column(String, nullable=True)
    section_id: Mapped[str | None] = mapped_column(
        ForeignKey("chunk_tree_nodes.id"), nullable=True, index=True
    )


class ImageAsset(Base, TimestampMixin):
    __tablename__ = "image_assets"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"), index=True)
    page_id: Mapped[str] = mapped_column(ForeignKey("pages.id"), index=True)
    doc_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    bbox: Mapped[list] = mapped_column(JSON, default=list)
    thumb_key: Mapped[str | None] = mapped_column(String, nullable=True)
    category: Mapped[str] = mapped_column(String, default="unknown")
    vlm_status: Mapped[str] = mapped_column(String, default="skipped")
    vlm_desc: Mapped[str | None] = mapped_column(Text, nullable=True)
    ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    caption: Mapped[str | None] = mapped_column(Text, nullable=True)


class ExamQuestion(Base, TimestampMixin):
    __tablename__ = "exam_questions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"), index=True)
    doc_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    stem: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    chunk_refs: Mapped[list] = mapped_column(JSON, default=list)


class ChunkTreeNode(Base, TimestampMixin):
    """文档逻辑树（EXT 私有检索索引）：doc → section* → leaf，chunk 仅挂在 leaf。

    与 MAP 思维导图部分独立——树是摄取期自动构建的客观文档结构，用户不编辑；
    检索先在 section 摘要上定位子树，再到叶内 chunk 细读（coarse-to-fine）。
    """

    __tablename__ = "chunk_tree_nodes"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"), index=True)
    doc_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    parent_id: Mapped[str | None] = mapped_column(
        ForeignKey("chunk_tree_nodes.id"), nullable=True, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, default=0)  # 兄弟排序
    level: Mapped[str] = mapped_column(String)  # doc | section | leaf
    title: Mapped[str] = mapped_column(String, default="")
    summary_md: Mapped[str] = mapped_column(Text, default="")
    page_start: Mapped[int] = mapped_column(Integer, default=0)
    page_end: Mapped[int] = mapped_column(Integer, default=0)
    chunk_refs: Mapped[list] = mapped_column(JSON, default=list)  # 仅 leaf 非空
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(_EMBED_DIM).with_variant(JSON(), "sqlite"), nullable=True
    )


class IngestStageRecord(Base, TimestampMixin):
    """摄取管线 stage 完成状态（doc_id + stage 幂等标记，失败可断点重跑）。"""

    __tablename__ = "ingest_stage_records"
    __table_args__ = (UniqueConstraint("doc_id", "stage", name="uq_ingest_doc_stage"),)

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    doc_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    stage: Mapped[str] = mapped_column(String)  # normalize | ocr | images | chunking | exam | embed
    status: Mapped[str] = mapped_column(String, default="done")  # done | failed
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class GateDecision(Base, TimestampMixin):
    """图片门控决策日志：Demo 展示省了多少 VLM 调用，也是将来 learned router 的训练集。"""

    __tablename__ = "gate_decisions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    image_id: Mapped[str] = mapped_column(ForeignKey("image_assets.id"), index=True)
    query: Mapped[str | None] = mapped_column(Text, nullable=True)  # 触发场景/问题
    features: Mapped[dict] = mapped_column(JSON, default=dict)  # 面积占比、OCR 覆盖率等
    decision: Mapped[str] = mapped_column(String)  # skipped | cached | analyzed
    cost_saved: Mapped[float] = mapped_column(Float, default=0.0)  # 省下的 VLM 调用次数
