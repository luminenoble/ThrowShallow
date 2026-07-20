"""EXT 端点出入参模型（与 interface-spec 数据契约一一对应；核心契约在 core.schemas）。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.schemas import ChunkKind, SourceAnchor
from app.core.schemas import ImageAsset as ImageAssetSchema
from app.models import ImageAsset as ImageAssetRow


class UploadOut(BaseModel):
    task_id: str
    doc_id: str


class DocumentOut(BaseModel):
    id: str
    kb_id: str
    uploader_id: str | None = None
    filename: str
    type: str
    status: str
    page_count: int = 0
    storage_key: str | None = None


class PageOut(BaseModel):
    id: str
    kb_id: str
    doc_id: str
    page_no: int
    ocr_text: str | None = None
    render_key: str | None = None


class DocumentDetailOut(DocumentOut):
    pages: list[PageOut] = Field(default_factory=list)


class CompressIn(BaseModel):
    query: str
    chunks: list[dict[str, Any]]
    token_budget: int = 1024


# ---- 问题摄取（QA / AI 自主提问 → 可检索问题 Chunk）----


class IngestProvenance(BaseModel):
    origin: Literal["qa", "ext_auto"] = "qa"
    thread_id: str | None = None
    message_id: str | None = None  # 用户问题消息 ID（普通 QA 必填）
    answer_message_id: str | None = None  # 回链配对用，不作幂等键
    cited_chunk_ids: list[str] = Field(default_factory=list)  # 无证据传 []，不传 null


class ChunkIngestIn(BaseModel):
    idempotency_key: str  # 同一知识库内唯一
    kb_id: str
    text: str  # 原始用户问题，不含回答
    kind: ChunkKind = "qa"
    provenance: IngestProvenance = Field(default_factory=IngestProvenance)


class IngestAttachment(BaseModel):
    section_id: str | None = None  # 挂载到的 ChunkTree section（无树时 null）
    score: float = 0.0


class ChunkIngestOut(BaseModel):
    chunk_id: str
    created: bool  # 首次创建 True；幂等重放 False
    anchors: list[SourceAnchor] = Field(default_factory=list)
    attachment: IngestAttachment = Field(default_factory=IngestAttachment)


def image_thumb_url(image_id: str) -> str:
    return f"/api/v1/images/{image_id}/thumb"


def to_image_schema(row: ImageAssetRow) -> ImageAssetSchema:
    return ImageAssetSchema(
        id=row.id,
        page_id=row.page_id,
        bbox=row.bbox or [0.0, 0.0, 1.0, 1.0],
        thumb_url=image_thumb_url(row.id),
        category=row.category,
        vlm_status=row.vlm_status,
        vlm_desc=row.vlm_desc,
    )
