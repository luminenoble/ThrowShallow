"""摄取期图片门控的纯逻辑（零 app 依赖，只用 pymupdf）。

从 ``images.py`` 抽出：四个廉价物理信号 + 规则 ``classify`` + 逐图特征迭代
``iter_page_images``。抽成独立叶子模块的目的：

- ``images.py`` 的 ``stage_images``（落库）与 ``scripts/eval_image_gate.py``（离线评测）
  复用**同一份**门控逻辑，评测测的就是线上真实门控，杜绝重实现漂移。
- 本模块不 import 任何 ``app.*``，评测脚本可脱离 DB/config 直接按文件路径加载。

阈值均为 Demo 启发式占位（非论文数值），度量口径/局限/升级路径见
``docs/develop/ext-image-gate.md``，评测方案见 ``docs/develop/ext-image-gate-eval.md``。
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pymupdf

DECOR_AREA_RATIO = 0.03  # 面积 < 页面此比例 → 装饰
# 近纯色两阈值经 L2 联合扫描收紧（原 0.06/0.92）：两条规则是 OR，单调一条救不动误跳，
# 必须同收才能止住把白底稀疏表/低对比图误杀。std.02+dom.96 下硬误跳 0.087→0.014、
# 召回 0.724→0.796、成本节省 0.586→0.530（详见 ext-image-gate-eval.md 联合扫描一节）。
SOLID_STD_MAX = 0.02  # 归一化灰度标准差 ≤ 此值 → 近纯色
SOLID_DOMINANT_MIN = 0.96  # 单一灰度桶占比 ≥ 此值 → 接近空白（logo 底）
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


@dataclass
class PageImage:
    """逐图门控结果（评测与落库共用的中间产物）。"""

    index: int  # 页内 1-based 序号（去重后）
    rect: pymupdf.Rect  # 图在页面上的位置
    features: ImageFeatures
    category: str  # decorative / text_only / unknown
    vlm_status: str  # skipped / pending
    pixmap: pymupdf.Pixmap | None  # 归一后的缩略图（可复用于落图）；损坏图为 None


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


def iter_page_images(
    pdf: pymupdf.Document, page: pymupdf.Page, page_no: int
) -> Iterator[PageImage]:
    """逐个内嵌图片算特征 + 规则判定（去重后 1-based 序号）。

    ``stage_images`` 与离线评测共用此迭代器，确保「测的就是线上门控」。
    仅读取现成文字层与图像像素，**零云调用**。
    """
    page_rect = page.rect
    page_words = page.get_text("words")
    seen_rects: list[pymupdf.Rect] = []
    img_index = 0
    for img in page.get_images(full=True):
        xref = img[0]
        for rect in page.get_image_rects(xref):
            if any(_overlap_ratio(rect, r) > 0.9 for r in seen_rects):
                continue  # 同图多次引用/近重合，去重
            seen_rects.append(rect)
            img_index += 1

            pix = _prepare_pixmap(pdf, xref)
            if pix is not None:
                std_norm, dominant_ratio = _visual_complexity(pix)
            else:
                std_norm, dominant_ratio = 1.0, 0.0  # 损坏图视为复杂，宁 pending 不误跳
            feats = ImageFeatures(
                area_ratio=_area(rect) / max(_area(page_rect), 1e-6),
                text_overlap=_text_overlap(page_words, rect),
                std_norm=std_norm,
                dominant_ratio=dominant_ratio,
                page_no=page_no,
            )
            category, vlm_status = classify(feats)
            yield PageImage(img_index, rect, feats, category, vlm_status, pix)
