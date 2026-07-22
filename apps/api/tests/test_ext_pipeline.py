"""EXT 摄取管线：上传→全链路→溯源/幂等（云 AI 全 Mock，不出网）。"""

from __future__ import annotations

import pymupdf
import pytest
from sqlalchemy import func, select

from app.core.db import async_session_maker
from app.models import Chunk, GateDecision, ImageAsset, IngestStageRecord, Page
from tests._ai_mocks import llm_calls_matching
from tests._helpers import auth_header


def _gradient_pixmap(size: int = 64) -> pymupdf.Pixmap:
    """带纹理的 RGB 图：灰度标准差高、无主色 → 门控判为复杂图形（unknown/pending）。"""
    data = bytearray()
    for y in range(size):
        for x in range(size):
            data += bytes(
                ((x * 255) // size, (y * 255) // size, ((x + y) * 255) // (2 * size))
            )
    return pymupdf.Pixmap(pymupdf.csRGB, size, size, bytes(data), False)


def make_lecture_pdf() -> bytes:
    """两页讲义：P1 带文本层；P2 一大一小两张内嵌图片（无文本 → 图片规则可控）。"""
    doc = pymupdf.open()
    page1 = doc.new_page()
    page1.insert_text(
        (60, 80),
        "进程管理概述\n进程是程序的一次执行过程，是系统进行资源分配和调度的基本单位。\n"
        "进程有就绪、运行、阻塞等基本状态。",
        fontsize=12,
        fontname="china-s",  # 内置 CJK 字体；默认 helv 无法编码中文
    )
    page2 = doc.new_page()
    # 大图有纹理（非纯色）且不落在文字上 → unknown/pending
    page2.insert_image(pymupdf.Rect(100, 100, 400, 400), pixmap=_gradient_pixmap())
    small = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20))
    small.clear_with(30)
    page2.insert_image(pymupdf.Rect(500, 780, 530, 810), pixmap=small)  # <3% → decorative
    return doc.tobytes()


async def _upload_and_wait(client, kb, headers, filename="操作系统讲义2.pdf") -> tuple[str, str]:
    r = await client.post(
        f"/kbs/{kb}/documents",
        files={"file": (filename, make_lecture_pdf(), "application/pdf")},
        headers=headers,
    )
    assert r.status_code == 202, r.text
    task_id, doc_id = r.json()["task_id"], r.json()["doc_id"]
    r = await client.get(f"/tasks/{task_id}", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "done", r.json()
    return task_id, doc_id


async def test_upload_ingest_end_to_end(client, demo, ai_mock):
    kb = demo["KB"]
    oh = auth_header(demo["OWNER"])
    _, doc_id = await _upload_and_wait(client, kb, oh)

    # 文档与页
    r = await client.get(f"/documents/{doc_id}", headers=oh)
    body = r.json()
    assert body["status"] == "done" and body["page_count"] == 2
    assert len(body["pages"]) == 2 and body["pages"][0]["ocr_text"].startswith("进程管理")

    # P1 有文本层 → 0 次 OCR 云调用（成本门控）
    assert llm_calls_matching(ai_mock, "识别图中文字") == 1  # 仅 P2（无文本层的图片页）

    # Chunk 可读化 + anchors 可溯源
    r = await client.get(f"/documents/{doc_id}/chunks", headers=oh)
    chunks = r.json()["items"]
    assert r.json()["total"] >= 2
    for chunk in chunks:
        assert chunk["readable_md"] and chunk["summary"]
        assert chunk["anchors"], "每个 chunk 必须携带 SourceAnchor"
        for anchor in chunk["anchors"]:
            assert anchor["doc_id"] == doc_id and 1 <= anchor["page_no"] <= 2

    # 页面渲染图（真实 PNG，非占位）
    page_id = body["pages"][0]["id"]
    r = await client.get(f"/pages/{page_id}/render", headers=oh)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert len(r.content) > 100

    # 图片规则初筛：小图 decorative/skipped，大图 pending；决策已写 GateDecision
    async with async_session_maker() as session:
        images = list(
            (await session.execute(select(ImageAsset).where(ImageAsset.doc_id == doc_id)))
            .scalars()
        )
        assert {i.category for i in images} == {"decorative", "unknown"}
        assert {i.vlm_status for i in images} == {"skipped", "pending"}
        decisions = (
            await session.execute(
                select(func.count())
                .select_from(GateDecision)
                .where(GateDecision.image_id.in_([i.id for i in images]))
            )
        ).scalar()
        assert decisions == len(images)
        # 向量化已完成
        embedded = list(
            (
                await session.execute(
                    select(Chunk).where(Chunk.doc_id == doc_id, Chunk.embedding.is_not(None))
                )
            ).scalars()
        )
        assert len(embedded) == len(chunks)

    # 纯文本讲义 → 0 次 VLM 调用（验收：门控生效）
    assert llm_calls_matching(ai_mock, "描述这张图片") == 0

    # doc.ingested 事件已发
    r = await client.get(f"/kbs/{kb}/events?since=0", headers=oh)
    types = [e["event_type"] for e in r.json()["events"]]
    assert "doc.ingested" in types

    # 检索端点（向量 + 关键词混合路径）
    r = await client.get(f"/kbs/{kb}/chunks/search?q=进程&k=3", headers=oh)
    assert r.status_code == 200 and 0 < len(r.json()["items"]) <= 3


def make_solid_image_pdf() -> bytes:
    """一页：一张大面积（~18%）但近纯色的图（logo 底/装饰）。"""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 780), "纯色图片测试页。", fontsize=12, fontname="china-s")
    solid = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 200))
    solid.clear_with(200)
    page.insert_image(pymupdf.Rect(100, 100, 400, 400), pixmap=solid)
    return doc.tobytes()


