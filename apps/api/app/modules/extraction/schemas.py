"""EXT 端点出入参模型（与 interface-spec 数据契约一一对应；核心契约在 core.schemas）。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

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
