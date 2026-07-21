from __future__ import annotations

from sqlalchemy import select

from app.core.db import async_session_maker
from app.models import Chunk
from tests._helpers import auth_header


def _payload(demo: dict, *, text: str = "什么是进程？") -> dict:
    return {
        "idempotency_key": "qa-message:question-test",
        "kb_id": demo["KB"],
        "text": text,
        "kind": "qa",
        "provenance": {
            "origin": "qa",
            "thread_id": demo["THREAD_1"],
            "message_id": "question-test",
            "answer_message_id": "answer-test",
            "cited_chunk_ids": [demo["CHUNK_1"], demo["CHUNK_1"]],
        },
    }


async def test_question_ingest_inherits_anchors_and_is_idempotent(client, demo):
    headers = auth_header(demo["OWNER"])
    first = await client.post("/internal/chunks/ingest", json=_payload(demo), headers=headers)
    assert first.status_code == 201
    assert first.json()["created"] is True
    assert len(first.json()["anchors"]) == 1

    repeated = await client.post("/internal/chunks/ingest", json=_payload(demo), headers=headers)
    assert repeated.status_code == 200
    assert repeated.json()["created"] is False
    assert repeated.json()["chunk_id"] == first.json()["chunk_id"]

    async with async_session_maker() as session:
        chunk = await session.scalar(
            select(Chunk).where(Chunk.id == first.json()["chunk_id"])
        )
        assert chunk is not None
        assert chunk.kind == "qa"
        assert chunk.doc_id is None
        assert chunk.provenance["message_id"] == "question-test"


async def test_question_ingest_rejects_conflict_and_invalid_citation(client, demo):
    headers = auth_header(demo["OWNER"])
    assert (
        await client.post("/internal/chunks/ingest", json=_payload(demo), headers=headers)
    ).status_code == 201

    conflict = await client.post(
        "/internal/chunks/ingest",
        json=_payload(demo, text="同一个幂等键下的另一个问题"),
        headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    invalid = _payload(demo)
    invalid["idempotency_key"] = "qa-message:invalid-citation"
    invalid["provenance"]["message_id"] = "invalid-citation"
    invalid["provenance"]["cited_chunk_ids"] = ["missing-chunk"]
    response = await client.post("/internal/chunks/ingest", json=invalid, headers=headers)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INGEST_INVALID_CITATION"


async def test_default_search_excludes_qa_and_explicit_search_includes_it(client, demo):
    headers = auth_header(demo["OWNER"])
    created = await client.post("/internal/chunks/ingest", json=_payload(demo), headers=headers)
    chunk_id = created.json()["chunk_id"]

    default = await client.get(
        f"/kbs/{demo['KB']}/chunks/search?q=什么是进程&k=50", headers=headers
    )
    assert chunk_id not in {item["id"] for item in default.json()["items"]}

    explicit = await client.get(
        f"/kbs/{demo['KB']}/chunks/search?q=什么是进程&k=50&kinds=qa", headers=headers
    )
    assert chunk_id in {item["id"] for item in explicit.json()["items"]}