async def test_solid_large_image_skipped_by_color_rule(client, demo, ai_mock):
    """大面积但近纯色的图应被颜色规则判为 decorative/skipped（非面积规则触发）。"""
    kb = demo["KB"]
    oh = auth_header(demo["OWNER"])
    r = await client.post(
        f"/kbs/{kb}/documents",
        files={"file": ("纯色图.pdf", make_solid_image_pdf(), "application/pdf")},
        headers=oh,
    )
    task_id, doc_id = r.json()["task_id"], r.json()["doc_id"]
    r = await client.get(f"/tasks/{task_id}", headers=oh)
    assert r.json()["status"] == "done", r.json()

    async with async_session_maker() as session:
        images = list(
            (await session.execute(select(ImageAsset).where(ImageAsset.doc_id == doc_id)))
            .scalars()
        )
        assert len(images) == 1
        img = images[0]
        assert (img.category, img.vlm_status) == ("decorative", "skipped")
        decision = (
            await session.execute(
                select(GateDecision).where(GateDecision.image_id == img.id)
            )
        ).scalars().first()
        # 面积不小（~18%）→ 面积规则不触发；靠近纯色特征判定
        assert decision.features["area_ratio"] > 0.03
        assert decision.features["std_norm"] <= 0.06
        assert decision.decision == "skipped"
    # 未触发按需 VLM
    assert llm_calls_matching(ai_mock, "描述这张图片") == 0


async def test_pipeline_idempotent_rerun(client, demo, ai_mock):
    """同一文档重复触发管线不产生重复数据（验收项）。"""
    from app.modules.extraction.pipeline import run_ingest

    kb = demo["KB"]
    oh = auth_header(demo["OWNER"])
    _, doc_id = await _upload_and_wait(client, kb, oh)

    async def counts() -> tuple[int, ...]:
        out: list[int] = []
        async with async_session_maker() as session:
            for model in (Page, Chunk, ImageAsset):
                stmt = select(func.count()).select_from(model).where(model.doc_id == doc_id)
                out.append((await session.execute(stmt)).scalar())
        return tuple(out)

    before = await counts()
    await run_ingest(doc_id, kb)  # 重跑全链路：stage 记录应全部跳过
    assert await counts() == before
    async with async_session_maker() as session:
        stages = (
            await session.execute(
                select(func.count())
                .select_from(IngestStageRecord)
                .where(IngestStageRecord.doc_id == doc_id, IngestStageRecord.status == "done")
            )
        ).scalar()
        assert stages == 8


async def test_exam_doc_triggers_extraction(client, demo, ai_mock):
    """文件名命中往年题特征 → ExamQuestion 抽取。"""
    from app.models import ExamQuestion

    kb = demo["KB"]
    oh = auth_header(demo["OWNER"])
    _, doc_id = await _upload_and_wait(client, kb, oh, filename="操作系统期末试卷.pdf")
    async with async_session_maker() as session:
        questions = list(
            (await session.execute(select(ExamQuestion).where(ExamQuestion.doc_id == doc_id)))
            .scalars()
        )
    assert len(questions) == 1
    assert questions[0].stem.startswith("什么是进程")
    assert questions[0].chunk_refs, "试题应回链到来源 chunk"


async def test_upload_rejects_unsupported_format(client, demo):
    r = await client.post(
        f"/kbs/{demo['KB']}/documents",
        files={"file": ("evil.xyz", b"whatever", "application/octet-stream")},
        headers=auth_header(demo["OWNER"]),
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "UNSUPPORTED_FORMAT"


async def test_upload_requires_editor(client, demo):
    """viewer 角色不能上传（require_role 门槛）。"""
    import uuid

    from app.core.db import async_session_maker as sm
    from app.models import KbMember, User

    async with sm() as session:
        viewer = User(
            email=f"viewer-{uuid.uuid4().hex[:6]}@demo.dev",
            password_hash="x",
            display_name="viewer",
        )
        session.add(viewer)
        await session.flush()
        session.add(KbMember(kb_id=demo["KB"], user_id=viewer.id, role="viewer"))
        await session.commit()
        viewer_id = viewer.id

    r = await client.post(
        f"/kbs/{demo['KB']}/documents",
        files={"file": ("讲义.pdf", b"%PDF-1.4", "application/pdf")},
        headers=auth_header(viewer_id),
    )
    assert r.status_code == 403


async def test_delete_document_cascades(client, demo, ai_mock):
    kb = demo["KB"]
    oh = auth_header(demo["OWNER"])
    _, doc_id = await _upload_and_wait(client, kb, oh)

    r = await client.delete(f"/documents/{doc_id}", headers=oh)
    assert r.status_code == 204
    async with async_session_maker() as session:
        for model in (Page, Chunk, ImageAsset, IngestStageRecord):
            count = (
                await session.execute(
                    select(func.count()).select_from(model).where(model.doc_id == doc_id)
                )
            ).scalar()
            assert count == 0, f"{model.__name__} 未清理"
    r = await client.get(f"/documents/{doc_id}", headers=oh)
    assert r.status_code == 404


@pytest.mark.parametrize("query,expect_hit", [("进程", True), ("不存在的词汇xyz", True)])
async def test_search_keyword_fallback(client, demo, query, expect_hit):
    """fixtures 种子无向量 → 关键词路径，无云调用也可检索。"""
    r = await client.get(
        f"/kbs/{demo['KB']}/chunks/search?q={query}&k=5", headers=auth_header(demo["OWNER"])
    )
    assert r.status_code == 200
    assert (len(r.json()["items"]) > 0) == expect_hit  # 无命中时保底返回
