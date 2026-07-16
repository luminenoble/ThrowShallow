"""core/errors：统一错误体格式与异常处理器。"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.errors import (
    ForbiddenError,
    NotFoundError,
    error_body,
    install_error_handlers,
)


def test_error_body_shape():
    body = error_body("KB_FORBIDDEN", "无权访问", {"kb": "1"})
    assert body == {"error": {"code": "KB_FORBIDDEN", "message": "无权访问", "detail": {"kb": "1"}}}


@pytest.mark.asyncio
async def test_app_error_handler_maps_status_and_code():
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/forbidden")
    async def _forbidden():
        raise ForbiddenError(
            "需要更高角色权限", code="ROLE_REQUIRED", detail={"required": "editor"}
        )

    @app.get("/missing")
    async def _missing():
        raise NotFoundError("文档不存在", code="DOCUMENT_NOT_FOUND")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        r = await ac.get("/forbidden")
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "ROLE_REQUIRED"
        assert r.json()["error"]["detail"]["required"] == "editor"

        r = await ac.get("/missing")
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"
