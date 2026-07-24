#!/usr/bin/env python
"""图片门控（ImageGate）无人工标注离线评测。

复用 ``apps/api/app/modules/extraction/pipeline/image_gate.py`` 的**纯**门控逻辑
（``iter_page_images`` / ``classify`` / ``ImageFeatures``）——测的就是线上摄取期门控，
不重实现、不漂移。方案与度量口径见 ``docs/develop/ext-image-gate-eval.md``。

三条全自动路线（无我方标注）：

  L2  MMLongBench-Doc 证据模态弱标签（零云调用，本文件已实现并可跑）
      每题带 evidence_pages + evidence_sources∈{Chart/Table/Figure/...}。含视觉证据的
      页 → 该页视觉元素「需要 VLM」（模型无关弱标签）。据此算**页级门控召回**
      （误跳率的补）+ 成本节省 + 阈值扫描。

  L3  反事实图消融（跑 VLM，金标；--mode l3，服务器执行）
      遮图前后 VLM 答案是否翻转 → 图对回答的**效用**标签；self-consistency 投票降噪。

  L1  SlideVQA 纯类别子集（gated 数据集，--mode l1 先做 schema introspection）
      需 HF_TOKEN + 接受 NTT 许可；本脚本先打印真实列名，确认类别字段后再定标签映射。

指标优先级（workflow.md）：**门控召回（误跳率）> 成本节省 > 分类 P/R/F1**。

用法：
    uv run --with pyarrow python scripts/eval_image_gate.py l2 \\
        --report out/l2-report.md --cache out/l2-cache.jsonl
    uv run --with pyarrow python scripts/eval_image_gate.py l1 --inspect
    python scripts/eval_image_gate.py l3 --cache out/l2-cache.jsonl ...   # 服务器
"""

from __future__ import annotations

import argparse
import ast
import base64
import concurrent.futures as cf
import importlib.util
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import pymupdf

REPO = Path(__file__).resolve().parents[1]
GATE_PATH = REPO / "apps/api/app/modules/extraction/pipeline/image_gate.py"

# 视觉证据模态：这些证据来源意味着「该页有需要看图才能答的视觉元素」。
# MMLongBench-Doc 实际取值 {Chart, Table, Figure, Pure-text (Plain-text),
# Generalized-text (Layout)}；Image 一并纳入以兼容其它切分。
VISUAL_SOURCES = {"Chart", "Table", "Figure", "Image"}


