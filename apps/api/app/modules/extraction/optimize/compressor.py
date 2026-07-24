"""问答期上下文压缩 ContextCompressor 实现（Demo：便宜 LLM 改写压缩）。

保 anchor 映射：anchor_map 以 chunk id 为键透传原始 anchors，压缩只动正文。
LLM 不可用/输出异常时退化为按预算截断，保证问答链路不断。
升级路径：LongLLMLinguaCompressor（问题感知 + 文档重排）。
"""

from __future__ import annotations

from app.core.ai_gateway import AiGateway, UsageContext, get_ai_gateway
from app.core.schemas import Chunk, CompressedContext, SourceAnchor

from ..pipeline.util import estimate_tokens, message_content

COMPRESS_PROMPT = (
    "对以下资料片段做上下文压缩：在不丢失与问题相关信息的前提下改写精简。"
    "务必**逐字保留**原文中出现的所有方括号来源标记（形如 [C数字|id] 的片段标记，"
    "以及正文内的 [node:...] 引用标记），不得改写、翻译、合并或删除——它们是回答溯源引用的锚点，"
    "删掉会导致引用丢失。只输出压缩后的正文，不要解释。"
)


class LlmContextCompressor:
    """实现 core.protocols.ContextCompressor。"""

    def __init__(self, gateway: AiGateway | None = None) -> None:
        self._gateway = gateway or get_ai_gateway()

    async def compress(
        self, query: str, chunks: list[Chunk], token_budget: int
    ) -> CompressedContext:
        anchor_map: dict[str, list[SourceAnchor]] = {c.id: c.anchors for c in chunks}
        source = "\n\n".join(f"[C{i + 1}|{c.id}]\n{c.readable_md}" for i, c in enumerate(chunks))
        if estimate_tokens(source) <= token_budget:
            return CompressedContext(
                text=source, anchor_map=anchor_map, token_len=estimate_tokens(source)
            )
        try:
            response = await self._gateway.complete(
                "rewrite",
                [
                    {
                        "role": "user",
                        "content": (
                            f"{COMPRESS_PROMPT}\n目标预算：约 {token_budget} token。\n"
                            f"问题：{query}\n\n{source}"
                        ),
                    }
                ],
                usage=UsageContext(module="extraction"),
            )
            text = message_content(response).strip()
            if not text:
                raise ValueError("压缩输出为空")
        except Exception:
            text = self._truncate(chunks, token_budget)
        # token_len 如实上报（不夹逼到预算）：LLM 若不听预算返回更长文本，下游据此才不会超算上下文。
        return CompressedContext(
            text=text, anchor_map=anchor_map, token_len=estimate_tokens(text)
        )

    @staticmethod
    def _truncate(chunks: list[Chunk], token_budget: int) -> str:
        """降级：按预算贪心拼接（summary 优先兜住更多块）。

        cost 计入 ``[C编号|id]`` 前缀，避免只算正文导致拼接结果实际超预算、token_len 虚低。
        """
        parts: list[str] = []
        used = 0
        for i, chunk in enumerate(chunks):
            piece = f"[C{i + 1}|{chunk.id}]\n{chunk.readable_md}"
            cost = estimate_tokens(piece)
            if used + cost > token_budget:
                piece = f"[C{i + 1}|{chunk.id}]\n{chunk.summary}"
                cost = estimate_tokens(piece)
                if used + cost > token_budget:
                    break
            parts.append(piece)
            used += cost
        return "\n\n".join(parts)
