"""EXT 资料提取端点：上传/文档/chunk/图片/检索/compress（DB 实现，取代 M0 fixtures stub）。"""

from __future__ import annotations

import base64
import hashlib

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, Response, UploadFile
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.errors import NotFoundError, ValidationFailed
from app.core.rbac import (
    RoleContext,
    assert_member,
    get_current_user,
    register_kb_resolver,
    require_role,
)
from app.core.schemas import Chunk as ChunkSchema
from app.core.schemas import CompressedContext
from app.core.schemas import ImageAsset as ImageAssetSchema
from app.core.storage import get_storage
from app.core.tasks import TaskContext, get_task_service
from app.models import (
    Chunk,
    ChunkTreeNode,
    Document,
    ExamQuestion,
    GateDecision,
    ImageAsset,
    IngestStageRecord,
    Page,
    User,
)

from .pipeline import run_ingest
from .pipeline.normalize import doc_type_of, normalized_key
from .qa_ingest import ingest_question
from .schemas import (
    ChunkIngestIn,
    ChunkIngestOut,
    CompressIn,
    DocumentDetailOut,
    DocumentOut,
    DocumentTreeOut,
    IngestAttachment,
    PageOut,
    TreeNodeOut,
    UploadOut,
    to_image_schema,
)
from .service import get_compressor, get_image_gate, get_retriever, to_chunk_schema

router = APIRouter(tags=["extraction"])


def _column_resolver(model, id_column):
    async def _resolve(session: AsyncSession, value: str) -> str | None:
        return await session.scalar(select(model.kb_id).where(id_column == value))

    return _resolve


register_kb_resolver("doc_id", _column_resolver(Document, Document.id))
register_kb_resolver("page_id", _column_resolver(Page, Page.id))
register_kb_resolver("image_id", _column_resolver(ImageAsset, ImageAsset.id))
register_kb_resolver("chunk_id", _column_resolver(Chunk, Chunk.id))

# 1x1 透明 PNG：渲染图/缩略图缺失时的兜底（fixtures 种子无实际文件）
_PLACEHOLDER_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


async def _png_or_placeholder(key: str | None) -> Response:
    storage = get_storage()
    if key:
        try:
            return Response(content=await storage.get(key), media_type="image/png")
        except Exception:
            pass
    return Response(content=_PLACEHOLDER_PNG, media_type="image/png")


# ---- 上传与摄取 ----


@router.post("/kbs/{kb_id}/documents", status_code=202, response_model=UploadOut)
async def upload_document(
    kb_id: str,
    background: BackgroundTasks,
    file: UploadFile = File(...),
    ctx: RoleContext = Depends(require_role("editor")),
    session: AsyncSession = Depends(get_session),
) -> UploadOut:
    filename = file.filename or "upload.bin"
    try:
        doc_type = doc_type_of(filename)
    except Exception as exc:
        raise ValidationFailed(str(exc), code="UNSUPPORTED_FORMAT") from exc

    data = await file.read()
    if not data:
        raise ValidationFailed("上传文件为空", code="EMPTY_FILE")

    doc = Document(
        kb_id=kb_id,
        uploader_id=ctx.user.id,
        filename=filename,
        type="pdf" if doc_type == "pdf" else doc_type,
        status="queued",
    )
    session.add(doc)
    await session.flush()
    storage_key = f"uploads/{doc.id}/{filename}"
    await get_storage().put(storage_key, data, file.content_type)
    doc.storage_key = storage_key
    await session.commit()

    async def _job(task_ctx: TaskContext, payload: dict) -> dict:
        async def report(progress: float, stage: str) -> None:
            await task_ctx.update(progress=progress, stage=stage)

        return await run_ingest(
            payload["doc_id"], payload["kb_id"], payload["actor_id"], report
        )

    task_id = await get_task_service().enqueue(
        _job,
        {"doc_id": doc.id, "kb_id": kb_id, "actor_id": ctx.user.id},
        kb_id=kb_id,
        module="extraction",
        background=background,
    )
    return UploadOut(task_id=task_id, doc_id=doc.id)


# ---- 文档 ----


