"""云 AI 调用 Mock 辅助（respx 拦截 LiteLLM → openai 兼容 HTTP）。

按 prompt 中的通道特征词路由 canned 响应；embedding 用文本哈希生成确定性向量。
conftest 的 ``ai_mock`` fixture 基于此装配。
"""

from __future__ import annotations

import hashlib
import json
import re

from httpx import Request, Response

EMBED_DIM = 8


def chat_payload(content: str) -> dict:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1,
        "model": "mock",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
    }


def fake_embedding(text: str, dim: int = EMBED_DIM) -> list[float]:
    digest = hashlib.md5(text.encode()).digest()
    return [b / 255 for b in digest[:dim]]


def _all_text(messages: list) -> str:
    parts: list[str] = []
    for message in messages:
        content = message.get("content", "")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            parts += [c.get("text", "") for c in content if isinstance(c, dict)]
    return "\n".join(parts)


def _mock_chunks(text: str) -> dict:
    """按输入中的【P页码】标记逐页返回一个 chunk（附来源页与 quote）。"""
    pages = sorted({int(m) for m in re.findall(r"【P(\d+)】", text)})
    return {
        "chunks": [
            {
                "readable_md": f"## 第 {no} 页要点\n\n可读化改写正文（mock）。",
                "summary": f"第 {no} 页一句话摘要（mock）",
                "kind": "concept",
                "pages": [no],
                "quote": f"P{no} 原文摘录（mock）",
            }
            for no in pages
        ]
    }


def _mock_outline(text: str) -> dict:
    """按输入页码对半切成两章（单页文档一章），页区间连续覆盖。"""
    pages = sorted({int(m) for m in re.findall(r"【P(\d+)】", text)}) or [1]
    if len(pages) == 1:
        only = pages[0]
        sections = [
            {"title": "第一章（mock）", "page_start": only, "page_end": only, "children": []}
        ]
    else:
        mid = len(pages) // 2
        sections = [
            {
                "title": "第一章（mock）",
                "page_start": pages[0],
                "page_end": pages[mid - 1],
                "children": [],
            },
            {
                "title": "第二章（mock）",
                "page_start": pages[mid],
                "page_end": pages[-1],
                "children": [],
            },
        ]
    return {"title": "文档大纲（mock）", "sections": sections}


def chat_side_effect(request: Request) -> Response:
    body = json.loads(request.content.decode())
    text = _all_text(body.get("messages", []))
    if "章节大纲" in text:
        return Response(
            200, json=chat_payload(json.dumps(_mock_outline(text), ensure_ascii=False))
        )
    if "层级摘要" in text:
        return Response(200, json=chat_payload("层级摘要正文（mock）"))
    if "问题卡片" in text:
        return Response(200, json=chat_payload("## 问题卡片（mock）\n\n复述用户问题的关注点。"))
    if "语义切块" in text:
        return Response(200, json=chat_payload(json.dumps(_mock_chunks(text), ensure_ascii=False)))
    if "试题抽取" in text:
        questions = {"questions": [{"stem": "什么是进程？（mock）", "answer": "略", "pages": [1]}]}
        return Response(200, json=chat_payload(json.dumps(questions, ensure_ascii=False)))
    if "识别图中文字" in text:
        return Response(200, json=chat_payload("OCR 识别文本（mock）"))
    if "描述这张图片" in text:
        desc = {"category": "structural", "desc": "结构示意图（mock）"}
        return Response(200, json=chat_payload(json.dumps(desc, ensure_ascii=False)))
    if "上下文压缩" in text:
        return Response(200, json=chat_payload("[C1] 压缩后的上下文（mock）"))
    return Response(200, json=chat_payload("通用回答（mock）"))


def embeddings_side_effect(request: Request) -> Response:
    body = json.loads(request.content.decode())
    inputs = body.get("input", [])
    if isinstance(inputs, str):
        inputs = [inputs]
    data = [
        {"object": "embedding", "index": i, "embedding": fake_embedding(str(t))}
        for i, t in enumerate(inputs)
    ]
    return Response(
        200,
        json={
            "object": "list",
            "data": data,
            "model": "mock-embed",
            "usage": {"prompt_tokens": 5, "total_tokens": 5},
        },
    )


def llm_calls_matching(respx_mock, keyword: str) -> int:
    """统计已发出的 LLM 请求里 prompt 含关键词的次数（验证门控省调用）。"""
    count = 0
    for call in respx_mock.calls:
        try:
            body = json.loads(call.request.content.decode())
        except (ValueError, AttributeError):
            continue
        if keyword in _all_text(body.get("messages", [])):
            count += 1
    return count