# --------------------------------------------------------------------------- #
# 纯门控逻辑加载（按文件路径直载，绕开 app 包 __init__，无需 DB/config）
# --------------------------------------------------------------------------- #
def load_gate():
    spec = importlib.util.spec_from_file_location("image_gate_pure", GATE_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclass 装饰器需模块已登记
    spec.loader.exec_module(mod)  # image_gate.py 只依赖 pymupdf + stdlib
    return mod


_THRESH_ATTRS = ("DECOR_AREA_RATIO", "SOLID_STD_MAX", "SOLID_DOMINANT_MIN", "TEXT_OVERLAP_MIN")


def _set_thresholds(gate, values) -> None:
    for attr, val in zip(_THRESH_ATTRS, values, strict=True):
        setattr(gate, attr, val)


def rule_of(feat: dict, gate) -> str:
    """从特征反推触发了哪条跳过规则（用于诊断，与 classify 判定顺序一致）。"""
    if feat["area_ratio"] < gate.DECOR_AREA_RATIO:
        return "area"
    if feat["std_norm"] <= gate.SOLID_STD_MAX or feat["dominant_ratio"] >= gate.SOLID_DOMINANT_MIN:
        return "solid"
    if feat["text_overlap"] > gate.TEXT_OVERLAP_MIN:
        return "text"
    return "none"


# --------------------------------------------------------------------------- #
# 数据加载
# --------------------------------------------------------------------------- #
def read_parquet_rows(path: str) -> list[dict]:
    try:
        import pyarrow.parquet as pq
    except ModuleNotFoundError:
        sys.exit(
            "需要 pyarrow 读 parquet："
            "uv run --with pyarrow python scripts/eval_image_gate.py ..."
        )
    return pq.read_table(path).to_pylist()


def _as_list(v) -> list:
    """规整 evidence_pages / evidence_sources：可能是真列表、numpy 数组，
    也可能是 parquet 里的**字符串化列表**（如 ``'[5]'`` / ``"['Chart']"``）。"""
    if v is None:
        return []
    if isinstance(v, str):
        s = v.strip()
        if s.startswith("[") and s.endswith("]"):
            try:
                parsed = ast.literal_eval(s)
                return list(parsed) if isinstance(parsed, (list, tuple)) else [parsed]
            except (ValueError, SyntaxError):
                return []
        return [v]
    if isinstance(v, (list, tuple)):
        return list(v)
    try:  # numpy array from parquet
        return list(v)
    except TypeError:
        return [v]


def load_mmlb(snapshot_dir: Path) -> tuple[list[dict], Path]:
    """加载 MMLongBench-Doc QA 表 + 定位 documents/ 目录。"""
    data_files = sorted((snapshot_dir / "data").glob("*.parquet"))
    if not data_files:
        sys.exit(f"未找到 QA parquet：{snapshot_dir/'data'}")
    rows: list[dict] = []
    for f in data_files:
        rows.extend(read_parquet_rows(str(f)))
    docs_dir = snapshot_dir / "documents"
    if not docs_dir.is_dir():
        sys.exit(f"未找到 PDF 目录：{docs_dir}")
    return rows, docs_dir


def resolve_snapshot(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    from huggingface_hub import snapshot_download

    return Path(
        snapshot_download(
            "yubo2333/MMLongBench-Doc",
            repo_type="dataset",
            allow_patterns=["documents/*.pdf", "data/*"],
        )
    )


# --------------------------------------------------------------------------- #
# L2：页级模态标签
# --------------------------------------------------------------------------- #
@dataclass
class PageLabels:
    # doc_id -> page_no(1-based, pymupdf 口径) -> "visual" | "text_only"
    labels: dict[str, dict[int, str]]
    offset: int  # evidence_pages -> page_no 的加数（0-based 源→+1，1-based 源→0）
    n_visual_pages: int
    n_text_pages: int
    oob: int  # 越界证据页数（诊断）


def build_page_labels(rows: list[dict], page_counts: dict[str, int]) -> PageLabels:
    """从 QA 证据推导每页模态弱标签，并自动判定 evidence_pages 的 0/1 基。

    - 含视觉证据来源的题 → 其证据页标 visual（该页有需看图的元素）。
    - 仅被纯文本题引用、从未被视觉题引用的页 → text_only（弱负样本）。
    visual 优先级高于 text_only（同页被两类题引用时判 visual）。
    """
    # 判定 evidence_pages 基准（0/1-based）：按「落在各 doc 有效页范围内的比例」择优。
    # 不能只看 min==0——少数错误的 0 号页会误判 0-based；实测本集为 1-based（28 个 doc
    # 的 max_ep 超出 0-based 上界），故用拟合度而非单点判定。
    def _int_eps(r) -> list[int]:
        out = []
        for ep in _as_list(r.get("evidence_pages")):
            if isinstance(ep, bool):
                continue
            if isinstance(ep, (int, float)) and float(ep).is_integer():
                out.append(int(ep))
        return out

    def _in_range(offset: int) -> int:
        hits = 0
        for r in rows:
            doc = r.get("doc_id")
            if doc not in page_counts:
                continue
            for ep in _int_eps(r):
                if 1 <= ep + offset <= page_counts[doc]:
                    hits += 1
        return hits

    offset = 0 if _in_range(0) >= _in_range(1) else 1  # 1-based(0) vs 0-based(+1)

    visual: dict[str, set[int]] = defaultdict(set)
    textual: dict[str, set[int]] = defaultdict(set)
    oob = 0
    for r in rows:
        doc = r.get("doc_id")
        if doc not in page_counts:
            continue
        srcs = set(_as_list(r.get("evidence_sources")))
        is_visual = bool(srcs & VISUAL_SOURCES)
        for ep in _as_list(r.get("evidence_pages")):
            if isinstance(ep, bool) or not (
                isinstance(ep, (int, float)) and float(ep).is_integer()
            ):
                continue
            page_no = int(ep) + offset
            if not (1 <= page_no <= page_counts[doc]):
                oob += 1
                continue
            (visual if is_visual else textual)[doc].add(page_no)

    labels: dict[str, dict[int, str]] = defaultdict(dict)
    n_v = n_t = 0
    for doc in set(visual) | set(textual):
        for p in visual.get(doc, set()):
            labels[doc][p] = "visual"
            n_v += 1
        for p in textual.get(doc, set()):
            if p not in labels[doc]:  # 未被视觉题占用
                labels[doc][p] = "text_only"
                n_t += 1
    return PageLabels(dict(labels), offset, n_v, n_t, oob)


def extract_features(
    docs_dir: Path, page_labels: PageLabels, gate, cache_path: Path, limit: int | None
) -> list[dict]:
    """逐 PDF 逐图跑门控，落每图记录到 JSONL 缓存并返回。"""
    import pymupdf

    pdfs = sorted(docs_dir.glob("*.pdf"))
    if limit:
        pdfs = pdfs[:limit]
    records: list[dict] = []
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with cache_path.open("w", encoding="utf-8") as fh:
        for i, pdf_path in enumerate(pdfs, 1):
            doc = pdf_path.name
            doc_labels = page_labels.labels.get(doc, {})
            try:
                pdf = pymupdf.open(pdf_path)
            except Exception as e:  # noqa: BLE001
                print(f"  [skip] 打不开 {doc}: {e}", file=sys.stderr)
                continue
            with pdf:
                # 先数每页图片数（供页级召回判定「≥1 图」）
                page_imgs: dict[int, list[dict]] = defaultdict(list)
                for idx, page in enumerate(pdf):
                    page_no = idx + 1
                    for item in gate.iter_page_images(pdf, page, page_no):
                        rec = {
                            "doc_id": doc,
                            "page_no": page_no,
                            "img_index": item.index,
                            "page_label": doc_labels.get(page_no, "none"),
                            "category": item.category,
                            "vlm_status": item.vlm_status,
                            **item.features.as_dict(),
                        }
                        page_imgs[page_no].append(rec)
                for recs in page_imgs.values():
                    for rec in recs:
                        rec["n_page_images"] = len(recs)
                        records.append(rec)
                        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if i % 20 == 0:
                print(f"  ...{i}/{len(pdfs)} PDFs, {len(records)} imgs", file=sys.stderr)
    return records


def page_counts_of(docs_dir: Path, limit: int | None) -> dict[str, int]:
    import pymupdf

    pdfs = sorted(docs_dir.glob("*.pdf"))
    if limit:
        pdfs = pdfs[:limit]
    counts: dict[str, int] = {}
    for p in pdfs:
        try:
            with pymupdf.open(p) as d:
                counts[p.name] = d.page_count
        except Exception:  # noqa: BLE001
            continue
    return counts


# --------------------------------------------------------------------------- #
# 指标
# --------------------------------------------------------------------------- #
def _reclassify(rec: dict, gate) -> tuple[str, str]:
    """用**当前**门控常量从缓存特征复算 (category, vlm_status)。

    特征（area/text_overlap/std/dominant）与阈值无关、可安全缓存；决策
    （category/vlm_status）依赖阈值。复用缓存跑评测时必须据当前常量复算决策，
    否则改了 image_gate.py 阈值再跑（未 --refresh），headline 指标会沿用旧决策、
    与 threshold_sweep（本就复算）口径打架。
    """
    feat = gate.ImageFeatures(
        area_ratio=rec["area_ratio"],
        text_overlap=rec["text_overlap"],
        std_norm=rec["std_norm"],
        dominant_ratio=rec["dominant_ratio"],
        page_no=rec["page_no"],
    )
    return gate.classify(feat)  # (category, vlm_status)


def _classify_status(rec: dict, gate) -> str:
    return _reclassify(rec, gate)[1]  # skipped | pending


def compute_metrics(records: list[dict], gate) -> dict:
    total = len(records)
    skipped = sum(1 for r in records if r["vlm_status"] == "skipped")

    # 按页聚合（保留逐图记录，用于误跳分层）
    pages: dict[tuple, dict] = {}
    for r in records:
        key = (r["doc_id"], r["page_no"])
        p = pages.setdefault(key, {"label": r["page_label"], "imgs": []})
        p["imgs"].append(r)

    def kept_any(p) -> bool:
        return any(r["vlm_status"] == "pending" for r in p["imgs"])

    def has_substantive_skip(p) -> bool:
        """页内有被『非面积规则』跳掉的非小图（area≥门槛）——真正可疑的误跳。

        小图（area<门槛）被跳属正常（多为 logo/角标）；这类页往往图表是矢量/原生
        渲染、只有装饰性栅格图，判为『良性/存疑』而非硬误跳，避免高估误跳率。
        """
        return any(
            r["vlm_status"] == "skipped" and r["area_ratio"] >= gate.DECOR_AREA_RATIO
            for r in p["imgs"]
        )

    vis_pages = list(filter(lambda p: p["label"] == "visual", pages.values()))
    txt_pages = list(filter(lambda p: p["label"] == "text_only", pages.values()))

    # 页级门控召回（悲观下界）：视觉证据页中至少保留 1 张 pending 的比例。
    # 混入了『图表为矢量、页上仅装饰栅格图』的页 → 这些被计为误跳，故为下界。
    kept = sum(1 for p in vis_pages if kept_any(p))
    page_recall = kept / len(vis_pages) if vis_pages else float("nan")
    missed = [p for p in vis_pages if not kept_any(p)]
    hard_miss = [p for p in missed if has_substantive_skip(p)]  # 跳掉了实心非小图 → 真可疑
    benign_miss = len(missed) - len(hard_miss)  # 只跳了小图 → 图表多为矢量，存疑非硬伤

    def skip_rate(recs):
        return (
            sum(1 for r in recs if r["vlm_status"] == "skipped") / len(recs)
            if recs
            else float("nan")
        )

    def keep_page_rate(ps):
        return sum(1 for p in ps if kept_any(p)) / len(ps) if ps else float("nan")

    vis_imgs = [r for r in records if r["page_label"] == "visual"]
    img_recall = (
        sum(1 for r in vis_imgs if r["vlm_status"] == "pending") / len(vis_imgs)
        if vis_imgs
        else float("nan")
    )

    reasons = defaultdict(int)
    for r in records:
        if r["vlm_status"] == "skipped":
            reasons[rule_of(r, gate)] += 1

    n_hard = len(hard_miss)
    return {
        "n_images": total,
        "n_skipped": skipped,
        "overall_skip_rate": skipped / total if total else float("nan"),
        "page_recall_visual": page_recall,
        "page_miss_rate_visual": 1 - page_recall if page_recall == page_recall else float("nan"),
        "n_visual_pages_with_img": len(vis_pages),
        "n_visual_pages_missed": len(missed),
        "n_hard_miss": n_hard,
        "n_benign_miss": benign_miss,
        # 硬误跳率：只算『跳掉了实心非小图』的视觉页，剔除矢量图表页噪声（更贴近真实误跳）
        "hard_miss_rate_visual": n_hard / len(vis_pages) if vis_pages else float("nan"),
        "img_recall_visual": img_recall,
        # 判别力：视觉页保留率应显著高于文本页（页级口径，非逐图）
        "keep_rate_visual_pages": keep_page_rate(vis_pages),
        "keep_rate_text_pages": keep_page_rate(txt_pages),
        "skip_rate_visual_pages": skip_rate(vis_imgs),
        "skip_rate_text_pages": skip_rate(
            [r for r in records if r["page_label"] == "text_only"]
        ),
        "skip_rate_unlabeled_pages": skip_rate(
            [r for r in records if r["page_label"] == "none"]
        ),
        "skip_reason_dist": dict(reasons),
    }


def threshold_sweep(records: list[dict], gate) -> dict:
    """扫单参数，重算（页级召回, 总跳过率）→ 召回-节省权衡曲线。

    monkeypatch 门控模块常量后复用 classify，保证与线上同一判定逻辑。
    """
    base = tuple(getattr(gate, a) for a in _THRESH_ATTRS)
    grids = {
        "DECOR_AREA_RATIO": [0.0, 0.01, 0.02, 0.03, 0.05, 0.08, 0.12],
        "SOLID_STD_MAX": [0.02, 0.04, 0.06, 0.08, 0.10, 0.14],
        "SOLID_DOMINANT_MIN": [0.85, 0.90, 0.92, 0.95, 0.98, 1.01],
        "TEXT_OVERLAP_MIN": [0.5, 0.6, 0.7, 0.8, 0.9, 1.01],
    }

    def eval_current() -> tuple[float, float, float]:
        # 每个视觉页记录：是否保留任一 pending、是否跳掉了非小图
        pages: dict[tuple, list] = defaultdict(lambda: [False, False])
        skipped = 0
        for r in records:
            st = _classify_status(r, gate)
            if st == "skipped":
                skipped += 1
            if r["page_label"] == "visual":
                slot = pages[(r["doc_id"], r["page_no"])]
                if st == "pending":
                    slot[0] = True
                elif r["area_ratio"] >= gate.DECOR_AREA_RATIO:
                    slot[1] = True  # 跳掉了实心非小图
        n = len(pages)
        recall = sum(1 for kept, _ in pages.values() if kept) / n if n else float("nan")
        hard = (
            sum(1 for kept, sub in pages.values() if not kept and sub) / n
            if n
            else float("nan")
        )
        savings = skipped / len(records) if records else float("nan")
        return recall, hard, savings

    out: dict[str, list] = {}
    for name, values in grids.items():
        rows = []
        for v in values:
            _set_thresholds(gate, base)  # 每次只动一个参数，其余复位到基线
            setattr(gate, name, v)
            recall, hard, savings = eval_current()
            rows.append(
                {"value": v, "page_recall": recall, "hard_miss": hard, "skip_rate": savings}
            )
        out[name] = rows
    _set_thresholds(gate, base)  # 还原
    return out


# --------------------------------------------------------------------------- #
# 报告
# --------------------------------------------------------------------------- #
def _fmt(x) -> str:
    return "n/a" if x != x else (f"{x:.3f}" if isinstance(x, float) else str(x))


def render_report(meta: dict, metrics: dict, sweep: dict) -> str:
    L = []
    L.append("# 图片门控 L2 评测报告（MMLongBench-Doc 证据模态弱标签）\n")
    L.append(
        "> 自动生成，勿手改。复现："
        "`uv run --with pyarrow python scripts/eval_image_gate.py l2`。\n"
    )
    L.append("## 数据与口径\n")
    for k, v in meta.items():
        L.append(f"- {k}：{v}")
    L.append("")
    L.append("## 核心指标\n")
    L.append("| 指标 | 值 | 含义 |")
    L.append("|---|---|---|")
    rows = [
        ("硬误跳率（visual 页）", metrics["hard_miss_rate_visual"],
         "**首要指标**：跳掉了实心非小图的视觉页占比（剔除矢量图表页噪声，越低越好）"),
        ("页级门控召回（悲观下界）", metrics["page_recall_visual"],
         "视觉证据页至少保留 1 张 pending 的比例（含矢量图表页，为下界）"),
        ("页级误跳率（悲观上界）", metrics["page_miss_rate_visual"],
         "= 1 − 召回；含『图表为矢量、只有装饰栅格图』的页，故高估"),
        ("总跳过率 / 成本节省", metrics["overall_skip_rate"],
         "跳过图数 / 总图数（相对全量 VLM 省下的即时调用）"),
        ("visual 页保留率", metrics["keep_rate_visual_pages"], "页级；应显著高于文本页"),
        ("text_only 页保留率", metrics["keep_rate_text_pages"], "弱负样本，应偏低（判别力）"),
        ("图级召回（visual 页，宽松上界）", metrics["img_recall_visual"],
         "含该页 logo/装饰噪声，仅参考"),
    ]
    for name, val, desc in rows:
        L.append(f"| {name} | {_fmt(val)} | {desc} |")
    L.append("")
    L.append(
        f"视觉证据页（≥1 内嵌图）：{metrics['n_visual_pages_with_img']}；"
        f"整页跳空 {metrics['n_visual_pages_missed']}（其中硬误跳 "
        f"{metrics['n_hard_miss']}、仅跳小图/存疑 {metrics['n_benign_miss']}）；"
        f"总图数 {metrics['n_images']}，跳过 {metrics['n_skipped']}。\n"
    )
    reason_str = ", ".join(f"{k}={v}" for k, v in metrics["skip_reason_dist"].items())
    L.append(f"跳过原因分布：{reason_str}（area=小面积、solid=近纯色、text=文字层覆盖）\n")

    L.append("## 阈值扫描（召回 vs 节省）\n")
    for name, grid in sweep.items():
        L.append(f"### {name}\n")
        L.append("| 值 | 页级召回(下界) | 硬误跳率 | 总跳过率 |")
        L.append("|---|---|---|---|")
        for row in grid:
            L.append(
                f"| {row['value']} | {_fmt(row['page_recall'])} | "
                f"{_fmt(row['hard_miss'])} | {_fmt(row['skip_rate'])} |"
            )
        L.append("")
    return "\n".join(L)


# --------------------------------------------------------------------------- #
# 子命令
# --------------------------------------------------------------------------- #
def cmd_l2(args) -> None:
    gate = load_gate()
    cache = Path(args.cache)
    if cache.exists() and not args.refresh:
        print(f"复用缓存 {cache}", file=sys.stderr)
        records = [json.loads(line) for line in cache.read_text(encoding="utf-8").splitlines()]
        meta = {"来源": "缓存", "缓存": str(cache), "图记录数": len(records)}
    else:
        snap = resolve_snapshot(args.snapshot)
        rows, docs_dir = load_mmlb(snap)
        pcounts = page_counts_of(docs_dir, args.limit)
        pl = build_page_labels(rows, pcounts)
        print(
            f"QA 行={len(rows)}  PDF={len(pcounts)}  "
            f"evidence 基={'0-based' if pl.offset else '1-based'}  "
            f"visual 页={pl.n_visual_pages}  text 页={pl.n_text_pages}  越界={pl.oob}",
            file=sys.stderr,
        )
        records = extract_features(docs_dir, pl, gate, cache, args.limit)
        meta = {
            "快照": str(snap),
            "QA 行数": len(rows),
            "PDF 数": len(pcounts),
            "evidence 基准": "0-based(+1)" if pl.offset else "1-based",
            "visual/text 页数": f"{pl.n_visual_pages}/{pl.n_text_pages}",
            "越界证据页": pl.oob,
            "图记录数": len(records),
        }
    for r in records:  # 按当前门控常量复算决策，保证 headline 与 sweep 同口径（尤其复用旧缓存时）
        r["category"], r["vlm_status"] = _reclassify(r, gate)
    metrics = compute_metrics(records, gate)
    sweep = threshold_sweep(records, gate)
    report = render_report(meta, metrics, sweep)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(report, encoding="utf-8")
        print(f"报告 → {args.report}", file=sys.stderr)
    if args.json:
        payload = {"meta": meta, "metrics": metrics, "sweep": sweep}
        Path(args.json).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"JSON → {args.json}", file=sys.stderr)
    print(report)


# --------------------------------------------------------------------------- #
# L1：DocLayNet 逐区域类别 → 门控分类 P/R/F1
# --------------------------------------------------------------------------- #
# 说明：原计划的 SlideVQA 经核验只有整页幻灯图 + QA + evidence_pages，**无元素类别标注**，
# 且幻灯是整页栅格图、不匹配「PDF 内嵌图」门控。改用 DocLayNet（真实 PDF 页 + 逐区域类别框）。
DLN_VISUAL = {"Picture", "Table"}  # needs_vlm 金标
DLN_TEXT = {
    "Text", "Title", "Section-header", "List-item",
    "Caption", "Page-header", "Page-footer", "Footnote",
}  # text_only 金标
DLN_EXCLUDE = {"Formula"}  # 歧义类，排除（视觉/文本皆可）


def resolve_doclaynet(zip_path: str | None) -> Path:
    if zip_path:
        return Path(zip_path).expanduser()
    from huggingface_hub import hf_hub_download

    return Path(
        hf_hub_download(
            "pierreguillou/DocLayNet-small", "data/dataset_small.zip", repo_type="dataset"
        )
    )


def _l1_page_records(gate, pdf_bytes: bytes, ann: dict) -> list[dict]:
    """逐区域算门控特征（复用真 PDF 文字层 + pymupdf 渲染像素）→ classify。"""
    md = ann["metadata"]
    cw, ch = md["coco_width"], md["coco_height"]
    page_area = cw * ch
    recs: list[dict] = []
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
        page = pdf[0]
        pr = page.rect
        sx, sy = cw / max(pr.width, 1e-6), ch / max(pr.height, 1e-6)
        # 真实 PDF 文字层 → 缩放到 coco 坐标，作 text_overlap 的「文字层」
        words = [
            (w[0] * sx, w[1] * sy, w[2] * sx, w[3] * sy) for w in page.get_text("words")
        ]
        seen: set = set()  # form 每条是一「行」、共享其所属 block 的 box，按 id_box 去重到块级
        for b in ann["form"]:
            cat = b["category"]
            if cat in DLN_EXCLUDE or cat not in (DLN_VISUAL | DLN_TEXT):
                continue
            bid = b.get("id_box")
            if bid in seen:
                continue
            seen.add(bid)
            x, y, w, h = b["box"]  # coco 坐标 [x,y,宽,高]
            rect = pymupdf.Rect(x, y, x + w, y + h)
            area_ratio = (w * h) / max(page_area, 1e-6)
            text_overlap = gate._text_overlap(words, rect)
            rect_pdf = pymupdf.Rect(x / sx, y / sy, (x + w) / sx, (y + h) / sy)
            try:
                pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=rect_pdf)
                std, dom = (
                    gate._visual_complexity(pix) if pix.width and pix.height else (1.0, 0.0)
                )
            except Exception:  # noqa: BLE001
                std, dom = 1.0, 0.0
            feats = gate.ImageFeatures(area_ratio, text_overlap, std, dom, md.get("page_no", 1))
            _, vlm_status = gate.classify(feats)
            recs.append(
                {
                    "category": cat,
                    "gold": "needs_vlm" if cat in DLN_VISUAL else "text_only",
                    "pred": "needs_vlm" if vlm_status == "pending" else "skip",
                    "area_ratio": round(area_ratio, 4),
                    "text_overlap": round(text_overlap, 4),
                    "std": round(std, 4),
                    "dom": round(dom, 4),
                }
            )
    return recs


