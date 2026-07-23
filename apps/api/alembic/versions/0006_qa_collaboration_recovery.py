"""QA 第四阶段：线程 fork 与提问幂等恢复。

Revision ID: 0006_qa_collaboration_recovery
Revises: 0005_qa_adopt_pipeline, 0002_qa_adopt_pipeline
Create Date: 2026-07-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_qa_collaboration_recovery"
down_revision: str | Sequence[str] | None = (
    "0005_qa_adopt_pipeline",
    "0002_qa_adopt_pipeline",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    sqlite = bind.dialect.name == "sqlite"
    inspector = sa.inspect(bind)
    thread_columns = {column["name"] for column in inspector.get_columns("qa_threads")}
    if "forked_from_thread_id" not in thread_columns:
        op.add_column(
            "qa_threads", sa.Column("forked_from_thread_id", sa.String(), nullable=True)
        )
    inspector = sa.inspect(bind)
    thread_indexes = {item["name"] for item in inspector.get_indexes("qa_threads")}
    if "ix_qa_threads_forked_from_thread_id" not in thread_indexes:
        op.create_index(
            "ix_qa_threads_forked_from_thread_id",
            "qa_threads",
            ["forked_from_thread_id"],
        )
    thread_fks = {
        tuple(item["constrained_columns"])
        for item in inspector.get_foreign_keys("qa_threads")
    }
    if not sqlite and ("forked_from_thread_id",) not in thread_fks:
        op.create_foreign_key(
            "fk_qa_threads_forked_from",
            "qa_threads",
            "qa_threads",
            ["forked_from_thread_id"],
            ["id"],
        )

    message_columns = {
        column["name"] for column in inspector.get_columns("qa_messages")
    }
    additions = [
        sa.Column("request_id", sa.String(length=128), nullable=True),
        sa.Column(
            "generation_status",
            sa.String(length=16),
            nullable=False,
            server_default="completed",
        ),
        sa.Column("snapshot_of_message_id", sa.String(), nullable=True),
        sa.Column(
            "asked_event_emitted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    ]
    for column in additions:
        if column.name not in message_columns:
            op.add_column("qa_messages", column)

    inspector = sa.inspect(bind)
    message_fks = {
        tuple(item["constrained_columns"])
        for item in inspector.get_foreign_keys("qa_messages")
    }
    message_unique_names = {
        item["name"] for item in inspector.get_unique_constraints("qa_messages")
    }
    message_index_names = {item["name"] for item in inspector.get_indexes("qa_messages")}
    if not sqlite and ("snapshot_of_message_id",) not in message_fks:
        op.create_foreign_key(
            "fk_qa_messages_snapshot_of",
            "qa_messages",
            "qa_messages",
            ["snapshot_of_message_id"],
            ["id"],
        )
    if (
        "uq_qa_messages_kb_request_role" not in message_unique_names
        and "uq_qa_messages_kb_request_role" not in message_index_names
    ):
        if sqlite:
            op.create_index(
                "uq_qa_messages_kb_request_role",
                "qa_messages",
                ["kb_id", "request_id", "role"],
                unique=True,
            )
        else:
            op.create_unique_constraint(
                "uq_qa_messages_kb_request_role",
                "qa_messages",
                ["kb_id", "request_id", "role"],
            )


def downgrade() -> None:
    bind = op.get_bind()
    sqlite = bind.dialect.name == "sqlite"
    if sqlite:
        op.drop_index("uq_qa_messages_kb_request_role", table_name="qa_messages")
    else:
        op.drop_constraint(
            "uq_qa_messages_kb_request_role", "qa_messages", type_="unique"
        )
        op.drop_constraint(
            "fk_qa_messages_snapshot_of", "qa_messages", type_="foreignkey"
        )
    op.drop_column("qa_messages", "asked_event_emitted")
    op.drop_column("qa_messages", "snapshot_of_message_id")
    op.drop_column("qa_messages", "generation_status")
    op.drop_column("qa_messages", "request_id")

    if not sqlite:
        op.drop_constraint(
            "fk_qa_threads_forked_from", "qa_threads", type_="foreignkey"
        )
    op.drop_index("ix_qa_threads_forked_from_thread_id", table_name="qa_threads")
    op.drop_column("qa_threads", "forked_from_thread_id")
