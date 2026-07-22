"""格式归一 stage：任意支持格式 → 规范 PDF（``docs/{doc_id}/normalized.pdf``）。

PDF 直通；图片/纯文本用 PyMuPDF 现场组版；PPT/DOCX 走 LibreOffice headless，
环境缺 soffice 时报明确错误（Demo 降级约定）。
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess
import tempfile
from pathlib import Path

import pymupdf

from app.core.errors import PipelineError
from app.models import Document

from .base import IngestContext

SUPPORTED_TYPES = {
    ".pdf": "pdf",
    ".ppt": "office",
    ".pptx": "office",
    ".doc": "office",
    ".docx": "office",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".bmp": "image",
    ".md": "text",
    ".txt": "text",
}


def doc_type_of(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_TYPES:
        raise PipelineError(f"不支持的文件格式：{ext or filename}", code="UNSUPPORTED_FORMAT")
    return SUPPORTED_TYPES[ext]


def normalized_key(doc_id: str) -> str:
    return f"docs/{doc_id}/normalized.pdf"


def _image_to_pdf(data: bytes) -> bytes:
    with pymupdf.open(stream=data) as img_doc:
        return img_doc.convert_to_pdf()


def _text_to_pdf(data: bytes) -> bytes:
    out = pymupdf.open()
    text = data.decode("utf-8", errors="replace")
    # 简单分页：每页固定行数，Demo 够用
    lines = text.splitlines() or [""]
    per_page = 45
    for start in range(0, len(lines), per_page):
        page = out.new_page()
        page.insert_text((50, 60), "\n".join(lines[start : start + per_page]), fontsize=11)
    return out.tobytes()


def _office_to_pdf(data: bytes, filename: str) -> bytes:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice is None:
        raise PipelineError(
            "PPT/DOCX 归一需要 LibreOffice（soffice），当前环境未安装",
            code="NORMALIZER_UNAVAILABLE",
        )
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / filename
        src.write_bytes(data)
        subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, str(src)],
            check=True,
            capture_output=True,
            timeout=120,
        )
        pdf = src.with_suffix(".pdf")
        if not pdf.exists():
            raise PipelineError("LibreOffice 转换未产出 PDF", code="NORMALIZE_FAILED")
        return pdf.read_bytes()


async def stage_normalize(ctx: IngestContext) -> dict:
    async with ctx.session_factory() as session:
        doc = await session.get(Document, ctx.doc_id)
        if doc is None or not doc.storage_key:
            raise PipelineError("文档记录缺失或未落盘", code="DOC_MISSING")
        filename, storage_key = doc.filename, doc.storage_key

    raw = await ctx.storage.get(storage_key)
    kind = doc_type_of(filename)
    try:
        if kind == "pdf":
            pdf_bytes = raw
        elif kind == "image":
            pdf_bytes = _image_to_pdf(raw)
        elif kind == "text":
            pdf_bytes = _text_to_pdf(raw)
        else:
            pdf_bytes = await asyncio.to_thread(_office_to_pdf, raw, filename)
    except PipelineError:
        raise
    except Exception as exc:
        raise PipelineError(f"格式归一失败：{exc}", code="NORMALIZE_FAILED") from exc

    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
        page_count = pdf.page_count
    if page_count == 0:
        raise PipelineError("归一后 PDF 无页面", code="NORMALIZE_FAILED")

    await ctx.storage.put(normalized_key(ctx.doc_id), pdf_bytes, "application/pdf")
    async with ctx.session_factory() as session:
        doc = await session.get(Document, ctx.doc_id)
        doc.page_count = page_count
        await session.commit()
    return {"page_count": page_count, "source_type": kind}
