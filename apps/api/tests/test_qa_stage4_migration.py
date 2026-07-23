from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path


def test_fresh_database_upgrades_to_stage_four_head(tmp_path):
    api_root = Path(__file__).resolve().parents[1]
    database = tmp_path / "qa-stage4-migration.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{database.as_posix()}"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
        cwd=api_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

    connection = sqlite3.connect(database)
    try:
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        thread_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(qa_threads)")
        }
        message_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(qa_messages)")
        }
        unique_sets = []
        for index in connection.execute("PRAGMA index_list(qa_messages)"):
            if index[2]:
                unique_sets.append(
                    {
                        row[2]
                        for row in connection.execute(
                            f'PRAGMA index_info("{index[1]}")'
                        )
                    }
                )
    finally:
        connection.close()

    assert revision == ("0007_qa_legacy_provenance",)
    assert len(revision[0]) <= 32
    assert "forked_from_thread_id" in thread_columns
    assert {"request_id", "generation_status", "snapshot_of_message_id"} <= message_columns
    assert {"kb_id", "request_id", "role"} in unique_sets


def test_legacy_qa_stage_three_revision_upgrades_to_current_head(tmp_path):
    api_root = Path(__file__).resolve().parents[1]
    database = tmp_path / "qa-stage3-legacy-migration.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{database.as_posix()}"

    initial = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            "alembic.ini",
            "upgrade",
            "0002_qa_adopt_pipeline",
        ],
        cwd=api_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert initial.returncode == 0, initial.stdout + initial.stderr

    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "ALTER TABLE chunks ADD COLUMN provenance JSON NOT NULL DEFAULT '{}'"
        )
        connection.execute(
            """
            INSERT INTO chunks (
                id, kb_id, readable_md, summary, anchors, image_refs, kind, token_len,
                idempotency_key, provenance, created_at, updated_at
            ) VALUES (?, ?, ?, ?, '[]', '[]', 'qa', 1, ?, ?, CURRENT_TIMESTAMP,
                      CURRENT_TIMESTAMP)
            """,
            (
                "legacy-qa-chunk",
                "legacy-kb",
                "旧问题",
                "旧问题",
                "qa-message:legacy-question",
                '{"origin":"qa","thread_id":"legacy-thread",'
                '"message_id":"legacy-question","answer_message_id":"legacy-answer",'
                '"cited_chunk_ids":[]}',
            ),
        )
        connection.commit()
    finally:
        connection.close()

    for target in ("head",):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", target],
            cwd=api_root,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    connection = sqlite3.connect(database)
    try:
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        chunk_columns = {row[1] for row in connection.execute("PRAGMA table_info(chunks)")}
        migrated = connection.execute(
            """
            SELECT origin, qa_thread_id, qa_message_id, qa_answer_message_id, source_hash
            FROM chunks WHERE id = 'legacy-qa-chunk'
            """
        ).fetchone()
    finally:
        connection.close()

    assert revision == ("0007_qa_legacy_provenance",)
    assert len(revision[0]) <= 32
    assert "provenance" not in chunk_columns
    assert migrated[:4] == ("qa", "legacy-thread", "legacy-question", "legacy-answer")
    assert migrated[4]
