"""FastAPI 应用装配：路由挂载、错误处理、CORS、stub 状态重置。"""

from __future__ import annotations

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import demo_data
from app.core import events as core_events
from app.core import tasks as core_tasks
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.modules.extraction.router import router as extraction_router
from app.modules.mindmap.router import router as mindmap_router
from app.modules.mindmap.service import map_store
from app.modules.qa.router import router as qa_router
from app.modules.qa.service import qa_store
from app.modules.workspace.router import router as workspace_router

API_PREFIX = "/api/v1"


def _reset_stub_state() -> None:
    """重置进程内 stub 状态（fixtures 归属注册表 + 导图/问答存储），保证测试隔离。"""
    demo_data.reindex()
    map_store.reset()
    qa_store.reset()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ReviewAgent API",
        version="0.1.0",
        description="多模态复习资料一体化 Web 应用",
    )
    install_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    _reset_stub_state()

    api = APIRouter(prefix=API_PREFIX)

    @api.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    for module_router in (
        workspace_router,
        extraction_router,
        mindmap_router,
        qa_router,
        core_tasks.router,
        core_events.router,
    ):
        api.include_router(module_router)

    app.include_router(api)
    return app


app = create_app()
