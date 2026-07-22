"""管线共用小工具：token 估算、LLM 返回解析、base64 图片封装。"""

from __future__ import annotations

import base64
import json
import re
from typing import Any

_CJK = re.compile(r"[一-鿿　-〿＀-￯]")


def estimate_tokens(text: str) -> int:
    """粗略 token 估算：CJK 字符 ≈ 1 token，其余 4 字符 ≈ 1 token。"""
    cjk = len(_CJK.findall(text))
    rest = len(text) - cjk
    return max(1, cjk + rest // 4)


def message_content(response: Any) -> str:
    """从 litellm ModelResponse（或 dict 形态）取第一条消息正文。"""
    choices = getattr(response, "choices", None)
    if choices is None and isinstance(response, dict):
        choices = response.get("choices", [])
    if not choices:
        return ""
    first = choices[0]
    message = getattr(first, "message", None)
    if message is None and isinstance(first, dict):
        message = first.get("message", {})
    content = getattr(message, "content", None)
    if content is None and isinstance(message, dict):
        content = message.get("content")
    return content or ""


def parse_json_block(text: str) -> Any:
    """解析 LLM 输出中的 JSON（容忍 ```json 围栏与前后杂讯）；失败抛 ValueError。"""
    stripped = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", stripped, re.DOTALL)
    if fence:
        stripped = fence.group(1).strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        # 退一步：截取首个 { 或 [ 到末个 } 或 ] 的区间再试
        start = min((i for i in (stripped.find("{"), stripped.find("[")) if i >= 0), default=-1)
        end = max(stripped.rfind("}"), stripped.rfind("]"))
        if start >= 0 and end > start:
            return json.loads(stripped[start : end + 1])
        raise ValueError(f"LLM 输出不是合法 JSON：{text[:200]}") from None


def image_data_url(png_bytes: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode()
