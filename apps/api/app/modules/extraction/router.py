"""EXT 资料提取 stub 端点：上传/文档/chunk/检索/页面渲染/图片/压缩（从 fixtures 读）。"""

from __future__ import annotations

import base64
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.errors import NotFoundError
from app.core.protocols import QuestionIngestCommand
from app.core.rbac import (
    RoleContext,
    assert_member,
    get_current_user,
    register_kb_resolver,
    require_role,
)
from app.core.schemas import Chunk, CompressedContext, ImageAsset
from app.core.tasks import TaskContext, get_task_service
from app.demo_data import (
    DEMO_KB,
    chunks_fixture,
    documents_fixture,
    images_fixture,
    kb_of,
)
from app.models import User
from app.modules.extraction.service import get_question_ingestor

router = APIRouter(tags=["extraction"])

for _param in ("doc_id", "page_id", "image_id", "chunk_id"):
    register_kb_resolver(_param, lambda _s, v: _resolve(v))


async def _resolve(value: str) -> str | None:
    return kb_of(value)


# 1x1 透明 PNG 占位（页面渲染图 stub）
_PLACEHOLDER_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


class CompressIn(BaseModel):
    query: str
    chunks: list[dict[str, Any]]
    token_budget: int = 1024


class QuestionProvenanceIn(BaseModel):
    origin: str
    thread_id: str
    message_id: str
    answer_message_id: str
    cited_chunk_ids: list[str] = Field(default_factory=list)


class QuestionIngestIn(BaseModel):
    idempotency_key: str
    kb_id: str
    text: str
    kind: str
    provenance: QuestionProvenanceIn


def _docs_for(kb_id: str) -> list[dict]:
    return [documents_fixture["document"]] if kb_id == DEMO_KB else []


@router.post("/kbs/{kb_id}/documents", status_code=202)
async def upload_document(
    kb_id: str,
    background: BackgroundTasks,
    file: UploadFile = File(...),
    ctx: RoleContext = Depends(require_role("editor")),
) -> dict:
    filename = file.filename or "upload.bin"

    async def _job(task_ctx: TaskContext, payload: dict) -> dict:
        await task_ctx.update(progress=0.3, stage="ocr")
        await task_ctx.update(progress=0.7, stage="chunking")
        return {"filename": payload["filename"], "kb_id": payload["kb_id"]}

    task_id = await get_task_service().enqueue(
        _job,
        {"filename": filename, "kb_id": kb_id},
        kb_id=kb_id,
        module="extraction",
        background=background,
    )
    return {"task_id": task_id}


@router.get("/kbs/{kb_id}/documents")
async def list_documents(kb_id: str, ctx: RoleContext = Depends(require_role("viewer"))) -> dict:
    items = _docs_for(kb_id)
    return {"items": items, "total": len(items), "page": 1, "size": len(items)}


@router.get("/documents/{doc_id}")
async def get_document(doc_id: str, ctx: RoleContext = Depends(require_role("viewer"))) -> dict:
    doc = documents_fixture["document"]
    if doc_id != doc["id"]:
        raise NotFoundError("文档不存在", code="DOCUMENT_NOT_FOUND")
    return {**doc, "pages": documents_fixture["pages"]}


@router.delete("/documents/{doc_id}", status_code=204)
async def delete_document(doc_id: str, ctx: RoleContext = Depends(require_role("editor"))) -> None:
    return None


@router.get("/documents/{doc_id}/chunks")
async def list_chunks(doc_id: str, ctx: RoleContext = Depends(require_role("viewer"))) -> dict:
    items = [Chunk(**c).model_dump() for c in chunks_fixture if c["doc_id"] == doc_id]
    return {"items": items, "total": len(items), "page": 1, "size": len(items)}


@router.get("/kbs/{kb_id}/chunks/search")
async def search_chunks(
    kb_id: str,
    q: str = "",
    k: int = 5,
    kinds: list[str] | None = Query(default=None),
    ctx: RoleContext = Depends(require_role("viewer")),
) -> dict:
    del ctx
    items = [
        chunk.model_dump(mode="json")
        for chunk in await get_question_ingestor().search(kb_id, q, k, kinds)
    ]
    return {"items": items, "total": len(items)}


@router.post("/internal/chunks/ingest")
async def ingest_question_chunk(
    body: QuestionIngestIn,
    response: Response,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    await assert_member(session, body.kb_id, user.id, "editor")
    if body.kind != "qa":
        from app.core.errors import ValidationFailed

        raise ValidationFailed("内部问题摄取仅支持 kind=qa", code="VALIDATION_CHUNK_KIND")
    result = await get_question_ingestor().ingest_question(
        QuestionIngestCommand(
            idempotency_key=body.idempotency_key,
            kb_id=body.kb_id,
            text=body.text,
            origin=body.provenance.origin,
            thread_id=body.provenance.thread_id,
            question_message_id=body.provenance.message_id,
            answer_message_id=body.provenance.answer_message_id,
            cited_chunk_ids=body.provenance.cited_chunk_ids,
        )
    )
    response.status_code = 201 if result.created else 200
    return {
        "chunk_id": result.chunk_id,
        "created": result.created,
        "anchors": [anchor.model_dump(mode="json") for anchor in result.anchors],
        "attachment": {"section_id": result.section_id, "score": None},
    }


@router.get("/pages/{page_id}/render")
async def render_page(page_id: str, ctx: RoleContext = Depends(require_role("viewer"))) -> Response:
    return Response(content=_PLACEHOLDER_PNG, media_type="image/png")


@router.get("/images/{image_id}", response_model=ImageAsset)
async def get_image(
    image_id: str, ctx: RoleContext = Depends(require_role("viewer"))
) -> ImageAsset:
    for img in images_fixture:
        if img["id"] == image_id:
            return ImageAsset(**img)
    raise NotFoundError("图片不存在", code="IMAGE_NOT_FOUND")


@router.post("/images/{image_id}/analyze", response_model=ImageAsset)
async def analyze_image(
    image_id: str, ctx: RoleContext = Depends(require_role("viewer"))
) -> ImageAsset:
    for img in images_fixture:
        if img["id"] == image_id:
            # stub：手动触发绕过门控，返回 vlm_status=done
            result = {
                **img,
                "vlm_status": "done",
                "vlm_desc": img.get("vlm_desc") or "VLM 识别结果占位",
            }
            return ImageAsset(**result)
    raise NotFoundError("图片不存在", code="IMAGE_NOT_FOUND")


@router.post("/internal/compress", response_model=CompressedContext)
async def compress(body: CompressIn, user: User = Depends(get_current_user)) -> CompressedContext:
    # stub：直通拼接并截断到预算，透传 anchors
    text_parts: list[str] = []
    anchor_map: dict[str, list] = {}
    for c in body.chunks:
        cid = c.get("id", "")
        text_parts.append(c.get("readable_md", ""))
        anchor_map[cid] = c.get("anchors", [])
    text = "\n\n".join(text_parts)[: body.token_budget * 4]
    return CompressedContext(
        text=text, anchor_map=anchor_map, token_len=min(len(text) // 4, body.token_budget)
    )
