"""往年题结构化 stage：文件名/首页特征命中才走 LLM 试题抽取（成本门控）。"""

from __future__ import annotations

import re

from sqlalchemy import select

from app.models import Chunk, Document, ExamQuestion, Page

from .base import IngestContext
from .util import message_content, parse_json_block

EXAM_HINT = re.compile(r"往年|试卷|试题|真题|期末|期中|考试|测验|exam|quiz|test", re.IGNORECASE)
MAX_TEXT_CHARS = 20000

EXTRACT_PROMPT = (
    "以下是一份考试资料的 OCR 文本（含【P页码】标记），请做试题抽取："
    "逐题输出题干 stem、参考答案 answer（原文没有则为 null）、来源页码 pages。"
    '只输出 JSON：{"questions": [{"stem", "answer", "pages"}]}'
)


def looks_like_exam(filename: str, first_page_text: str) -> bool:
    return bool(EXAM_HINT.search(filename) or EXAM_HINT.search(first_page_text[:400]))


async def stage_exam(ctx: IngestContext) -> dict:
    async with ctx.session_factory() as session:
        if (
            await session.execute(
                select(ExamQuestion.id).where(ExamQuestion.doc_id == ctx.doc_id).limit(1)
            )
        ).scalar_one_or_none() is not None:
            return {"questions": 0, "skipped": "already_extracted"}  # 幂等
        doc = await session.get(Document, ctx.doc_id)
        stmt = select(Page).where(Page.doc_id == ctx.doc_id).order_by(Page.page_no)
        pages = list((await session.execute(stmt)).scalars())

    first_text = (pages[0].ocr_text or "") if pages else ""
    if not looks_like_exam(doc.filename, first_text):
        return {"questions": 0, "is_exam": False}

    text = "\n\n".join(f"【P{p.page_no}】\n{(p.ocr_text or '').strip()}" for p in pages)
    response = await ctx.gateway.complete(
        "rewrite",
        [{"role": "user", "content": f"{EXTRACT_PROMPT}\n\n{text[:MAX_TEXT_CHARS]}"}],
        usage=ctx.usage,
    )
    try:
        data = parse_json_block(message_content(response))
        questions = data.get("questions", []) if isinstance(data, dict) else []
    except ValueError:
        return {"questions": 0, "is_exam": True, "error": "unparseable"}

    async with ctx.session_factory() as session:
        stmt = select(Chunk).where(Chunk.doc_id == ctx.doc_id)
        chunks = list((await session.execute(stmt)).scalars())
        created = 0
        for item in questions:
            if not isinstance(item, dict) or not item.get("stem"):
                continue
            nos = {n for n in (item.get("pages") or []) if isinstance(n, int)}
            refs = [
                c.id
                for c in chunks
                if nos & {a.get("page_no") for a in (c.anchors or [])}
            ]
            session.add(
                ExamQuestion(
                    kb_id=ctx.kb_id,
                    doc_id=ctx.doc_id,
                    stem=str(item["stem"]),
                    answer=item.get("answer"),
                    chunk_refs=refs,
                )
            )
            created += 1
        await session.commit()
    return {"questions": created, "is_exam": True}
