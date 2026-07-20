"""内嵌图片切取 + 规则初筛 stage（摄取期门控第一道，高召回初筛）。

规则按四个廉价物理信号判定，命中任一「跳过」条件 → vlm_status=skipped：
- ``decorative``：面积 < 页面 3%（太小）；或近纯色/接近空白（灰度标准差极低或
  单一灰度占比极高，覆盖纯色块与 logo 底）
- ``text_only``：图区被页面文字层覆盖比 > 0.7（图落在正文文字上，信息与正文冗余）
- 其余 ``unknown`` → pending，问答/建图按需经 ImageGate 才触发 VLM

阈值均为 Demo 启发式占位（非论文数值），只作高召回初筛 + 攒 GateDecision 训练集；
度量口径、局限与升级路径见 ``docs/develop/ext-image-gate.md``。
"""

from __future__ import annotations

from dataclasses import dataclass

import pymupdf
from sqlalchemy import select

from app.models import GateDecision, ImageAsset, Page

from .base import IngestContext
from .normalize import normalized_key

DECOR_AREA_RATIO = 0.03  # 面积 < 页面此比例 → 装饰
SOLID_STD_MAX = 0.06  # 归一化灰度标准差 ≤ 此值 → 近纯色
SOLID_DOMINANT_MIN = 0.92  # 单一灰度桶占比 ≥ 此值 → 接近空白（logo 底）
TEXT_OVERLAP_MIN = 0.7  # 图区被页面文字层覆盖 > 此值 → 文字截图/正文冗余
THUMB_MAX_EDGE = 512
_STATS_BUCKETS = 16
_STATS_MAX_SAMPLES = 4096


@dataclass
class ImageFeatures:
    """门控物理特征（同时写入 GateDecision.features，作 learned router 训练集）。"""

    area_ratio: float  # 图面积 / 页面积
    text_overlap: float  # 图区被页面文字层覆盖比（0..1）
    std_norm: float  # 缩略图归一化灰度标准差（0..1，越低越纯）
    dominant_ratio: float  # 单一灰度桶占比（0..1，越高越接近空白）
    page_no: int

    def as_dict(self) -> dict:
        return {
            "area_ratio": round(self.area_ratio, 4),
            "text_overlap": round(self.text_overlap, 4),
            "std_norm": round(self.std_norm, 4),
            "dominant_ratio": round(self.dominant_ratio, 4),
            "page_no": self.page_no,
        }


def thumb_key(doc_id: str, page_no: int, index: int) -> str:
    return f"images/{doc_id}/{page_no}-{index}.png"


def classify(f: ImageFeatures) -> tuple[str, str]:
    """规则初筛：返回 (category, vlm_status)。"""
    if f.area_ratio < DECOR_AREA_RATIO:
        return "decorative", "skipped"
    if f.std_norm <= SOLID_STD_MAX or f.dominant_ratio >= SOLID_DOMINANT_MIN:
        return "decorative", "skipped"  # 纯色块 / 接近空白 / logo 底
    if f.text_overlap > TEXT_OVERLAP_MIN:
        return "text_only", "skipped"  # 图落在正文文字层上 → 冗余
    return "unknown", "pending"


def _area(rect: pymupdf.Rect) -> float:
    return max(rect.width, 0.0) * max(rect.height, 0.0)


def _intersection_area(a: pymupdf.Rect, b: pymupdf.Rect) -> float:
    x0, y0 = max(a.x0, b.x0), max(a.y0, b.y0)
    x1, y1 = min(a.x1, b.x1), min(a.y1, b.y1)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0)


def _overlap_ratio(a: pymupdf.Rect, b: pymupdf.Rect) -> float:
    return _intersection_area(a, b) / max(_area(a), 1e-6)


