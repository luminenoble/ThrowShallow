"""AI 网关：LiteLLM 封装，所有云调用的唯一入口，每次调用落 ApiUsage 记账。

模块禁止绕过本网关直调云 API。模型按逻辑通道（ocr/rewrite/vlm/embed/qa）走配置别名。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.db import async_session_maker
from app.models import ApiUsage


@dataclass
class UsageContext:
    user_id: str | None = None
    kb_id: str | None = None
    module: str | None = None


class AiGateway:
    def __init__(
        self,
        settings: Settings | None = None,
        session_factory: async_sessionmaker = async_session_maker,
    ) -> None:
        self.settings = settings or get_settings()
        self._sf = session_factory

    def _common_kwargs(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {}
        if self.settings.litellm_api_base:
            kwargs["api_base"] = self.settings.litellm_api_base
        if self.settings.litellm_api_key:
            kwargs["api_key"] = self.settings.litellm_api_key
        return kwargs

    async def complete(
        self,
        channel: str,
        messages: list[dict],
        *,
        usage: UsageContext | None = None,
        **kwargs: Any,
    ) -> Any:
        import litellm

        model = self.settings.model_for(channel)
        response = await litellm.acompletion(
            model=model, messages=messages, **self._common_kwargs(), **kwargs
        )
        tokens = _extract_tokens(response)
        await self._record(channel, model, tokens, usage)
        return response

    async def embed(
        self, texts: list[str], *, usage: UsageContext | None = None, **kwargs: Any
    ) -> Any:
        import litellm

        model = self.settings.litellm_embed_model
        response = await litellm.aembedding(
            model=model, input=texts, **self._common_kwargs(), **kwargs
        )
        tokens = _extract_tokens(response)
        await self._record("embed", model, tokens, usage)
        return response

    async def _record(
        self, channel: str, model: str, tokens: int, usage: UsageContext | None
    ) -> None:
        usage = usage or UsageContext()
        async with self._sf() as session:
            session.add(
                ApiUsage(
                    user_id=usage.user_id,
                    kb_id=usage.kb_id,
                    channel=channel,
                    model=model,
                    tokens=tokens,
                    cost_est=0.0,
                    module=usage.module,
                )
            )
            await session.commit()


def _extract_tokens(response: Any) -> int:
    usage = getattr(response, "usage", None)
    if usage is None and isinstance(response, dict):
        usage = response.get("usage")
    if usage is None:
        return 0
    total = getattr(usage, "total_tokens", None)
    if total is None and isinstance(usage, dict):
        total = usage.get("total_tokens")
    return int(total or 0)


_gateway = AiGateway()


def get_ai_gateway() -> AiGateway:
    return _gateway
