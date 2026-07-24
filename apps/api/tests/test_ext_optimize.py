"""EXT 优化层：图片门控规则与缓存、上下文压缩、向量检索排序（云 AI 全 Mock）。"""

from __future__ import annotations

import respx
from sqlalchemy import select

from app.core.db import async_session_maker
from app.core.schemas import Chunk as ChunkSchema
from app.core.schemas import SourceAnchor
from app.models import Chunk, Document, GateDecision, ImageAsset, Page
from app.modules.extraction.optimize.compressor import LlmContextCompressor
from app.modules.extraction.optimize.gate import RuleImageGate
from app.modules.extraction.pipeline.images import ImageFeatures, classify
from app.modules.extraction.service import DbRetriever
from tests._ai_mocks import fake_embedding, llm_calls_matching
from tests._helpers import auth_header


def _feat(area_ratio, text_overlap=0.0, std_norm=0.5, dominant_ratio=0.2):
    return ImageFeatures(
        area_ratio=area_ratio,
        text_overlap=text_overlap,
        std_norm=std_norm,
        dominant_ratio=dominant_ratio,
        page_no=1,
    )


def test_gate_rules():
    # 面积过小 → 装饰
    assert classify(_feat(0.01)) == ("decorative", "skipped")
    # 近纯色（标准差极低）→ 装饰（纯色块/logo 底）；阈值 SOLID_STD_MAX=0.02
    assert classify(_feat(0.3, std_norm=0.01)) == ("decorative", "skipped")
    # 接近空白（单一灰度占比极高）→ 装饰；阈值 SOLID_DOMINANT_MIN=0.96，取 0.97 越过
    assert classify(_feat(0.3, dominant_ratio=0.97)) == ("decorative", "skipped")
    # 图落在页面文字层上 → 文字截图/冗余
    assert classify(_feat(0.5, text_overlap=0.9)) == ("text_only", "skipped")
    # 复杂图形、无文字重叠 → 待定，交给按需 VLM
    assert classify(_feat(0.2, text_overlap=0.1)) == ("unknown", "pending")


async def _seed_image(demo, category: str, vlm_status: str) -> str:
    async with async_session_maker() as session:
        doc = (await session.execute(select(Document))).scalars().first()
        page = (await session.execute(select(Page))).scalars().first()
        asset = ImageAsset(
            kb_id=demo["KB"],
            page_id=page.id,
            doc_id=doc.id,
            bbox=[0.1, 0.1, 0.5, 0.5],
            category=category,
            vlm_status=vlm_status,
        )
        session.add(asset)
        await session.commit()
        return asset.id


async def test_gate_skip_analyze_cache_flow(demo, ai_mock):
    """skipped 不调 VLM；force 触发一次真调用；再次调用回缓存——决策全程落日志。"""
    image_id = await _seed_image(demo, "decorative", "skipped")
    gate = RuleImageGate()

    row = await gate.ensure_analyzed(image_id, reason="qa-auto")
    assert row.vlm_status == "skipped" and llm_calls_matching(ai_mock, "描述这张图片") == 0

    row = await gate.ensure_analyzed(image_id, reason="manual", force=True)
    assert row.vlm_status == "done" and row.vlm_desc
    assert row.category == "structural"  # VLM 修正类别
    assert llm_calls_matching(ai_mock, "描述这张图片") == 1

    row = await gate.ensure_analyzed(image_id, reason="qa-auto")
    assert row.vlm_status == "done"
    assert llm_calls_matching(ai_mock, "描述这张图片") == 1  # 缓存命中，不再调用

    async with async_session_maker() as session:
        stmt = select(GateDecision).where(GateDecision.image_id == image_id)
        decisions = [d.decision for d in (await session.execute(stmt)).scalars()]
    # 时序已由上面的 VLM 调用计数验证；sqlite 秒级时间戳排序不稳定，这里只断言决策集合
    assert sorted(decisions) == ["analyzed", "cached", "skipped"]


async def test_analyze_endpoint_bypasses_gate(client, demo, ai_mock):
    """`/images/{id}/analyze` 手动触发绕过门控（验收项）。"""
    image_id = await _seed_image(demo, "text_only", "skipped")
    r = await client.post(f"/images/{image_id}/analyze", headers=auth_header(demo["OWNER"]))
    assert r.status_code == 200 and r.json()["vlm_status"] == "done"
    assert llm_calls_matching(ai_mock, "描述这张图片") == 1


def _chunk(idx: int, text: str, token_len: int = 100) -> ChunkSchema:
    return ChunkSchema(
        id=f"ck-{idx}",
        kb_id="kb",
        doc_id="doc",
        readable_md=text,
        summary=text[:20],
        anchors=[SourceAnchor(doc_id="doc", page_no=idx)],
        kind="concept",
        token_len=token_len,
    )


async def test_compressor_passthrough_within_budget(db_setup, ai_mock):
    """未超预算 → 原文直通，0 次 LLM 调用。"""
    result = await LlmContextCompressor().compress("q", [_chunk(1, "短文本")], token_budget=1024)
    assert "短文本" in result.text
    assert result.anchor_map["ck-1"][0].page_no == 1
    assert llm_calls_matching(ai_mock, "上下文压缩") == 0


async def test_compressor_llm_and_anchor_map(db_setup, ai_mock):
    # db_setup 必须在场：网关每次调用落 ApiUsage 记账，表不存在会触发降级路径
    chunks = [_chunk(i, f"第 {i} 段正文。" * 200) for i in range(1, 4)]
    result = await LlmContextCompressor().compress("什么是进程", chunks, token_budget=64)
    assert result.text == "[C1] 压缩后的上下文（mock）"
    assert set(result.anchor_map) == {"ck-1", "ck-2", "ck-3"}  # anchors 必须透传
    assert result.token_len <= 64


async def test_compressor_fallback_on_llm_error():
    """LLM 不可用 → 按预算截断降级，链路不断。"""
    with respx.mock(assert_all_called=False) as mock:
        mock.post(url__regex=r"http://litellm\.test/.*").mock(side_effect=Exception("down"))
        chunks = [_chunk(i, f"第 {i} 段正文。" * 100) for i in range(1, 4)]
        result = await LlmContextCompressor().compress("q", chunks, token_budget=32)
    assert result.text and result.token_len <= 32
    assert set(result.anchor_map) == {"ck-1", "ck-2", "ck-3"}


async def test_retriever_vector_ranking(demo, ai_mock):
    """有向量的库走 embed + 余弦排序；kinds 过滤生效。"""
    from app.modules.extraction.pipeline.embed import embed_input

    async with async_session_maker() as session:
        rows = list((await session.execute(select(Chunk))).scalars())
        for row in rows:
            row.embedding = fake_embedding(embed_input(row))
        target = rows[3]
        await session.commit()
        target_id, target_text = target.id, embed_input(target)

    retriever = DbRetriever()
    # 查询文本与目标 chunk 的 embed 输入一致 → 假向量相同 → 余弦=1 应排第一
    results = await retriever.search(demo["KB"], target_text, k=3)
    assert results[0].id == target_id

    exam_only = await retriever.search(demo["KB"], "题", k=10, kinds=["exam_question"])
    assert all(c.kind == "exam_question" for c in exam_only)