def _text_overlap(words: list, rect: pymupdf.Rect) -> float:
    """图区被页面文字层单词框覆盖的面积比（单词框可能相邻，求和后钳到 1）。

    只捕捉「图落在页面文字层上」的冗余；纯栅格文字截图（无文字层）此值为 0，
    按设计不误跳、落到按需 VLM——见文档「局限」一节。
    """
    img_area = _area(rect)
    if img_area <= 0 or not words:
        return 0.0
    covered = sum(
        _intersection_area(pymupdf.Rect(w[0], w[1], w[2], w[3]), rect) for w in words
    )
    return min(covered / img_area, 1.0)


def _prepare_pixmap(pdf: pymupdf.Document, xref: int) -> pymupdf.Pixmap | None:
    """取图并归一到 RGB/灰度、缩到 ≤ THUMB_MAX_EDGE；损坏图返回 None。"""
    try:
        pix = pymupdf.Pixmap(pdf, xref)
        if pix.colorspace is None or pix.n > 4:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        edge = max(pix.width, pix.height, 1)
        if edge > THUMB_MAX_EDGE:
            scale = THUMB_MAX_EDGE / edge
            pix = pymupdf.Pixmap(pix, int(pix.width * scale), int(pix.height * scale), None)
        return pix
    except Exception:
        return None  # 个别损坏图片不阻断整页


def _visual_complexity(pix: pymupdf.Pixmap) -> tuple[float, float]:
    """从缩略图灰度直方图算 (std_norm, dominant_ratio)；纯色→(0,1)，纹理→(高,低)。"""
    try:
        n = pix.n
        data = pix.samples
        pixel_count = pix.width * pix.height
        if pixel_count == 0 or not data:
            return 1.0, 0.0
        step = max(1, pixel_count // _STATS_MAX_SAMPLES)
        buckets = [0] * _STATS_BUCKETS
        total = 0
        s = sq = 0.0
        for px in range(0, pixel_count, step):
            base = px * n
            if base + n > len(data):
                break
            g = (data[base] + data[base + 1] + data[base + 2]) // 3 if n >= 3 else data[base]
            s += g
            sq += g * g
            buckets[min(g * _STATS_BUCKETS // 256, _STATS_BUCKETS - 1)] += 1
            total += 1
        if total == 0:
            return 1.0, 0.0
        mean = s / total
        var = max(sq / total - mean * mean, 0.0)
        return (var**0.5) / 255.0, max(buckets) / total
    except Exception:
        return 1.0, 0.0  # 计算失败 → 视为复杂，不过度跳过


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
            page_words = page.get_text("words")
            seen_rects: list[pymupdf.Rect] = []
            img_index = 0
            for img in page.get_images(full=True):
                xref = img[0]
                for rect in page.get_image_rects(xref):
                    if any(_overlap_ratio(rect, r) > 0.9 for r in seen_rects):
                        continue
                    seen_rects.append(rect)
                    img_index += 1

                    pix = _prepare_pixmap(pdf, xref)
                    if pix is not None:
                        std_norm, dominant_ratio = _visual_complexity(pix)
                    else:
                        std_norm, dominant_ratio = 1.0, 0.0
                    feats = ImageFeatures(
                        area_ratio=_area(rect) / max(_area(page_rect), 1e-6),
                        text_overlap=_text_overlap(page_words, rect),
                        std_norm=std_norm,
                        dominant_ratio=dominant_ratio,
                        page_no=page_no,
                    )
                    category, vlm_status = classify(feats)

                    key = None
                    if pix is not None:
                        try:
                            png = pix.tobytes("png")
                            key = thumb_key(ctx.doc_id, page_no, img_index)
                            await ctx.storage.put(key, png, "image/png")
                        except Exception:
                            key = None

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
                            category=category,
                            vlm_status=vlm_status,
                        )
                        session.add(asset)
                        await session.flush()
                        session.add(
                            GateDecision(
                                image_id=asset.id,
                                query="ingest",
                                features=feats.as_dict(),
                                decision="skipped" if vlm_status == "skipped" else "deferred",
                                cost_saved=1.0,  # 相比「无脑全量 VLM」省下的即时调用
                            )
                        )
                        await session.commit()
                    found += 1
                    if vlm_status == "skipped":
                        skipped += 1
    return {"images": found, "skipped_by_rule": skipped}
