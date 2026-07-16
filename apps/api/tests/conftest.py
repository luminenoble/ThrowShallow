"""pytest 公共装置：测试用文件 sqlite + 建表 + 用户/库/成员工厂 + ASGI 客户端。

云 AI 调用一律 Mock（respx 拦截 LiteLLM），测试不出网。
"""

from __future__ import annotations

import os
import pathlib
import tempfile

# 必须在导入任何 app.* 之前设置环境（app.core.db 于导入期建 engine）
_TMP_DB = pathlib.Path(tempfile.gettempdir()) / "reviewagent_pytest.db"
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{_TMP_DB}")
os.environ.setdefault("JWT_SECRET", "test-secret-key-that-is-long-enough-32b")
os.environ.setdefault("STORAGE_ROOT", str(pathlib.Path(tempfile.gettempdir()) / "rat-storage"))

import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

import app.models  # noqa: E402,F401 —— 触发全部模型注册进 Base.metadata
from app.core.db import Base, async_session_maker, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models import KbMember, KnowledgeBase, User  # noqa: E402


@pytest_asyncio.fixture
async def db_setup():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def make_user(db_setup):
    async def _make(
        email: str = "user@example.com", password: str = "pw123456", name: str | None = None
    ) -> str:
        async with async_session_maker() as session:
            user = User(
                email=email,
                password_hash=hash_password(password),
                display_name=name or email.split("@")[0],
            )
            session.add(user)
            await session.commit()
            await session.refresh(user)
            return user.id

    return _make


@pytest_asyncio.fixture
async def make_kb(db_setup):
    async def _make(owner_id: str, name: str = "测试知识库") -> str:
        async with async_session_maker() as session:
            kb = KnowledgeBase(name=name, owner_id=owner_id)
            session.add(kb)
            await session.commit()
            await session.refresh(kb)
            return kb.id

    return _make


@pytest_asyncio.fixture
async def add_member(db_setup):
    async def _add(kb_id: str, user_id: str, role: str) -> None:
        async with async_session_maker() as session:
            session.add(KbMember(kb_id=kb_id, user_id=user_id, role=role))
            await session.commit()

    return _add


@pytest_asyncio.fixture
async def client(db_setup):
    from app.main import create_app

    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://test/api/v1") as ac:
        yield ac


@pytest_asyncio.fixture
async def demo(db_setup):
    """写入演示用户/知识库/成员，返回固定 id 表（供 stub 端点测试）。"""
    from app.demo_data import ids, seed_database

    async with async_session_maker() as session:
        await seed_database(session)
    return ids
