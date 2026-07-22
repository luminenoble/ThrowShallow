"""逐页 OCR + 渲染图 stage。

有文本层的页面直接取文本（0 次云调用，成本门控）；扫描页才走 OCR 通道。
渲染图与 OCR 结果全部写 StoragePort / 落库，同一页只处理一次（幂等）。
"""

from __future__ import annotations

import pymupdf
from sqlalchemy import select

from app.models import Page

from .base import IngestContext
from .normalize import normalized_key
from .util import image_data_url, message_content

# 文本层字符数低于该值视为扫描页，交给 OCR 通道
MIN_TEXT_CHARS = 16
RENDER_ZOOM = 2.0

OCR_PROMPT = "识别图中文字：请按阅读顺序输出这页图片中的全部文字内容，不要添加任何解释。"


def render_key(doc_id: str, page_no: int) -> str:
    return f"pages/{doc_id}/{page_no}.png"


async def _ocr_via_gateway(ctx: IngestContext, png: bytes) -> str:
    response = await ctx.gateway.complete(
        "ocr",
        [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": OCR_PROMPT},
                    {"type": "image_url", "image_url": {"url": image_data_url(png)}},
                ],
            }
        ],
        usage=ctx.usage,
    )
    return message_content(response).strip()


async def stage_ocr(ctx: IngestContext) -> dict:
    pdf_bytes = await ctx.storage.get(normalized_key(ctx.doc_id))
    async with ctx.session_factory() as session:
        stmt = select(Page).where(Page.doc_id == ctx.doc_id)
        existing = {p.page_no: p for p in (await session.execute(stmt)).scalars()}

    ocr_calls = 0
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
        for index, page in enumerate(pdf):
            page_no = index + 1
            prior = existing.get(page_no)
            if prior is not None and prior.ocr_text is not None and prior.render_key:
                continue  # 页级缓存：同一文档只处理一次

            pix = page.get_pixmap(matrix=pymupdf.Matrix(RENDER_ZOOM, RENDER_ZOOM))
            png = pix.tobytes("png")
            key = render_key(ctx.doc_id, page_no)
            await ctx.storage.put(key, png, "image/png")

            text = (page.get_text("text") or "").strip()
            if len(text) < MIN_TEXT_CHARS:
                text = await _ocr_via_gateway(ctx, png)
                ocr_calls += 1

            async with ctx.session_factory() as session:
                if prior is not None:
                    row = await session.get(Page, prior.id)
                    row.ocr_text = text
                    row.render_key = key
                else:
                    session.add(
                        Page(
                            kb_id=ctx.kb_id,
                            doc_id=ctx.doc_id,
                            page_no=page_no,
                            ocr_text=text,
                            render_key=key,
                        )
                    )
                await session.commit()
        page_total = pdf.page_count
    return {"pages": page_total, "ocr_calls": ocr_calls}
