"""章节大纲抽取 stage：全文一次便宜 LLM 调用 → 文档逻辑树骨架（doc 根 + section 节点）。

树与 MAP 思维导图部分独立：这里只建客观的文档结构层，叶节点由 chunking stage
按节切块时挂接。LLM 输出不可解析时退化为单节全文，保证树总是存在。
"""

from __future__ import annotations

from sqlalchemy import select

from app.core.db import new_uuid
from app.models import ChunkTreeNode, Document, Page

from .base import IngestContext
from .util import message_content, parse_json_block

# 每页送入大纲抽取的字符上限（大纲只需版面线索，不需全文）
PAGE_EXCERPT_CHARS = 400

OUTLINE_PROMPT = (
    "以下是一份资料逐页的 OCR 文本节选（【P页码】标记），请抽取章节大纲："
    "识别文档的章节层次，每节给出标题与起止页码；children 表示小节嵌套，可为空。"
    "章节区间按阅读顺序连续覆盖全文，不重叠。"
    '只输出 JSON：{"title": "文档标题", '
    '"sections": [{"title", "page_start", "page_end", "children": []}]}'
)


def _fallback_outline(filename: str, last_page: int) -> dict:
    return {
        "title": filename,
        "sections": [{"title": "全文", "page_start": 1, "page_end": last_page, "children": []}],
    }


def _normalize_sections(sections: list, last_page: int) -> list[dict]:
    """区间清洗：越界钳位、非法丢弃、按起始页排序。"""
    cleaned: list[dict] = []
    for item in sections or []:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        try:
            start = max(1, min(int(item.get("page_start", 1)), last_page))
            end = max(start, min(int(item.get("page_end", last_page)), last_page))
        except (TypeError, ValueError):
            continue
        cleaned.append(
            {
                "title": str(item["title"]),
                "page_start": start,
                "page_end": end,
                "children": _normalize_sections(item.get("children") or [], last_page),
            }
        )
    cleaned.sort(key=lambda s: (s["page_start"], s["page_end"]))
    return cleaned


async def _extract_outline(ctx: IngestContext, pages: list[Page], filename: str) -> dict:
    excerpt = "\n\n".join(
        f"【P{p.page_no}】\n{(p.ocr_text or '').strip()[:PAGE_EXCERPT_CHARS]}" for p in pages
    )
    last_page = pages[-1].page_no if pages else 1
    try:
        response = await ctx.gateway.complete(
            "rewrite",
            [{"role": "user", "content": f"{OUTLINE_PROMPT}\n\n{excerpt}"}],
            usage=ctx.usage,
        )
        data = parse_json_block(message_content(response))
        sections = _normalize_sections(data.get("sections"), last_page)
        if not sections:
            raise ValueError("大纲为空")
        return {"title": str(data.get("title") or filename), "sections": sections}
    except Exception:
        return _fallback_outline(filename, last_page)


def _build_rows(
    ctx: IngestContext, outline: dict, last_page: int
) -> list[ChunkTreeNode]:
    # 主键显式生成：ORM default 在 flush 时才赋值，构造期就要用 parent.id 组树
    root = ChunkTreeNode(
        id=new_uuid(),
        kb_id=ctx.kb_id,
        doc_id=ctx.doc_id,
        parent_id=None,
        seq=0,
        level="doc",
        title=outline["title"],
        page_start=1,
        page_end=last_page,
    )
    rows = [root]

    def _add(sections: list[dict], parent: ChunkTreeNode) -> None:
        for seq, section in enumerate(sections):
            node = ChunkTreeNode(
                id=new_uuid(),
                kb_id=ctx.kb_id,
                doc_id=ctx.doc_id,
                parent_id=parent.id,
                seq=seq,
                level="section",
                title=section["title"],
                page_start=section["page_start"],
                page_end=section["page_end"],
            )
            rows.append(node)
            _add(section["children"], node)

    _add(outline["sections"], root)
    return rows


async def stage_outline(ctx: IngestContext) -> dict:
    async with ctx.session_factory() as session:
        if (
            await session.execute(
                select(ChunkTreeNode.id).where(ChunkTreeNode.doc_id == ctx.doc_id).limit(1)
            )
        ).scalar_one_or_none() is not None:
            return {"sections": 0, "skipped": "tree_exists"}  # 幂等
        doc = await session.get(Document, ctx.doc_id)
        stmt = select(Page).where(Page.doc_id == ctx.doc_id).order_by(Page.page_no)
        pages = list((await session.execute(stmt)).scalars())

    outline = await _extract_outline(ctx, pages, doc.filename)
    last_page = pages[-1].page_no if pages else 1
    rows = _build_rows(ctx, outline, last_page)
    # 主键在 ORM default 已生成，parent_id 引用内存中的 id，直接整批入库
    async with ctx.session_factory() as session:
        session.add_all(rows)
        await session.commit()
    return {"sections": len(rows) - 1, "title": outline["title"]}