@router.get("/kbs/{kb_id}/documents")
async def list_documents(
    kb_id: str,
    page: int = 1,
    size: int = 50,
    ctx: RoleContext = Depends(require_role("viewer")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    total = await session.scalar(
        select(func.count()).select_from(Document).where(Document.kb_id == kb_id)
    )
    stmt = (
        select(Document)
        .where(Document.kb_id == kb_id)
        .order_by(Document.created_at)
        .offset((page - 1) * size)
        .limit(size)
    )
    items = [
        DocumentOut.model_validate(d, from_attributes=True).model_dump()
        for d in (await session.execute(stmt)).scalars()
    ]
    return {"items": items, "total": int(total or 0), "page": page, "size": size}


@router.get("/documents/{doc_id}", response_model=DocumentDetailOut)
async def get_document(
    doc_id: str,
    ctx: RoleContext = Depends(require_role("viewer")),
    session: AsyncSession = Depends(get_session),
) -> DocumentDetailOut:
    doc = await session.get(Document, doc_id)
    if doc is None:
        raise NotFoundError("文档不存在", code="DOCUMENT_NOT_FOUND")
    stmt = select(Page).where(Page.doc_id == doc_id).order_by(Page.page_no)
    pages = [
        PageOut.model_validate(p, from_attributes=True)
        for p in (await session.execute(stmt)).scalars()
    ]
    detail = DocumentDetailOut.model_validate(doc, from_attributes=True)
    detail.pages = pages
    return detail


@router.delete("/documents/{doc_id}", status_code=204)
async def delete_document(
    doc_id: str,
    ctx: RoleContext = Depends(require_role("editor")),
    session: AsyncSession = Depends(get_session),
) -> None:
    doc = await session.get(Document, doc_id)
    if doc is None:
        raise NotFoundError("文档不存在", code="DOCUMENT_NOT_FOUND")

    storage = get_storage()
    keys: list[str] = [k for k in (doc.storage_key, normalized_key(doc_id)) if k]
    pages = list((await session.execute(select(Page).where(Page.doc_id == doc_id))).scalars())
    keys += [p.render_key for p in pages if p.render_key]
    images = list(
        (await session.execute(select(ImageAsset).where(ImageAsset.doc_id == doc_id))).scalars()
    )
    keys += [i.thumb_key for i in images if i.thumb_key]

    image_ids = [i.id for i in images]
    if image_ids:
        await session.execute(delete(GateDecision).where(GateDecision.image_id.in_(image_ids)))
    # 先摘除挂到本文档树 section 的 QA 问题块（doc_id=null，不随下面按 doc_id 删除），
    # 再删逻辑树节点，避免悬挂外键
    node_ids = list(
        (
            await session.execute(
                select(ChunkTreeNode.id).where(ChunkTreeNode.doc_id == doc_id)
            )
        ).scalars()
    )
    if node_ids:
        await session.execute(
            update(Chunk).where(Chunk.section_id.in_(node_ids)).values(section_id=None)
        )
    await session.execute(delete(ChunkTreeNode).where(ChunkTreeNode.doc_id == doc_id))
    for model in (ImageAsset, Chunk, ExamQuestion, IngestStageRecord, Page):
        await session.execute(delete(model).where(model.doc_id == doc_id))
    await session.delete(doc)
    await session.commit()

    for key in keys:  # 存储清理尽力而为，不阻塞删除
        try:
            await storage.delete(key)
        except Exception:
            pass


# ---- Chunk 与检索 ----


@router.get("/documents/{doc_id}/chunks")
async def list_chunks(
    doc_id: str,
    ctx: RoleContext = Depends(require_role("viewer")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    stmt = select(Chunk).where(Chunk.doc_id == doc_id).order_by(Chunk.created_at, Chunk.id)
    items = [to_chunk_schema(c).model_dump() for c in (await session.execute(stmt)).scalars()]
    return {"items": items, "total": len(items), "page": 1, "size": len(items)}


@router.get("/kbs/{kb_id}/chunks/search")
async def search_chunks(
    kb_id: str,
    q: str = "",
    k: int = 5,
    kinds: list[str] | None = Query(None),  # 可重复 ?kinds=concept&kinds=example，也容忍逗号分隔
    granularity: str = "chunk",  # chunk | section | auto
    ctx: RoleContext = Depends(require_role("viewer")),
) -> dict:
    kind_list = None
    if kinds:
        kind_list = [x.strip() for item in kinds for x in item.split(",") if x.strip()]
    if granularity not in ("chunk", "section", "auto"):
        granularity = "chunk"
    # kinds 省略 → Retriever 默认排除 kind=qa
    results = await get_retriever().search(kb_id, q, k, kind_list, granularity)
    return {"items": [c.model_dump() for c in results], "total": len(results)}


@router.get("/documents/{doc_id}/tree", response_model=DocumentTreeOut)
async def get_document_tree(
    doc_id: str,
    ctx: RoleContext = Depends(require_role("viewer")),
    session: AsyncSession = Depends(get_session),
) -> DocumentTreeOut:
    doc = await session.get(Document, doc_id)
    if doc is None:
        raise NotFoundError("文档不存在", code="DOCUMENT_NOT_FOUND")
    nodes = list(
        (
            await session.execute(
                select(ChunkTreeNode).where(ChunkTreeNode.doc_id == doc_id)
            )
        ).scalars()
    )
    if not nodes:
        return DocumentTreeOut(document_id=doc_id, tree_version=0, roots=[])

    node_ids = [n.id for n in nodes]
    qa_by_section: dict[str, list[str]] = {}
    for cid, sid in (
        await session.execute(
            select(Chunk.id, Chunk.section_id).where(
                Chunk.section_id.in_(node_ids), Chunk.kind == "qa"
            )
        )
    ).all():
        qa_by_section.setdefault(sid, []).append(cid)

    children_of: dict[str | None, list[ChunkTreeNode]] = {}
    for node in nodes:
        children_of.setdefault(node.parent_id, []).append(node)
    for siblings in children_of.values():
        siblings.sort(key=lambda n: n.seq)

    def build(section: ChunkTreeNode) -> TreeNodeOut:
        kids = children_of.get(section.id, [])
        chunk_ids = [cid for le in kids if le.level == "leaf" for cid in (le.chunk_refs or [])]
        return TreeNodeOut(
            id=section.id,
            title=section.title,
            level=section.level,
            page_start=section.page_start,
            page_end=section.page_end,
            summary_md=section.summary_md,
            chunk_ids=chunk_ids,
            question_chunk_ids=qa_by_section.get(section.id, []),
            children=[build(c) for c in kids if c.level == "section"],
        )

    root = next((n for n in nodes if n.level == "doc"), None)
    top = children_of.get(root.id, []) if root else [
        n for n in nodes if n.level == "section" and n.parent_id is None
    ]
    roots = [build(s) for s in top if s.level == "section"]
    # 结构内容指纹：节点集合/层级/区间变化即变（供 MAP 判定「树是否变了」）
    fingerprint = "|".join(
        sorted(f"{n.id}:{n.parent_id}:{n.seq}:{n.page_start}:{n.page_end}" for n in nodes)
    )
    version = int(hashlib.sha1(fingerprint.encode("utf-8")).hexdigest()[:8], 16)
    return DocumentTreeOut(document_id=doc_id, tree_version=version, roots=roots)


# ---- 页面渲染与图片 ----


@router.get("/pages/{page_id}/render")
async def render_page(
    page_id: str,
    ctx: RoleContext = Depends(require_role("viewer")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    page = await session.get(Page, page_id)
    if page is None:
        raise NotFoundError("页面不存在", code="PAGE_NOT_FOUND")
    return await _png_or_placeholder(page.render_key)


@router.get("/images/{image_id}", response_model=ImageAssetSchema)
async def get_image(
    image_id: str,
    ctx: RoleContext = Depends(require_role("viewer")),
    session: AsyncSession = Depends(get_session),
) -> ImageAssetSchema:
    row = await session.get(ImageAsset, image_id)
    if row is None:
        raise NotFoundError("图片不存在", code="IMAGE_NOT_FOUND")
    return to_image_schema(row)


@router.get("/images/{image_id}/thumb")
async def get_image_thumb(
    image_id: str,
    ctx: RoleContext = Depends(require_role("viewer")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    row = await session.get(ImageAsset, image_id)
    if row is None:
        raise NotFoundError("图片不存在", code="IMAGE_NOT_FOUND")
    return await _png_or_placeholder(row.thumb_key)


@router.post("/images/{image_id}/analyze", response_model=ImageAssetSchema)
async def analyze_image(
    image_id: str, ctx: RoleContext = Depends(require_role("viewer"))
) -> ImageAssetSchema:
    # 手动触发绕过门控（force=True），已分析的直接回缓存
    row = await get_image_gate().ensure_analyzed(image_id, reason="manual", force=True)
    return to_image_schema(row)


# ---- 问题摄取（internal）----


@router.post("/internal/chunks/ingest", response_model=ChunkIngestOut, status_code=201)
async def ingest_chunk(
    body: ChunkIngestIn,
    response: Response,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChunkIngestOut:
    # 写数据 → 要 editor（与 adopt 同级）；kb_id 在 body，内联校验成员角色
    await assert_member(session, body.kb_id, user.id, "editor")
    chunk, created, score = await ingest_question(session, body)
    if not created:
        response.status_code = 200  # 幂等重放
    return ChunkIngestOut(
        chunk_id=chunk.id,
        created=created,
        anchors=chunk.anchors or [],
        attachment=IngestAttachment(section_id=chunk.section_id, score=round(score, 4)),
    )


# ---- 问答期压缩（internal）----


@router.post("/internal/compress", response_model=CompressedContext)
async def compress(body: CompressIn, user: User = Depends(get_current_user)) -> CompressedContext:
    chunks: list[ChunkSchema] = []
    for raw in body.chunks:
        try:
            chunks.append(ChunkSchema.model_validate(raw))
        except Exception:  # 宽容缺字段的调用方（QA stub 期），尽量不 400
            chunks.append(
                ChunkSchema(
                    id=str(raw.get("id", "")),
                    kb_id=str(raw.get("kb_id", "")),
                    doc_id=str(raw.get("doc_id", "")),
                    readable_md=str(raw.get("readable_md", "")),
                    summary=str(raw.get("summary", "")),
                    anchors=raw.get("anchors") or [],
                    image_refs=raw.get("image_refs") or [],
                    kind=raw.get("kind") if raw.get("kind") else "concept",
                    token_len=int(raw.get("token_len", 0)),
                )
            )
    return await get_compressor().compress(body.query, chunks, body.token_budget)
