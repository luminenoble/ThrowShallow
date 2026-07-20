"""QA 问题摄取：chunks.doc_id 放开为 null + QA 溯源/挂载列 + 幂等唯一约束。

幂等迁移：0001 的 create_all 以最新 metadata 建表，全新链上 chunks 已含这些列，
故这里对每项变更先探测是否已存在（与 0002/0003 的 checkfirst 思路一致）；
真正生效在「存量库（chunks 无这些列、doc_id NOT NULL）」的增量升级。

列增量用原生 ADD COLUMN；doc_id 可空化与唯一约束用 batch（sqlite 重建表）；
section_id → chunk_tree_nodes 外键仅 postgres 直接 ADD（sqlite 不强制外键，
测试库经 create_all 已含该外键）。

Revision ID: 0004_qa_chunk
Revises: 0003_chunk_tree
Create Date: 2026-07-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_qa_chunk"
down_revision: str | None = "0003_chunk_tree"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NEW_COLUMNS = (
    "origin",
    "idempotency_key",
    "source_hash",
    "qa_thread_id",
    "qa_message_id",
    "qa_answer_message_id",
    "section_id",
)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    columns = {c["name"]: c for c in insp.get_columns("chunks")}
    indexes = {i["name"] for i in insp.get_indexes("chunks")}
    uniques = {u["name"] for u in insp.get_unique_constraints("chunks")}

    for name in _NEW_COLUMNS:
        if name not in columns:
            op.add_column("chunks", sa.Column(name, sa.String(), nullable=True))

    need_nullable = "doc_id" in columns and not columns["doc_id"]["nullable"]
    need_idem_ix = "ix_chunks_idempotency_key" not in indexes
    need_section_ix = "ix_chunks_section_id" not in indexes
    need_unique = "uq_chunk_kb_idem" not in uniques
    if need_nullable or need_idem_ix or need_section_ix or need_unique:
        with op.batch_alter_table("chunks") as batch:
            if need_nullable:
                batch.alter_column("doc_id", existing_type=sa.String(), nullable=True)
            if need_idem_ix:
                batch.create_index("ix_chunks_idempotency_key", ["idempotency_key"])
            if need_section_ix:
                batch.create_index("ix_chunks_section_id", ["section_id"])
            if need_unique:
                batch.create_unique_constraint("uq_chunk_kb_idem", ["kb_id", "idempotency_key"])

    if bind.dialect.name == "postgresql":
        fks = {f["name"] for f in insp.get_foreign_keys("chunks")}
        if "fk_chunks_section" not in fks:
            op.create_foreign_key(
                "fk_chunks_section", "chunks", "chunk_tree_nodes", ["section_id"], ["id"]
            )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if bind.dialect.name == "postgresql":
        fks = {f["name"] for f in insp.get_foreign_keys("chunks")}
        if "fk_chunks_section" in fks:
            op.drop_constraint("fk_chunks_section", "chunks", type_="foreignkey")
    with op.batch_alter_table("chunks") as batch:
        batch.drop_constraint("uq_chunk_kb_idem", type_="unique")
        batch.drop_index("ix_chunks_section_id")
        batch.drop_index("ix_chunks_idempotency_key")
        batch.alter_column("doc_id", existing_type=sa.String(), nullable=False)
    for name in reversed(_NEW_COLUMNS):
        op.drop_column("chunks", name)
