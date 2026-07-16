"""加载 fixtures/demo-kb 演示种子（用户/知识库/成员）到数据库，幂等。

用法：`uv run python scripts/seed_demo.py`（本地）；容器内迁移完成后自动执行。
stub 端点的文档/导图/问答内容直接从 fixtures 读取，无需入库。
"""

from __future__ import annotations

import asyncio

import app.models  # noqa: F401 —— 注册模型
from app.core.db import Base, async_session_maker, engine
from app.demo_data import seed_database


async def main() -> None:
    async with engine.begin() as conn:
        # 幂等：alembic 已建表则 checkfirst 跳过
        await conn.run_sync(Base.metadata.create_all)
    async with async_session_maker() as session:
        await seed_database(session)
    print("演示种子已加载：知识库 + owner/editor 成员（登录：owner@demo.dev / demo12345）")


if __name__ == "__main__":
    asyncio.run(main())
