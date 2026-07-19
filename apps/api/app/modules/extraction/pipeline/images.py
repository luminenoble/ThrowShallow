"""内嵌图片切取 + 规则初筛 stage。

规则（Demo 门控第一道）：
- ``decorative``：面积 < 页面 3% → vlm_status=skipped
- ``text_only``：图内文本字符占整页比 > 0.7（文字截图）→ vlm_status=skipped
- 其余 ``unknown`` → pending，问答/建图按需经 ImageGate 才触发 VLM

每条初筛决策写 GateDecision（features + cost_saved），既是 Demo 展示素材也是
将来 learned router 的训练集。
"""

from __future__ import annotations

import pymupdf
from sqlalchemy import select

from app.models import GateDecision, ImageAsset, Page

from .base import IngestContext
from .normalize import normalized_key

DECOR_AREA_RATIO = 0.03
TEXT_ONLY_CHAR_RATIO = 0.7
THUMB_MAX_EDGE = 512


def thumb_key(doc_id: str, page_no: int, index: int) -> str:
    return f"images/{doc_id}/{page_no}-{index}.png"


def classify(area_ratio: float, char_ratio: float) -> tuple[str, str]:
    """规则初筛：返回 (category, vlm_status)。"""
    if area_ratio < DECOR_AREA_RATIO:
        return "decorative", "skipped"
    if char_ratio > TEXT_ONLY_CHAR_RATIO:
        return "text_only", "skipped"
    return "unknown", "pending"


def _area(rect: pymupdf.Rect) -> float:
    return max(rect.width, 0.0) * max(rect.height, 0.0)


def _overlap_ratio(a: pymupdf.Rect, b: pymupdf.Rect) -> float:
    x0, y0 = max(a.x0, b.x0), max(a.y0, b.y0)
    x1, y1 = min(a.x1, b.x1), min(a.y1, b.y1)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0) / max(_area(a), 1e-6)


def _thumb_png(pdf: pymupdf.Document, xref: int) -> bytes | None:
    try:
        pix = pymupdf.Pixmap(pdf, xref)
        if pix.colorspace is None or pix.n > 4:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        scale = min(1.0, THUMB_MAX_EDGE / max(pix.width, pix.height, 1))
        if scale < 1.0:
            pix = pymupdf.Pixmap(pix, int(pix.width * scale), int(pix.height * scale), None)
        return pix.tobytes("png")
    except Exception:
        return None  # 个别损坏图片不阻断整页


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
            page_chars = len((page.get_text("text") or "").strip())
            seen_rects: list[pymupdf.Rect] = []
            img_index = 0
            for img in page.get_images(full=True):
                xref = img[0]
                for rect in page.get_image_rects(xref):
                    if any(_overlap_ratio(rect, r) > 0.9 for r in seen_rects):
                        continue
                    seen_rects.append(rect)
                    img_index += 1
                    area_ratio = _area(rect) / max(_area(page_rect), 1e-6)
                    chars_in = len((page.get_text("text", clip=rect) or "").strip())
                    char_ratio = chars_in / max(page_chars, 1)
                    category, vlm_status = classify(area_ratio, char_ratio)

                    png = _thumb_png(pdf, xref)
                    key = None
                    if png is not None:
                        key = thumb_key(ctx.doc_id, page_no, img_index)
                        await ctx.storage.put(key, png, "image/png")

                    bbox = [
                        rect.x0 / page_rect.width,
                        rect.y0 / page_rect.height,
                        rect.x1 / page_rect.width,
                        rect.y1 / page_rect.height,
                    ]
                    features = {
                        "area_ratio": round(area_ratio, 4),
                        "char_ratio": round(char_ratio, 4),
                        "page_no": page_no,
                    }
                    async with ctx.session_factory() as session:
                        asset = ImageAsset(
                            kb_id=ctx.kb_id,
                            page_id=page_id,
                            doc_id=ctx.doc_id,
                            bbox=bbox,
                            thumb_key=key,
                            category=category,
                            vlm_status=vlm_status,
                        )
                        session.add(asset)
                        await session.flush()
                        session.add(
                            GateDecision(
                                image_id=asset.id,
                                query="ingest",
                                features=features,
                                decision="skipped" if vlm_status == "skipped" else "deferred",
                                cost_saved=1.0,  # 相比「无脑全量 VLM」省下的即时调用
                            )
                        )
                        await session.commit()
                    found += 1
                    if vlm_status == "skipped":
                        skipped += 1
    return {"images": found, "skipped_by_rule": skipped}