def _l1_metrics(records: list[dict]) -> dict:
    tp = sum(1 for r in records if r["gold"] == "needs_vlm" and r["pred"] == "needs_vlm")
    fn = sum(1 for r in records if r["gold"] == "needs_vlm" and r["pred"] == "skip")
    fp = sum(1 for r in records if r["gold"] == "text_only" and r["pred"] == "needs_vlm")
    tn = sum(1 for r in records if r["gold"] == "text_only" and r["pred"] == "skip")

    def _r(n, d):
        return n / d if d else float("nan")

    prec, rec = _r(tp, tp + fp), _r(tp, tp + fn)
    ok = prec == prec and rec == rec and (prec + rec)  # 非 nan 且分母非 0
    f1 = _r(2 * prec * rec, prec + rec) if ok else float("nan")
    bycat: dict[str, list] = defaultdict(lambda: [0, 0])  # [总数, pending 数]
    for r in records:
        bycat[r["category"]][0] += 1
        if r["pred"] == "needs_vlm":
            bycat[r["category"]][1] += 1
    return {
        "n_regions": len(records),
        "confusion": {"tp": tp, "fn": fn, "fp": fp, "tn": tn},
        "needs_vlm_precision": prec,
        "needs_vlm_recall": rec,  # = 1 - 图/表被误跳率（首要）
        "needs_vlm_f1": f1,
        "false_skip_rate_visual": _r(fn, tp + fn),  # 图/表被门控跳掉的比例
        "picture_recall": _r(
            sum(1 for r in records if r["category"] == "Picture" and r["pred"] == "needs_vlm"),
            sum(1 for r in records if r["category"] == "Picture"),
        ),
        "table_recall": _r(
            sum(1 for r in records if r["category"] == "Table" and r["pred"] == "needs_vlm"),
            sum(1 for r in records if r["category"] == "Table"),
        ),
        # 只算「大区域」（area≥0.05），滤掉多为装饰的小图标/logo，更贴近真图/表
        "needs_vlm_recall_large": _r(
            sum(
                1 for r in records
                if r["gold"] == "needs_vlm" and r["area_ratio"] >= 0.05 and r["pred"] == "needs_vlm"
            ),
            sum(1 for r in records if r["gold"] == "needs_vlm" and r["area_ratio"] >= 0.05),
        ),
        "pending_rate_by_category": {k: _r(v[1], v[0]) for k, v in sorted(bycat.items())},
    }


