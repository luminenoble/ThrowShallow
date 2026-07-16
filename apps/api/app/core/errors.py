"""统一错误体与异常映射。

响应结构（契约）：``{"error": {"code", "message", "detail"}}``
HTTP 状态与 code 前缀对照见 interface-spec「通用 REST 约定」。
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    """业务异常基类；子类声明默认 status_code 与 code，可实例覆盖。"""

    status_code: int = 500
    code: str = "INTERNAL_ERROR"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        detail: dict[str, Any] | None = None,
        status_code: int | None = None,
    ) -> None:
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.detail: dict[str, Any] = detail or {}
        super().__init__(message)


class ValidationFailed(AppError):
    status_code = 400
    code = "VALIDATION_ERROR"


class AuthError(AppError):
    status_code = 401
    code = "AUTH_INVALID"


class ForbiddenError(AppError):
    status_code = 403
    code = "KB_FORBIDDEN"


class NotFoundError(AppError):
    status_code = 404
    code = "NOT_FOUND"


class ConflictError(AppError):
    status_code = 409
    code = "VERSION_CONFLICT"


class PipelineError(AppError):
    status_code = 422
    code = "PIPELINE_FAILED"


class BudgetError(AppError):
    status_code = 429
    code = "BUDGET_EXCEEDED"


def error_body(code: str, message: str, detail: dict[str, Any] | None = None) -> dict:
    return {"error": {"code": code, "message": message, "detail": detail or {}}}


_HTTP_CODE_MAP = {
    400: "VALIDATION_ERROR",
    401: "AUTH_REQUIRED",
    403: "KB_FORBIDDEN",
    404: "NOT_FOUND",
    409: "VERSION_CONFLICT",
    422: "VALIDATION_ERROR",
    429: "BUDGET_EXCEEDED",
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(exc.code, exc.message, exc.detail),
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content=error_body(
                "VALIDATION_ERROR",
                "请求参数校验失败",
                {"errors": jsonable_encoder(exc.errors())},
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_CODE_MAP.get(exc.status_code, "HTTP_ERROR")
        message = exc.detail if isinstance(exc.detail, str) else "请求失败"
        return JSONResponse(status_code=exc.status_code, content=error_body(code, message))
