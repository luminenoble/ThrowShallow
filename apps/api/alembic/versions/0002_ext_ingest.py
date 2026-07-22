"""EXT 摄取基线：ingest_stage_records（管线幂等）+ gate_decisions（门控日志）。

沿用 metadata 真源方案：checkfirst 建缺失表——0001 起的全新库已由 create_all 建全，
本迁移只对存量库补建两张新表。

Revision ID: 0002_ext_ingest
Revises: 0001_initial
Create Date: 2026-07-18
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

import app.models  # noqa: F401 —— 触发模型注册
from app.core.db import Base

revision: str = "0002_ext_ingest"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("ingest_stage_records", "gate_decisions")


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