def render_l1_report(
    meta: dict, m: dict, *, title: str | None = None, note: str | None = None
) -> str:
    c = m["confusion"]
    title = title or "图片门控 L1 评测报告（DocLayNet 逐区域类别 → 门控分类）"
    note = note or (
        "自动生成。DocLayNet 真实 PDF 页的逐区域类别框做金标：Picture/Table=needs_vlm、"
        "文本类=text_only（Formula 歧义排除）。对每区域用**真 PDF 文字层**算 text_overlap、"
        "pymupdf 渲染算像素复杂度，喂线上 classify，产出分类混淆矩阵。"
    )
    L = [f"# {title}\n"]
    L.append(f"> {note}\n")
    L.append("## 数据\n")
    for k, v in meta.items():
        L.append(f"- {k}：{v}")
    L.append("")
    L.append("## needs_vlm（Picture/Table）分类指标\n")
    L.append("| 指标 | 值 | 含义 |")
    L.append("|---|---|---|")
    L.append(f"| 召回 recall | {_fmt(m['needs_vlm_recall'])} | 图/表正确送 pending 占比（首要） |")
    L.append(f"| 图/表误跳率 | {_fmt(m['false_skip_rate_visual'])} | =1−召回；被错跳占比 |")
    L.append(f"| 精确 precision | {_fmt(m['needs_vlm_precision'])} | pending 里真为图/表占比 |")
    L.append(f"| F1 | {_fmt(m['needs_vlm_f1'])} | |")
    L.append(f"| Picture 召回 | {_fmt(m['picture_recall'])} | 纯图（含小图标，偏低） |")
    L.append(f"| Table 召回 | {_fmt(m['table_recall'])} | 表（多文字密集，见下） |")
    L.append(f"| 大区域召回(≥5%页) | {_fmt(m['needs_vlm_recall_large'])} | 滤小装饰图，较公允 |")
    L.append("")
    L.append(
        f"混淆：TP={c['tp']} FN={c['fn']}（误跳）FP={c['fp']} TN={c['tn']}；"
        f"区域总数 {m['n_regions']}。\n"
    )
    L.append("## 各类别 pending 率（越高越倾向送 VLM）\n")
    L.append("| 类别 | pending 率 |")
    L.append("|---|---|")
    for k, v in m["pending_rate_by_category"].items():
        L.append(f"| {k} | {_fmt(v)} |")
    L.append("")
    return "\n".join(L)


