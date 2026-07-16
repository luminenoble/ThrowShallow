"""测试辅助函数（非测试模块，不参与收集）。"""

from __future__ import annotations

from app.core.security import create_access_token


def auth_header(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}
