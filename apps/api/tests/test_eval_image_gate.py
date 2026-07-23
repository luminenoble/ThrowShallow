"""scripts/eval_image_gate.py 的数据整形/标签逻辑回归测试。

评测脚本落地时踩过两个坑，均在此锁死：
1. parquet 里 evidence_pages/sources 是**字符串化列表**（``'[5]'``），不能 ``list(str)`` 切成字符；
2. evidence_pages 基准（0/1-based）要按**拟合度**判，少数错误的 0 号页会误判 0-based。

只测纯函数，不触 DB/网络。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "eval_image_gate.py"


@pytest.fixture(scope="module")
def ev():
    spec = importlib.util.spec_from_file_location("eval_image_gate_mod", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclass 装饰器需模块已登记
    spec.loader.exec_module(mod)
    return mod


def test_as_list_parses_stringified_lists(ev):
    assert ev._as_list("[5]") == [5]
    assert ev._as_list("['Chart', 'Table']") == ["Chart", "Table"]
    assert ev._as_list("[]") == []
    assert ev._as_list([1, 2]) == [1, 2]
    assert ev._as_list(None) == []
    assert ev._as_list("Chart") == ["Chart"]  # 非列表字符串按单元素


def test_evidence_base_detection_prefers_fit(ev):
    """含 1 个错误的 0 号页，但整体是 1-based → 应判 1-based（offset=0）。"""
    page_counts = {"d.pdf": 10}
    rows = [
        {"doc_id": "d.pdf", "evidence_pages": "[10]", "evidence_sources": "['Chart']"},
        {"doc_id": "d.pdf", "evidence_pages": "[5]", "evidence_sources": "['Table']"},
        {"doc_id": "d.pdf", "evidence_pages": "[0]", "evidence_sources": "['Figure']"},
    ]
    pl = ev.build_page_labels(rows, page_counts)
    assert pl.offset == 0  # 1-based
    assert pl.labels["d.pdf"][10] == "visual"  # 页号未被 +1 平移
    assert pl.labels["d.pdf"][5] == "visual"


def test_evidence_base_detection_zero_based(ev):
    """页号 0..N-1 全落在 0-based 区间、且超出 1-based 上界 → 判 0-based（offset=1）。"""
    page_counts = {"d.pdf": 3}
    rows = [
        {"doc_id": "d.pdf", "evidence_pages": "[0]", "evidence_sources": "['Chart']"},
        {"doc_id": "d.pdf", "evidence_pages": "[2]", "evidence_sources": "['Table']"},
    ]
    pl = ev.build_page_labels(rows, page_counts)
    assert pl.offset == 1  # 0-based，+1 归一
    assert pl.labels["d.pdf"][1] == "visual"  # ep=0 → page_no 1
    assert pl.labels["d.pdf"][3] == "visual"  # ep=2 → page_no 3


def test_text_only_label_yields_to_visual(ev):
    """同页既被视觉题也被纯文本题引用 → 判 visual（视觉优先）。"""
    page_counts = {"d.pdf": 5}
    txt = "['Pure-text (Plain-text)']"
    rows = [
        {"doc_id": "d.pdf", "evidence_pages": "[2]", "evidence_sources": "['Chart']"},
        {"doc_id": "d.pdf", "evidence_pages": "[2]", "evidence_sources": txt},
        {"doc_id": "d.pdf", "evidence_pages": "[3]", "evidence_sources": txt},
    ]
    pl = ev.build_page_labels(rows, page_counts)
    assert pl.labels["d.pdf"][2] == "visual"
    assert pl.labels["d.pdf"][3] == "text_only"


def test_hard_vs_benign_miss_stratification(ev):
    """视觉页全被跳：只跳小图=良性/存疑；跳掉实心非小图=硬误跳。"""
    gate = ev.load_gate()

    def rec(doc, page, idx, label, status, area):
        return {
            "doc_id": doc, "page_no": page, "img_index": idx, "page_label": label,
            "category": "decorative", "vlm_status": status,
            "area_ratio": area, "text_overlap": 0.0, "std_norm": 0.5,
            "dominant_ratio": 0.1, "page_no_dummy": page, "n_page_images": 1,
        }

    records = [
        # 视觉页 A：只跳了一张小图（area<0.03）→ benign miss
        rec("a.pdf", 1, 1, "visual", "skipped", 0.01),
        # 视觉页 B：跳了一张实心大图（area≥0.03）→ hard miss
        rec("b.pdf", 1, 1, "visual", "skipped", 0.20),
        # 视觉页 C：保留了一张 → 命中，不算 miss
        rec("c.pdf", 1, 1, "visual", "pending", 0.20),
    ]
    m = ev.compute_metrics(records, gate)
    assert m["n_visual_pages_with_img"] == 3
    assert m["n_visual_pages_missed"] == 2
    assert m["n_hard_miss"] == 1  # 仅 B
    assert m["n_benign_miss"] == 1  # 仅 A
    assert m["page_recall_visual"] == pytest.approx(1 / 3)


def test_reclassify_follows_current_thresholds(ev):
    """复用缓存跑评测时，决策须按**当前**门控常量复算，不能沿用缓存里的旧 vlm_status。"""
    gate = ev.load_gate()
    rec = {  # 默认阈值下三条跳过规则都不触发 → pending
        "area_ratio": 0.2, "text_overlap": 0.0,
        "std_norm": 0.10, "dominant_ratio": 0.80, "page_no": 1,
        "vlm_status": "skipped",  # 故意放一个矛盾的旧缓存值
    }
    assert ev._reclassify(rec, gate) == ("unknown", "pending")  # 忽略缓存的 skipped
    orig = gate.SOLID_STD_MAX
    try:
        gate.SOLID_STD_MAX = 0.15  # 收紧近纯色阈值：std_norm 0.10 ≤ 0.15 → 该跳
        assert ev._reclassify(rec, gate)[1] == "skipped"
        assert ev._classify_status(rec, gate) == "skipped"
    finally:
        gate.SOLID_STD_MAX = orig


def test_pln_gold_canon_mapping(ev):
    """PubLayNet 类别 → (gold, 归一类名)；未知类返回 None。"""
    assert ev._pln_gold_canon("figure") == ("needs_vlm", "Picture")
    assert ev._pln_gold_canon("table") == ("needs_vlm", "Table")
    assert ev._pln_gold_canon("Text") == ("text_only", "Text")  # 大小写不敏感
    assert ev._pln_gold_canon("title") == ("text_only", "Title")
    assert ev._pln_gold_canon("list") == ("text_only", "List-item")
    assert ev._pln_gold_canon("caption") is None  # PubLayNet 无此类 → 跳过


def test_pln_page_records_synthetic(ev):
    """合成整页 JPEG（xyxy 框）：小图/表因面积被跳、纹理大图送 VLM、文本类归位。"""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=300, height=300)
    # 在 [10,10,110,110] 画黑白棋盘 → 高 std/低 dominant → 应 pending
    for i in range(10):
        for j in range(10):
            if (i + j) % 2 == 0:
                x, y = 10 + i * 10, 10 + j * 10
                page.draw_rect(pymupdf.Rect(x, y, x + 10, y + 10), fill=(0, 0, 0), color=None)
    img_bytes = page.get_pixmap().tobytes("jpg")
    doc.close()

    bboxes = [
        [10, 10, 110, 110],    # figure：面积 0.111 且有纹理 → needs_vlm
        [200, 200, 220, 220],  # table：面积 0.0044 < 3% → 被面积规则跳
        [10, 150, 290, 180],   # text：白底纯色 → 跳（gold=text_only）
    ]
    cats = ["figure", "table", "text"]
    recs = ev._pln_page_records(ev.load_gate(), img_bytes, bboxes, cats)
    by = {r["category"]: r for r in recs}
    assert len(recs) == 3
    assert by["Picture"]["gold"] == "needs_vlm" and by["Picture"]["pred"] == "needs_vlm"
    assert by["Table"]["gold"] == "needs_vlm" and by["Table"]["pred"] == "skip"  # 小面积误跳
    assert by["Table"]["area_ratio"] < 0.03
    assert by["Text"]["gold"] == "text_only"