def cmd_l1(args) -> None:
    """DocLayNet 逐区域类别 → 门控分类 P/R/F1（原 SlideVQA 无类别标注，见文档）。"""
    import zipfile

    gate = load_gate()
    zp = resolve_doclaynet(args.zip)
    z = zipfile.ZipFile(zp)
    anns = sorted(
        n for n in z.namelist()
        if n.endswith(".json") and f"/{args.split}/annotations/" in n
    )
    if not anns:
        sys.exit(f"zip 内未找到 {args.split}/annotations/*.json：{zp}")
    if args.limit:
        anns = anns[: args.limit]
    records: list[dict] = []
    for i, an in enumerate(anns, 1):
        ann = json.loads(z.read(an))
        pdfn = an.replace("/annotations/", "/pdfs/").replace(".json", ".pdf")
        try:
            pdf_bytes = z.read(pdfn)
        except KeyError:
            continue
        try:
            records += _l1_page_records(gate, pdf_bytes, ann)
        except Exception as e:  # noqa: BLE001
            print(f"  [skip] {an.split('/')[-1]}: {e}", file=sys.stderr)
        if i % 50 == 0:
            print(f"  ...{i}/{len(anns)} 页, {len(records)} 区域", file=sys.stderr)
    meta = {
        "数据集": "pierreguillou/DocLayNet-small",
        "split": args.split,
        "页数": len(anns),
        "区域数": len(records),
        "映射": "Picture/Table=needs_vlm；文本类=text_only；Formula 排除",
    }
    metrics = _l1_metrics(records)
    report = render_l1_report(meta, metrics)
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text(report, encoding="utf-8")
    Path(args.json).write_text(
        json.dumps({"meta": meta, "metrics": metrics}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"L1 报告 → {args.report}", file=sys.stderr)
    print(report)


# --------------------------------------------------------------------------- #
# L1b：PubLayNet 逐区域类别 → 门控分类（跨域佐证：科技论文 vs DocLayNet 商务文档）
# --------------------------------------------------------------------------- #
# PubLayNet（PubMed 科技论文版面）只有 5 类：figure/table/text/title/list，无 Formula。
# 与 DocLayNet L1 同法：figure/table=needs_vlm、text/title/list=text_only。
# 差异：PubLayNet 只发整页 JPEG（无 PDF 文字层），故 text_overlap 用**标注文本框**作代理
# （门控 TEXT_OVERLAP 规则在 born-digital 上本就几乎不触发，代理对首要召回指标影响甚微）；
# 区域像素由 pymupdf 把 JPEG 当单页图文档 get_pixmap(clip=) 渲染，与 DocLayNet 同管线。
PLN_VISUAL = {"figure", "table"}
PLN_TEXT = {"text", "title", "list"}
# 归一到 DocLayNet 类名，直接复用 _l1_metrics（其 picture/table_recall 认 "Picture"/"Table"）
PLN_CANON = {
    "figure": "Picture", "table": "Table",
    "text": "Text", "title": "Title", "list": "List-item",
}


def _pln_gold_canon(cat: str) -> tuple[str, str] | None:
    """PubLayNet 类别 → (gold, 归一类名)；未知类返回 None（跳过）。"""
    c = cat.strip().lower()
    if c not in PLN_CANON:
        return None
    return ("needs_vlm" if c in PLN_VISUAL else "text_only", PLN_CANON[c])


def _pln_page_records(gate, img_bytes: bytes, bboxes: list, cats: list) -> list[dict]:
    """把整页 JPEG 当单页图文档，逐区域算门控特征（bbox 为图像像素 xyxy）→ classify。"""
    recs: list[dict] = []
    with pymupdf.open(stream=img_bytes, filetype="jpeg") as doc:
        page = doc[0]
        pr = page.rect
        page_area = max(pr.width * pr.height, 1e-6)
        # 文本类区域框作 text_overlap 代理「文字层」
        text_words = [
            tuple(bb) for bb, c in zip(bboxes, cats, strict=False)
            if str(c).strip().lower() in PLN_TEXT and len(bb) == 4
        ]
        for bb, c in zip(bboxes, cats, strict=False):
            gc = _pln_gold_canon(str(c))
            if gc is None or len(bb) != 4:
                continue
            gold, canon = gc
            x0, y0, x1, y1 = (float(v) for v in bb)
            rect = pymupdf.Rect(x0, y0, x1, y1) & pr  # 钳到页内
            if rect.is_empty or rect.width <= 0 or rect.height <= 0:
                continue
            area_ratio = gate._area(rect) / page_area
            text_overlap = gate._text_overlap(text_words, rect)
            try:
                pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=rect)
                std, dom = (
                    gate._visual_complexity(pix) if pix.width and pix.height else (1.0, 0.0)
                )
            except Exception:  # noqa: BLE001
                std, dom = 1.0, 0.0
            feats = gate.ImageFeatures(area_ratio, text_overlap, std, dom, 1)
            _, vlm_status = gate.classify(feats)
            recs.append(
                {
                    "category": canon,
                    "gold": gold,
                    "pred": "needs_vlm" if vlm_status == "pending" else "skip",
                    "area_ratio": round(area_ratio, 4),
                    "text_overlap": round(text_overlap, 4),
                    "std": round(std, 4),
                    "dom": round(dom, 4),
                }
            )
    return recs


def _pln_image_bytes(img) -> bytes | None:
    """parquet 里 HF Image 列是 struct<bytes,path>；容错直接给 bytes 的情形。"""
    if isinstance(img, dict):
        return img.get("bytes")
    if isinstance(img, (bytes, bytearray)):
        return bytes(img)
    return None


