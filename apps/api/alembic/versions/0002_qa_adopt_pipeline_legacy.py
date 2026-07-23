"""保留 QA 第三阶段旧修订标识，供已部署数据库继续升级。

Revision ID: 0002_qa_adopt_pipeline
Revises: 0001_initial
Create Date: 2026-07-22

第三阶段最初从 0001 直接迁移到此修订。合并 EXT/MAP 迁移链后，其实际
结构变更由 0002_ext_ingest 至 0005_qa_adopt_pipeline 覆盖；本兼容节点只
恢复旧 revision identity，0006 会合并两条历史分支。
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "0002_qa_adopt_pipeline"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """旧部署已经执行过对应结构变更，此兼容节点无需重复 DDL。"""


def downgrade() -> None:
    """结构回退由合并后的正式迁移链负责。"""
