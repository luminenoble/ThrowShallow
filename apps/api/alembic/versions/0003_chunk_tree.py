"""EXT 文档逻辑树：chunk_tree_nodes（coarse-to-fine 检索索引）。

沿用 checkfirst 补建方案（见 0002 说明）。

Revision ID: 0003_chunk_tree
Revises: 0002_ext_ingest
Create Date: 2026-07-19
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

import app.models  # noqa: F401 —— 触发模型注册
from app.core.db import Base

revision: str = "0003_chunk_tree"
down_revision: str | None = "0002_ext_ingest"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("chunk_tree_nodes",)


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(
        bind=bind, tables=[Base.metadata.tables[t] for t in _TABLES], checkfirst=True
    )


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(
        bind=bind, tables=[Base.metadata.tables[t] for t in _TABLES], checkfirst=True
    )
