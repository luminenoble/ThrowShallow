"""内嵌图片切取 + 规则初筛 stage（摄取期门控第一道，高召回初筛）。

规则按四个廉价物理信号判定，命中任一「跳过」条件 → vlm_status=skipped：
- ``decorative``：面积 < 页面 3%（太小）；或近纯色/接近空白（灰度标准差极低或
  单一灰度占比极高，覆盖纯色块与 logo 底）
- ``text_only``：图区被页面文字层覆盖比 > 0.7（图落在正文文字上，信息与正文冗余）
- 其余 ``unknown`` → pending，问答/建图按需经 ImageGate 才触发 VLM

纯门控逻辑（特征/阈值/``classify``/``iter_page_images``）在 ``image_gate.py``，本模块
只负责 stage 编排与落库。阈值均为 Demo 启发式占位（非论文数值），只作高召回初筛 +
攒 GateDecision 训练集；度量口径、局限与升级路径见 ``docs/develop/ext-image-gate.md``，
离线评测见 ``docs/develop/ext-image-gate-eval.md``。
"""

from __future__ import annotations

import pymupdf
from sqlalchemy import select

from app.models import GateDecision, ImageAsset, Page

from .base import IngestContext
from .image_gate import (  # noqa: F401 —— 对外维持原导入面（测试/管线依赖）
    DECOR_AREA_RATIO,
    SOLID_DOMINANT_MIN,
    SOLID_STD_MAX,
    TEXT_OVERLAP_MIN,
    ImageFeatures,
    PageImage,
    classify,
    iter_page_images,
    thumb_key,
)
from .normalize import normalized_key

__all__ = ["stage_images", "ImageFeatures", "classify", "iter_page_images", "thumb_key"]


async def stage_images(ctx: IngestContext) -> dict:
    pdf_bytes = await ctx.storage.get(normalized_key(ctx.doc_id))
    async with ctx.session_factory() as session:
        stmt = select(Page).where(Page.doc_id == ctx.doc_id).order_by(Page.page_no)
        pages = {p.page_no: p.id for p in (await session.execute(stmt)).scalars()}
        stmt = select(ImageAsset.page_id).where(ImageAsset.doc_id == ctx.doc_id)
        done_pages = {r for r in (await session.execute(stmt)).scalars()}

    found = skipped = 0
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
        for index, page in enumerate(pdf):
            page_no = index + 1
            page_id = pages.get(page_no)
            if page_id is None or page_id in done_pages:
                continue  # 幂等：该页图片已入库
            page_rect = page.rect
            for item in iter_page_images(pdf, page, page_no):
                key = None
                if item.pixmap is not None:
                    try:
                        png = item.pixmap.tobytes("png")
                        key = thumb_key(ctx.doc_id, page_no, item.index)
                        await ctx.storage.put(key, png, "image/png")
                    except Exception:
                        key = None

                rect = item.rect
                bbox = [
                    rect.x0 / page_rect.width,
                    rect.y0 / page_rect.height,
                    rect.x1 / page_rect.width,
                    rect.y1 / page_rect.height,
                ]
                async with ctx.session_factory() as session:
                    asset = ImageAsset(
                        kb_id=ctx.kb_id,
                        page_id=page_id,
                        doc_id=ctx.doc_id,
                        bbox=bbox,
                        thumb_key=key,
                        category=item.category,
                        vlm_status=item.vlm_status,
                    )
                    session.add(asset)
                    await session.flush()
                    session.add(
                        GateDecision(
                            image_id=asset.id,
                            query="ingest",
                            features=item.features.as_dict(),
                            decision=(
                                "skipped" if item.vlm_status == "skipped" else "deferred"
                            ),
                            cost_saved=1.0,  # 相比「无脑全量 VLM」省下的即时调用
                        )
                    )
                    await session.commit()
                found += 1
                if item.vlm_status == "skipped":
                    skipped += 1
    return {"images": found, "skipped_by_rule": skipped}