def cmd_l1_pln(args) -> None:
    """PubLayNet 逐区域类别 → 门控分类（跨域佐证 DocLayNet L1）。

    走 hf_hub_download 取单个 parquet 分片（可断点续传，比流式抗抖动）→ pyarrow 逐批本地读。
    """
    import pyarrow.parquet as pq
    from huggingface_hub import hf_hub_download

    gate = load_gate()
    path = args.local or hf_hub_download(args.repo, args.shard, repo_type="dataset")
    split_label = "train" if "train" in Path(args.shard).name else "test"
    pf = pq.ParquetFile(path)
    cols = [c for c in ("image", "bbox", "categories", "file_id") if c in pf.schema_arrow.names]
    records: list[dict] = []
    n_pages = 0
    done = False
    for batch in pf.iter_batches(batch_size=32, columns=cols):
        if done:
            break
        for row in batch.to_pylist():
            if args.limit and n_pages >= args.limit:
                done = True
                break
            img_bytes = _pln_image_bytes(row.get("image"))
            bboxes, cats = row.get("bbox") or [], row.get("categories") or []
            if not img_bytes or not bboxes:
                continue
            try:
                records += _pln_page_records(gate, img_bytes, bboxes, cats)
            except Exception as e:  # noqa: BLE001
                print(f"  [skip] {row.get('file_id', '?')}: {e}", file=sys.stderr)
            n_pages += 1
            if n_pages % 100 == 0:
                print(f"  ...{n_pages} 页, {len(records)} 区域", file=sys.stderr)
    meta = {
        "数据集": f"{args.repo}（PubLayNet / PubMed 科技论文版面）",
        "split": split_label,
        "分片": args.shard,
        "页数": n_pages,
        "区域数": len(records),
        "映射": "figure/table=needs_vlm；text/title/list=text_only（无 Formula 类）",
        "text_overlap": "代理（标注文本框），PubLayNet 无 PDF 文字层",
    }
    metrics = _l1_metrics(records)
    report = render_l1_report(
        meta, metrics,
        title="图片门控 L1b 评测报告（PubLayNet 逐区域类别 → 门控分类）",
        note=(
            "自动生成。PubLayNet 科技论文整页 JPEG + 逐区域类别框做金标（figure/table=needs_vlm、"
            "text/title/list=text_only）。text_overlap 用标注文本框作代理（无 PDF 文字层），"
            "区域像素由 pymupdf 渲染。**跨域佐证** DocLayNet L1：验证「近纯色/小面积规则"
            "是误跳主因」在科技论文域是否复现。"
        ),
    )
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text(report, encoding="utf-8")
    Path(args.json).write_text(
        json.dumps({"meta": meta, "metrics": metrics}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"L1b 报告 → {args.report}", file=sys.stderr)
    print(report)


# --------------------------------------------------------------------------- #
# L3：反事实图消融（VLM 金标）
# --------------------------------------------------------------------------- #
@dataclass
class VlmCfg:
    base_url: str
    api_key: str
    model: str


def vlm_cfg_from_env() -> VlmCfg:
    key = os.environ.get("MINIMAX_API_KEY", "")
    if not key:
        sys.exit(
            "L3 需要 VLM 凭据（勿入库）：设 MINIMAX_API_KEY（取自服务器 ~/.hermes/.env 的"
            " MINIMAX_CN_API_KEY，见 server-access.local.md）。可选 MINIMAX_BASE_URL"
            "（默认 https://api.minimaxi.com/v1）、MINIMAX_MODEL（默认 MiniMax-M3）。"
        )
    return VlmCfg(
        base_url=os.environ.get("MINIMAX_BASE_URL", "https://api.minimaxi.com/v1"),
        api_key=key,
        model=os.environ.get("MINIMAX_MODEL", "MiniMax-M3"),
    )


def _vlm_chat(cfg: VlmCfg, content, max_tokens: int, temperature: float) -> str | None:
    """OpenAI 兼容 chat/completions；MiniMax-M3 是 reasoning 模型，剥 <think> 段。

    硬失败（限流/网络耗尽重试）返回 None，供上层**丢弃**该样本而非计为答错——
    避免 429 噪声污染金标；合法空答返回 ""。
    """
    body = {
        "model": cfg.model,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "messages": [{"role": "user", "content": content}],
    }
    data = json.dumps(body).encode()
    headers = {"Authorization": f"Bearer {cfg.api_key}", "content-type": "application/json"}
    url = f"{cfg.base_url}/chat/completions"
    last = ""
    for attempt in range(7):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=180) as r:
                d = json.load(r)
            msg = d["choices"][0]["message"]["content"] or ""
            return re.sub(r"<think>.*?</think>", "", msg, flags=re.S).strip()
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code not in (429, 500, 502, 503, 529):
                return None
        except Exception as e:  # noqa: BLE001
            last = str(e)[:80]
        time.sleep(min(2 ** attempt, 30) + random.uniform(0, 1.5))  # 指数退避 + 抖动
    print(f"  [vlm] 放弃：{last}", file=sys.stderr)
    return None


def _answer(cfg: VlmCfg, question: str, b64: str, temperature: float) -> str | None:
    prompt = (
        "Answer the question using only the provided page image. "
        "Be concise; give just the final answer.\n"
        f"Question: {question}\nFinal answer:"
    )
    content = [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}},
    ]
    return _vlm_chat(cfg, content, max_tokens=512, temperature=temperature)


def _judge(cfg: VlmCfg, question: str, gold, pred: str | None) -> bool | None:
    """文本裁判：预测是否与金标一致（MMLongBench 式 LLM-as-judge）。

    pred is None（API 失败）→ None（无效，丢弃）；pred=="" → 判错。
    """
    if pred is None:
        return None
    if not pred:
        return False
    prompt = (
        "You grade an answer against the ground truth. Reply with exactly 'yes' or 'no'.\n"
        f"Question: {question}\nGround truth: {gold}\nPredicted answer: {pred}\n"
        "Is the predicted answer consistent with the ground truth? (yes/no)"
    )
    out = _vlm_chat(cfg, [{"type": "text", "text": prompt}], max_tokens=200, temperature=0.0)
    if out is None:
        return None
    return out.strip().lower().startswith("y")


def _render_page(pdf, page, page_no: int, gate, mask: bool, zoom: float) -> str:
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    if mask:  # 白遮所有内嵌栅格图区（隔离「门控所决策的对象」，文字层保留）
        for item in gate.iter_page_images(pdf, page, page_no):
            r = item.rect
            ir = pymupdf.IRect(
                int(r.x0 * zoom), int(r.y0 * zoom), int(r.x1 * zoom), int(r.y1 * zoom)
            )
            try:
                pix.set_rect(ir, (255, 255, 255))
            except Exception:  # noqa: BLE001
                pass
    return base64.b64encode(pix.tobytes("png")).decode()


def _build_l3_candidates(rows, cache, offset):
    """单证据页 + 视觉来源 + 该页有内嵌图的 (doc,page,question,gold)，带 gate 决策。"""
    cand = []
    for r in rows:
        eps = [
            int(x) for x in _as_list(r.get("evidence_pages"))
            if isinstance(x, (int, float)) and not isinstance(x, bool)
        ]
        if len(eps) != 1:
            continue  # 单页题，反事实才干净
        if not (set(_as_list(r.get("evidence_sources"))) & VISUAL_SOURCES):
            continue
        doc, page_no = r.get("doc_id"), eps[0] + offset
        recs = cache.get((doc, page_no))
        if not recs:
            continue  # 该页无内嵌栅格图（图表多为矢量）→ 门控无对象可决策，跳过
        skipped_all = all(x["vlm_status"] == "skipped" for x in recs)
        cand.append(
            {
                "doc_id": doc, "page_no": page_no, "question": r.get("question"),
                "gold": r.get("answer"), "gate_skipped_all": skipped_all, "n_imgs": len(recs),
            }
        )
    return cand


