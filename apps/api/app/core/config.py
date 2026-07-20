"""应用配置：pydantic-settings 读取环境变量（.env）。"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

_CHANNELS = ("ocr", "rewrite", "vlm", "embed", "qa")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # 数据库
    database_url: str = "postgresql+asyncpg://reviewagent:reviewagent@localhost:5432/reviewagent"

    # 认证
    jwt_secret: str = "change-me-in-production"
    jwt_alg: str = "HS256"
    jwt_expire_minutes: int = 1440
    invite_expire_hours: int = 168

    # LiteLLM 五通道模型别名
    litellm_ocr_model: str = "gpt-4o-mini"
    litellm_rewrite_model: str = "gpt-4o-mini"
    litellm_vlm_model: str = "gpt-4o"
    litellm_embed_model: str = "text-embedding-3-small"
    litellm_qa_model: str = "gpt-4o"
    litellm_api_base: str | None = None
    litellm_api_key: str | None = None
    embed_dim: int = 1536

    # QA：默认使用 fixtures，便于无云密钥独立开发；联调云模型时设 QA_USE_FIXTURE=false
    qa_use_fixture: bool = True
    qa_top_k: int = 5
    qa_token_budget: int = 2048

    # 对象存储
    storage_root: str = "./storage"

    # 应用
    app_env: str = "dev"
    cors_origins: str = "http://localhost:5173,http://localhost"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def model_for(self, channel: str) -> str:
        """按逻辑通道返回配置的模型别名。"""
        mapping = {
            "ocr": self.litellm_ocr_model,
            "rewrite": self.litellm_rewrite_model,
            "vlm": self.litellm_vlm_model,
            "embed": self.litellm_embed_model,
            "qa": self.litellm_qa_model,
        }
        if channel not in mapping:
            raise ValueError(f"未知的 LiteLLM 通道: {channel}（可选 {_CHANNELS}）")
        return mapping[channel]


@lru_cache
def get_settings() -> Settings:
    return Settings()
