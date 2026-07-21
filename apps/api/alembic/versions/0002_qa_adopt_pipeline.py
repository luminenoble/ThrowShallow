"""QA 第三阶段：稳定消息顺序、问题摄取与幂等入图。

Revision ID: 0002_qa_adopt_pipeline
Revises: 0001_initial
Create Date: 2026-07-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_qa_adopt_pipeline"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    chunk_columns = {column["name"]: column for column in inspector.get_columns("chunks")}
    chunk_uniques = {item["name"] for item in inspector.get_unique_constraints("chunks")}
    chunk_changes = (
        not chunk_columns["doc_id"]["nullable"]
        or "idempotency_key" not in chunk_columns
        or "provenance" not in chunk_columns
        or "uq_chunks_kb_idempotency_key" not in chunk_uniques
    )
    if chunk_changes:
        with op.batch_alter_table("chunks") as batch:
            if not chunk_columns["doc_id"]["nullable"]:
                batch.alter_column("doc_id", existing_type=sa.String(), nullable=True)
            if "idempotency_key" not in chunk_columns:
                batch.add_column(sa.Column("idempotency_key", sa.String(), nullable=True))
            if "provenance" not in chunk_columns:
                batch.add_column(
                    sa.Column(
                        "provenance",
                        sa.JSON(),
                        nullable=False,
                        server_default=sa.text("'{}'"),
                    )
                )
            if "uq_chunks_kb_idempotency_key" not in chunk_uniques:
                batch.create_unique_constraint(
                    "uq_chunks_kb_idempotency_key", ["kb_id", "idempotency_key"]
                )

    map_columns = {column["name"] for column in inspector.get_columns("map_nodes")}
    map_uniques = {item["name"] for item in inspector.get_unique_constraints("map_nodes")}
    if (
        "idempotency_key" not in map_columns
        or "uq_map_nodes_kb_idempotency_key" not in map_uniques
    ):
        with op.batch_alter_table("map_nodes") as batch:
            if "idempotency_key" not in map_columns:
                batch.add_column(sa.Column("idempotency_key", sa.String(), nullable=True))
            if "uq_map_nodes_kb_idempotency_key" not in map_uniques:
                batch.create_unique_constraint(
                    "uq_map_nodes_kb_idempotency_key", ["kb_id", "idempotency_key"]
                )

    message_columns = {column["name"] for column in inspector.get_columns("qa_messages")}
    if "sequence_no" not in message_columns or "evidence_chunk_ids" not in message_columns:
        with op.batch_alter_table("qa_messages") as batch:
            if "sequence_no" not in message_columns:
                batch.add_column(sa.Column("sequence_no", sa.Integer(), nullable=True))
            if "evidence_chunk_ids" not in message_columns:
                batch.add_column(
                    sa.Column(
                        "evidence_chunk_ids",
                        sa.JSON(),
                        nullable=False,
                        server_default=sa.text("'[]'"),
                    )
                )

    rows = bind.execute(
        sa.text(
            "SELECT id, thread_id, created_at, role, sequence_no FROM qa_messages "
            "ORDER BY thread_id, created_at, "
            "CASE role WHEN 'user' THEN 0 ELSE 1 END, id"
        )
    ).mappings()
    if any(row["sequence_no"] is None for row in rows):
        rows = bind.execute(
            sa.text(
                "SELECT id, thread_id, created_at, role, sequence_no FROM qa_messages "
                "ORDER BY thread_id, created_at, "
                "CASE role WHEN 'user' THEN 0 ELSE 1 END, id"
            )
        ).mappings()
        sequence_by_thread: dict[str, int] = {}
        for row in rows:
            sequence_no = sequence_by_thread.get(row["thread_id"], 0) + 1
            sequence_by_thread[row["thread_id"]] = sequence_no
            bind.execute(
                sa.text("UPDATE qa_messages SET sequence_no = :sequence_no WHERE id = :id"),
                {"sequence_no": sequence_no, "id": row["id"]},
            )

    inspector = sa.inspect(bind)
    message_columns = {column["name"]: column for column in inspector.get_columns("qa_messages")}
    message_uniques = {
        item["name"] for item in inspector.get_unique_constraints("qa_messages")
    }
    if (
        message_columns["sequence_no"]["nullable"]
        or "uq_qa_messages_thread_sequence" not in message_uniques
    ):
        with op.batch_alter_table("qa_messages") as batch:
            if message_columns["sequence_no"]["nullable"]:
                batch.alter_column("sequence_no", existing_type=sa.Integer(), nullable=False)
            if "uq_qa_messages_thread_sequence" not in message_uniques:
                batch.create_unique_constraint(
                    "uq_qa_messages_thread_sequence", ["thread_id", "sequence_no"]
                )


def downgrade() -> None:
    with op.batch_alter_table("qa_messages") as batch:
        batch.drop_constraint("uq_qa_messages_thread_sequence", type_="unique")
        batch.drop_column("evidence_chunk_ids")
        batch.drop_column("sequence_no")

    with op.batch_alter_table("map_nodes") as batch:
        batch.drop_constraint("uq_map_nodes_kb_idempotency_key", type_="unique")
        batch.drop_column("idempotency_key")

    with op.batch_alter_table("chunks") as batch:
        batch.drop_constraint("uq_chunks_kb_idempotency_key", type_="unique")
        batch.drop_column("provenance")
        batch.drop_column("idempotency_key")
        batch.alter_column("doc_id", existing_type=sa.String(), nullable=False)