def _eval_condition(cfg, docs_dir, gate, sample, mask: bool, votes: int, zoom: float):
    """渲染 A/B、答 votes 次、逐次裁判，返回多数是否判对；任一投票 API 失败 → None（丢弃）。"""
    pdf = pymupdf.open(docs_dir / sample["doc_id"])
    try:
        page = pdf[sample["page_no"] - 1]
        b64 = _render_page(pdf, page, sample["page_no"], gate, mask, zoom)
    finally:
        pdf.close()
    correct = 0
    for _ in range(votes):
        pred = _answer(cfg, sample["question"], b64, temperature=0.3)
        verdict = _judge(cfg, sample["question"], sample["gold"], pred)
        if verdict is None:
            return None  # API 失败，样本作废
        if verdict:
            correct += 1
    return correct >= (votes // 2 + 1)  # 多数


def cmd_l3(args) -> None:
    """反事实图消融（图遮蔽），产出图对回答的 VLM 效用金标并交叉验证门控决策。"""
    cfg = vlm_cfg_from_env()
    gate = load_gate()
    snap = resolve_snapshot(args.snapshot)
    rows, docs_dir = load_mmlb(snap)
    cache = defaultdict(list)
    cache_path = Path(args.cache)
    if not cache_path.exists():
        sys.exit(f"需先跑 l2 生成缓存 {cache_path}（提供逐页门控决策）")
    for line in cache_path.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        cache[(r["doc_id"], r["page_no"])].append(r)
    pcounts = page_counts_of(docs_dir, None)
    offset = build_page_labels(rows, pcounts).offset

    cand = _build_l3_candidates(rows, dict(cache), offset)
    missed = [x for x in cand if x["gate_skipped_all"]]
    kept = [x for x in cand if not x["gate_skipped_all"]]
    missed.sort(key=lambda x: (x["doc_id"], x["page_no"]))
    kept.sort(key=lambda x: (x["doc_id"], x["page_no"]))
    sample = missed[: args.n_miss] + kept[: args.n_kept]
    print(
        f"L3 候选：missed(gate 全跳)={len(missed)} kept={len(kept)}；"
        f"抽样 missed={min(args.n_miss, len(missed))} kept={min(args.n_kept, len(kept))}；"
        f"每样 {args.votes}×2 答 + 裁判",
        file=sys.stderr,
    )

    def work(item):
        idx, s = item
        a = _eval_condition(cfg, docs_dir, gate, s, False, args.votes, args.zoom)
        b = _eval_condition(cfg, docs_dir, gate, s, True, args.votes, args.zoom)
        invalid = a is None or b is None  # 任一条件 API 失败 → 作废
        utility = None if invalid else (a and not b)  # 遮图后答崩 → 内嵌图带答案关键信息
        print(f"  [{idx + 1}/{len(sample)}] {s['doc_id'][:24]} p{s['page_no']} "
              f"skip_all={s['gate_skipped_all']} A={a} Bmask={b} utility={utility}",
              file=sys.stderr)
        return {**s, "a_correct": a, "b_correct": b, "utility": utility, "invalid": invalid}

    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        results = list(ex.map(work, list(enumerate(sample))))

    valid = [r for r in results if not r["invalid"]]
    n_invalid = len(results) - len(valid)
    ev_missed = [r for r in valid if r["gate_skipped_all"]]
    ev_kept = [r for r in valid if not r["gate_skipped_all"]]
    false_skip = [r for r in ev_missed if r["utility"]]
    useful_keep = [r for r in ev_kept if r["utility"]]

    def rate(num, den):
        return num / den if den else float("nan")

    metrics = {
        "n_sample": len(results),
        "n_invalid_dropped": n_invalid,
        "n_missed_eval": len(ev_missed),
        "n_kept_eval": len(ev_kept),
        # 金标误跳率：门控全跳的视觉页里，遮图确实导致答崩（图有效用）的比例
        "gold_false_skip_rate": rate(len(false_skip), len(ev_missed)),
        "n_confirmed_false_skip": len(false_skip),
        "n_benign_skip": len(ev_missed) - len(false_skip),
        # 门控保留的页里，图确有效用（保留正确）的比例
        "useful_keep_rate": rate(len(useful_keep), len(ev_kept)),
        "n_wasted_keep": sum(1 for r in ev_kept if r["a_correct"] and r["b_correct"]),
        "confusion": {
            "skipped_x_utility": len(false_skip),
            "skipped_x_no_utility": len(ev_missed) - len(false_skip),
            "kept_x_utility": len(useful_keep),
            "kept_x_no_utility": len(ev_kept) - len(useful_keep),
        },
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(
        json.dumps({"metrics": metrics, "samples": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if args.report:
        Path(args.report).write_text(render_l3_report(metrics, results), encoding="utf-8")
        print(f"L3 报告 → {args.report}", file=sys.stderr)
    print(f"\nL3 结果 → {args.out}")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


def render_l3_report(metrics: dict, samples: list) -> str:
    m = metrics
    c = m["confusion"]
    fs = f"{m['n_confirmed_false_skip']}/{m['n_missed_eval']}"
    uk_n = sum(1 for s in samples if not s["gate_skipped_all"] and s["utility"])
    uk = f"{uk_n}/{m['n_kept_eval']}"
    L = ["# 图片门控 L3 评测报告（反事实图遮蔽 · VLM 金标）\n"]
    L.append(
        "> 自动生成。对视觉证据页做『整页 vs 遮内嵌图』反事实：遮图后答崩 → 该图带答案关键"
        "信息（utility）。交叉门控决策得金标。VLM=MiniMax-M3，self-consistency 投票。\n"
    )
    L.append("## 口径\n")
    L.append("- **utility**：full 页答对 且 遮内嵌图后答错 → 内嵌图有效用；")
    L.append("  矢量图表/装饰被遮不影响 → 无效用。")
    L.append("- **金标误跳**：门控整页跳空却 utility=True → 真误跳（图有用却被跳）。")
    L.append("- **有效保留**：门控保留 且 utility=True → 该保留值得。\n")
    L.append("## 结果\n")
    L.append("| 指标 | 值 | 含义 |")
    L.append("|---|---|---|")
    L.append(f"| 金标误跳率 | {_fmt(m['gold_false_skip_rate'])} | 全跳视觉页中真误跳占比（{fs}） |")
    L.append(f"| 有效保留率 | {_fmt(m['useful_keep_rate'])} | 保留页中图确有效用占比（{uk}） |")
    L.append(f"| 无效保留数 | {m['n_wasted_keep']} | 图无效用却被保留（成本浪费，非错误） |")
    n_eval = m["n_missed_eval"] + m["n_kept_eval"]
    L.append(f"| 有效样本 | {n_eval} | 丢弃(API 失败) {m['n_invalid_dropped']} |")
    L.append("")
    L.append("## 混淆（门控 × VLM 效用金标）\n")
    L.append("| | utility=有 | utility=无 |")
    L.append("|---|---|---|")
    L.append(f"| skip_all | {c['skipped_x_utility']}（**误跳**） | {c['skipped_x_no_utility']} |")
    L.append(f"| keep | {c['kept_x_utility']} | {c['kept_x_no_utility']}（多留/未测出） |")
    L.append("")
    fscases = [s for s in samples if s["gate_skipped_all"] and s["utility"]]
    if fscases:
        L.append("## 确认的误跳样本\n")
        for s in fscases:
            q = s["question"][:76]
            L.append(f"- `{s['doc_id'][:36]}` p{s['page_no']}（{s['n_imgs']} 图）：{q}")
        L.append("")
    return "\n".join(L)


# --------------------------------------------------------------------------- #
# joint：近纯色两阈值联合扫描（复用 L2 缓存，零下载/零云调用）
# --------------------------------------------------------------------------- #
def _recall_hard_savings(records: list[dict], gate) -> tuple[float, float, float]:
    """页级 (召回, 硬误跳, 节省)，与 threshold_sweep.eval_current 完全同口径。"""
    pages: dict[tuple, list] = defaultdict(lambda: [False, False])  # [kept_any, skip_substantive]
    skipped = 0
    for r in records:
        st = _classify_status(r, gate)
        if st == "skipped":
            skipped += 1
        if r["page_label"] == "visual":
            slot = pages[(r["doc_id"], r["page_no"])]
            if st == "pending":
                slot[0] = True
            elif r["area_ratio"] >= gate.DECOR_AREA_RATIO:
                slot[1] = True
    n = len(pages)
    recall = sum(1 for k, _ in pages.values() if k) / n if n else float("nan")
    hard = sum(1 for k, s in pages.values() if not k and s) / n if n else float("nan")
    savings = skipped / len(records) if records else float("nan")
    return recall, hard, savings


def joint_sweep(records: list[dict], gate) -> dict:
    """SOLID_STD_MAX × SOLID_DOMINANT_MIN 二维联合扫描 + (area,std,dom) 帕累托前沿。

    两条近纯色规则在 classify 里是 **OR**（``std≤SOLID_STD_MAX or dominant≥SOLID_DOMINANT_MIN``），
    只放松一条另一条照样跳——1-D 单参数扫描（threshold_sweep）无法反映联合效果。本函数
    同时 monkeypatch 多个常量，复用同一页级口径，找真正的召回/误跳/节省权衡面。
    """
    base = tuple(getattr(gate, a) for a in _THRESH_ATTRS)  # area, std, dom, text
    std_grid = [0.02, 0.03, 0.04, 0.06]
    dom_grid = [0.92, 0.94, 0.95, 0.96, 0.97, 0.98, 1.01]
    area_grid = [0.02, 0.03, 0.04, 0.05]

    def at(area, std, dom):
        _set_thresholds(gate, (area, std, dom, base[3]))
        recall, hard, savings = _recall_hard_savings(records, gate)
        return {"area": area, "std": std, "dom": dom,
                "recall": recall, "hard": hard, "savings": savings}

    grid = [at(base[0], std, dom) for std in std_grid for dom in dom_grid]  # area 固定=基线
    pts = [at(a, s, d) for a in area_grid for s in std_grid for d in dom_grid]

    def dominated(p, q):  # q 支配 p：hard 不更差、savings 不更差，且至少一项更好
        return (q["hard"] <= p["hard"] and q["savings"] >= p["savings"]
                and (q["hard"] < p["hard"] or q["savings"] > p["savings"]))

    pareto = sorted(
        (p for p in pts if not any(dominated(p, q) for q in pts if q is not p)),
        key=lambda p: p["hard"],
    )
    _set_thresholds(gate, base)  # 还原线上常量
    return {"std_grid": std_grid, "dom_grid": dom_grid, "grid": grid, "pareto": pareto}


def render_joint_report(baseline: dict, joint: dict) -> str:
    L = ["# 图片门控联合阈值扫描（SOLID_STD_MAX × SOLID_DOMINANT_MIN）\n"]
    L.append(
        "> 自动生成，勿手改。复现："
        "`uv run --with pyarrow python scripts/eval_image_gate.py joint`。"
        "复用 L2 逐图特征缓存，零下载零云调用。\n"
    )
    L.append(
        f"当前线上常量 baseline：area={baseline['area']} std={baseline['std']} "
        f"dom={baseline['dom']} → 召回 {baseline['recall']:.3f} / "
        f"硬误跳 {baseline['hard']:.3f} / 节省 {baseline['savings']:.3f}\n"
    )
    L.append("## 联合扫描（area 固定=基线；单元 = 硬误跳 / 节省）\n")
    L.append("| std\\dom | " + " | ".join(str(d) for d in joint["dom_grid"]) + " |")
    L.append("|---" * (len(joint["dom_grid"]) + 1) + "|")
    by = {(g["std"], g["dom"]): g for g in joint["grid"]}
    for std in joint["std_grid"]:
        cells = [
            f"{by[(std, dom)]['hard']:.3f}/{by[(std, dom)]['savings']:.3f}"
            for dom in joint["dom_grid"]
        ]
        L.append(f"| {std} | " + " | ".join(cells) + " |")
    L.append("")
    L.append("## 帕累托前沿（area,std,dom；硬误跳升序，召回/节省越高越好）\n")
    L.append("| area | std | dom | 召回 | 硬误跳 | 节省 |")
    L.append("|---|---|---|---|---|---|")
    for p in joint["pareto"]:
        L.append(
            f"| {p['area']} | {p['std']} | {p['dom']} | "
            f"{p['recall']:.3f} | {p['hard']:.3f} | {p['savings']:.3f} |"
        )
    L.append("")
    return "\n".join(L)


def cmd_joint(args) -> None:
    gate = load_gate()
    cache = Path(args.cache)
    if not cache.exists():
        sys.exit(f"缺少缓存 {cache}；先跑 `l2` 生成逐图特征缓存")
    records = [json.loads(x) for x in cache.read_text(encoding="utf-8").splitlines()]
    recall, hard, savings = _recall_hard_savings(records, gate)  # 当前常量下 baseline
    baseline = {
        "area": gate.DECOR_AREA_RATIO, "std": gate.SOLID_STD_MAX, "dom": gate.SOLID_DOMINANT_MIN,
        "recall": recall, "hard": hard, "savings": savings,
    }
    joint = joint_sweep(records, gate)
    report = render_joint_report(baseline, joint)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(report, encoding="utf-8")
        print(f"报告 → {args.report}", file=sys.stderr)
    if args.json:
        Path(args.json).write_text(
            json.dumps({"baseline": baseline, "joint": joint}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"JSON → {args.json}", file=sys.stderr)
    print(report)


def main() -> None:
    ap = argparse.ArgumentParser(description="图片门控无人工标注离线评测")
    sub = ap.add_subparsers(dest="mode", required=True)

    p2 = sub.add_parser("l2", help="MMLongBench-Doc 证据模态弱标签评测（可跑）")
    p2.add_argument("--snapshot", help="MMLongBench-Doc 快照目录（缺省自动下载/用 HF 缓存）")
    p2.add_argument("--cache", default="out/l2-cache.jsonl", help="逐图特征缓存 JSONL")
    p2.add_argument("--report", default="out/l2-report.md", help="markdown 报告输出")
    p2.add_argument("--json", default="out/l2-metrics.json", help="机读指标输出")
    p2.add_argument("--limit", type=int, help="只跑前 N 个 PDF（冒烟）")
    p2.add_argument("--refresh", action="store_true", help="忽略缓存重抽特征")
    p2.set_defaults(func=cmd_l2)

    p1 = sub.add_parser("l1", help="DocLayNet 逐区域类别 → 门控分类 P/R/F1")
    p1.add_argument("--zip", help="DocLayNet-small zip（缺省自动下载/用 HF 缓存）")
    p1.add_argument("--split", default="test", choices=["train", "val", "test"])
    p1.add_argument("--limit", type=int, help="只跑前 N 页")
    p1.add_argument("--report", default="out/l1-report.md", help="markdown 报告")
    p1.add_argument("--json", default="out/l1-metrics.json", help="机读指标")
    p1.set_defaults(func=cmd_l1)

    p1b = sub.add_parser("l1-pln", help="PubLayNet 逐区域类别 → 门控分类（跨域佐证）")
    p1b.add_argument("--repo", default="ArvinZhuang/publaynet_bbox", help="HF 数据集 repo")
    p1b.add_argument(
        "--shard", default="data/train-00000-of-00206.parquet", help="下载的 parquet 分片路径"
    )
    p1b.add_argument("--local", help="本地已下载的 parquet 路径（跳过下载）")
    p1b.add_argument("--limit", type=int, default=700, help="只跑前 N 页")
    p1b.add_argument("--report", default="out/l1-pln-report.md", help="markdown 报告")
    p1b.add_argument("--json", default="out/l1-pln-metrics.json", help="机读指标")
    p1b.set_defaults(func=cmd_l1_pln)

    p3 = sub.add_parser("l3", help="反事实图消融（图遮蔽 VLM 金标）")
    p3.add_argument("--snapshot", help="MMLongBench-Doc 快照目录")
    p3.add_argument("--cache", default="out/l2-cache.jsonl", help="L2 缓存（逐页门控决策）")
    p3.add_argument("--out", default="out/l3-result.json", help="结果 JSON")
    p3.add_argument("--report", default="out/l3-report.md", help="markdown 报告")
    p3.add_argument("--n-miss", type=int, default=30, help="抽样：门控全跳的视觉页数")
    p3.add_argument("--n-kept", type=int, default=30, help="抽样：门控保留的视觉页数")
    p3.add_argument("--votes", type=int, default=3, help="self-consistency 每条件投票次数")
    p3.add_argument(
        "--workers", type=int, default=3,
        help="并发（≤3：既尊重 429 限流，也降低 pymupdf 非线程安全渲染的暴露）",
    )
    p3.add_argument("--zoom", type=float, default=2.0, help="页面渲染缩放")
    p3.set_defaults(func=cmd_l3)

    pj = sub.add_parser("joint", help="近纯色两阈值联合扫描（复用 L2 缓存，零下载/零云调用）")
    pj.add_argument("--cache", default="out/l2-cache.jsonl", help="L2 逐图特征缓存 JSONL")
    pj.add_argument("--report", default="out/joint-report.md", help="markdown 报告")
    pj.add_argument("--json", default="out/joint-metrics.json", help="机读指标")
    pj.set_defaults(func=cmd_joint)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
