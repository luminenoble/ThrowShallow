"""迁移旧 QA Chunk provenance JSON，并移除遗留非空列。

Revision ID: 0007_qa_legacy_provenance
Revises: 0006_qa_collaboration_recovery
Create Date: 2026-07-22
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_qa_legacy_provenance"
down_revision: str | None = "0006_qa_collaboration_recovery"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _as_dict(value: object) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _source_hash(text: str, kind: str, cited: list[str]) -> str:
    canonical = json.dumps(
        {"text": text, "kind": kind, "cited": sorted(cited)},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("chunks")}
    if "provenance" not in columns:
        return

    rows = bind.execute(
        sa.text(
            "SELECT id, readable_md, kind, provenance FROM chunks "
            "WHERE provenance IS NOT NULL"
        )
    ).mappings()
    for row in rows:
        provenance = _as_dict(row["provenance"])
        cited = provenance.get("cited_chunk_ids") or []
        cited_ids = [str(item) for item in cited] if isinstance(cited, list) else []
        bind.execute(
            sa.text(
                "UPDATE chunks SET "
                "origin = COALESCE(origin, :origin), "
                "qa_thread_id = COALESCE(qa_thread_id, :thread_id), "
                "qa_message_id = COALESCE(qa_message_id, :message_id), "
                "qa_answer_message_id = COALESCE(qa_answer_message_id, :answer_id), "
                "source_hash = COALESCE(source_hash, :source_hash) "
                "WHERE id = :chunk_id"
            ),
            {
                "origin": provenance.get("origin"),
                "thread_id": provenance.get("thread_id"),
                "message_id": provenance.get("message_id"),
                "answer_id": provenance.get("answer_message_id"),
                "source_hash": _source_hash(
                    str(row["readable_md"]), str(row["kind"]), cited_ids
                ),
                "chunk_id": row["id"],
            },
        )

    with op.batch_alter_table("chunks") as batch:
        batch.drop_column("provenance")


def downgrade() -> None:
    columns = {
        column["name"] for column in sa.inspect(op.get_bind()).get_columns("chunks")
    }
    if "provenance" not in columns:
        with op.batch_alter_table("chunks") as batch:
            batch.add_column(
                sa.Column(
                    "provenance",
                    sa.JSON(),
                    nullable=False,
                    server_default=sa.text("'{}'"),
                )
            )
