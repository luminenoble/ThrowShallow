"""LLM 语义切块 + 人类可读化改写 stage。

Prompt 要求输出段落级来源页标记（pages 字段），程序据此组装 ``anchors[]``；
无法定位的段落 anchor 退化为整页。LLM 输出不可解析时退化为逐页成块，保证管线不断。
"""

from __future__ import annotations

from sqlalchemy import select

from app.models import Chunk, ImageAsset, Page

from .base import IngestContext
from .util import estimate_tokens, message_content, parse_json_block

PAGES_PER_BATCH = 4
VALID_KINDS = {"concept", "example", "exam_question"}

SYSTEM_PROMPT = (
    "你是复习资料整理助手，任务是对讲义 OCR 文本做语义切块并改写为人类可读的学习卡片。"
    "要求：每块 300–800 token；readable_md 用 Markdown、保留公式与要点结构；"
    "summary 为一句话摘要；kind 取 concept/example/exam_question 之一；"
    "pages 必须列出该块内容来源的页码（来自输入中的【P页码】标记）；"
    "quote 摘录一小段最能定位来源的原文。"
    '只输出 JSON：{"chunks": [{"readable_md", "summary", "kind", "pages", "quote"}]}'
)


def _batch_prompt(pages: list[Page]) -> str:
    parts = [f"【P{p.page_no}】\n{(p.ocr_text or '').strip()}" for p in pages]
    return "以下是讲义若干页的 OCR 文本，请完成语义切块与可读化改写：\n\n" + "\n\n".join(parts)


def _fallback_chunks(pages: list[Page]) -> list[dict]:
    """LLM 输出不可用时逐页成块，anchor 整页。"""
    return [
        {
            "readable_md": (p.ocr_text or "").strip() or f"第 {p.page_no} 页（无文本）",
            "summary": ((p.ocr_text or "").strip().splitlines() or [""])[0][:80],
            "kind": "concept",
            "pages": [p.page_no],
            "quote": None,
        }
        for p in pages
    ]


async def _rewrite_batch(ctx: IngestContext, pages: list[Page]) -> list[dict]:
    response = await ctx.gateway.complete(
        "rewrite",
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _batch_prompt(pages)},
        ],
        usage=ctx.usage,
    )
    try:
        data = parse_json_block(message_content(response))
        chunks = data["chunks"] if isinstance(data, dict) else data
        assert isinstance(chunks, list)
        return chunks
    except (ValueError, KeyError, AssertionError, TypeError):
        return _fallback_chunks(pages)


async def stage_chunking(ctx: IngestContext) -> dict:
    async with ctx.session_factory() as session:
        if (
            await session.execute(select(Chunk.id).where(Chunk.doc_id == ctx.doc_id).limit(1))
        ).scalar_one_or_none() is not None:
            return {"chunks": 0, "skipped": "already_chunked"}  # 幂等
        stmt = select(Page).where(Page.doc_id == ctx.doc_id).order_by(Page.page_no)
        pages = list((await session.execute(stmt)).scalars())
        stmt = select(ImageAsset).where(
            ImageAsset.doc_id == ctx.doc_id, ImageAsset.vlm_status != "skipped"
        )
        images_by_page_no: dict[int, list[str]] = {}
        page_no_of = {p.id: p.page_no for p in pages}
        for asset in (await session.execute(stmt)).scalars():
            no = page_no_of.get(asset.page_id)
            if no is not None:
                images_by_page_no.setdefault(no, []).append(asset.id)

    created = 0
    valid_nos = set(page_no_of.values())
    for start in range(0, len(pages), PAGES_PER_BATCH):
        batch = pages[start : start + PAGES_PER_BATCH]
        raw_chunks = await _rewrite_batch(ctx, batch)
        rows: list[Chunk] = []
        for item in raw_chunks:
            if not isinstance(item, dict) or not item.get("readable_md"):
                continue
            nos = [n for n in (item.get("pages") or []) if isinstance(n, int) and n in valid_nos]
            if not nos:  # 无法定位 → anchor 退化为该批整页范围
                nos = [p.page_no for p in batch]
            quote = item.get("quote")
            anchors = [
                {"doc_id": ctx.doc_id, "page_no": no, "bbox": None, "quote": quote}
                for no in nos
            ]
            kind = item.get("kind") if item.get("kind") in VALID_KINDS else "concept"
            readable_md = str(item["readable_md"])
            image_refs = sorted({i for no in nos for i in images_by_page_no.get(no, [])})
            rows.append(
                Chunk(
                    kb_id=ctx.kb_id,
                    doc_id=ctx.doc_id,
                    readable_md=readable_md,
                    summary=str(item.get("summary") or readable_md[:80]),
                    anchors=anchors,
                    image_refs=image_refs,
                    kind=kind,
                    token_len=estimate_tokens(readable_md),
                )
            )
        if rows:
            async with ctx.session_factory() as session:
                session.add_all(rows)
                await session.commit()
            created += len(rows)
    return {"chunks": created}
