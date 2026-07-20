"""问题摄取：/internal/chunks/ingest 与检索默认排除 qa（云 AI 全 Mock）。"""

from __future__ import annotations

from sqlalchemy import select

from app.core.db import async_session_maker
from app.models import Chunk, KbMember, KnowledgeBase, User
from tests._helpers import auth_header
from tests.test_ext_pipeline import _upload_and_wait


def _body(kb, key, text="什么是进程上下文切换？", cited=None, origin="qa"):
    return {
        "idempotency_key": key,
        "kb_id": kb,
        "text": text,
        "kind": "qa",
        "provenance": {
            "origin": origin,
            "thread_id": "th-1",
            "message_id": key.split(":")[-1],
            "answer_message_id": "amsg-1",
            "cited_chunk_ids": cited or [],
        },
    }


async def test_ingest_inherits_anchors_and_attaches_section(client, demo, ai_mock):
    """引用资料 chunk → 继承去重 anchors；有逻辑树 → 挂到某 section；kind=qa 且 doc_id 为空。"""
    kb, oh = demo["KB"], auth_header(demo["OWNER"])
    await _upload_and_wait(client, kb, oh)  # 建出带向量的逻辑树，供 section 挂载
    cited = demo["CHUNK_1"]  # fixtures 资料 chunk，带 anchors

    r = await client.post(
        "/internal/chunks/ingest", json=_body(kb, "qa-message:m1", cited=[cited]), headers=oh
    )
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["created"] is True
    assert data["anchors"], "应继承被引用 chunk 的 anchors"
    assert data["attachment"]["section_id"], "有逻辑树时应挂到某 section"

    async with async_session_maker() as session:
        row = await session.get(Chunk, data["chunk_id"])
        assert row.kind == "qa" and row.doc_id is None
        assert row.origin == "qa" and row.qa_message_id == "m1"
        assert row.embedding is not None and row.section_id == data["attachment"]["section_id"]


async def test_ingest_empty_citations_yields_empty_anchors(client, demo, ai_mock):
    kb, oh = demo["KB"], auth_header(demo["OWNER"])
    r = await client.post(
        "/internal/chunks/ingest",
        json=_body(kb, "ext-auto:sec:run1:h1", cited=[], origin="ext_auto"),
        headers=oh,
    )
    assert r.status_code == 201
    data = r.json()
    assert data["anchors"] == []
    async with async_session_maker() as session:
        row = await session.get(Chunk, data["chunk_id"])
        assert row.origin == "ext_auto" and row.anchors == []


async def test_ingest_idempotent_replay_and_conflict(client, demo, ai_mock):
    kb, oh = demo["KB"], auth_header(demo["OWNER"])
    body = _body(kb, "qa-message:dup")

    r1 = await client.post("/internal/chunks/ingest", json=body, headers=oh)
    assert r1.status_code == 201 and r1.json()["created"] is True
    chunk_id = r1.json()["chunk_id"]

    # 同键同载荷 → 200 created=false，同一 chunk_id
    r2 = await client.post("/internal/chunks/ingest", json=body, headers=oh)
    assert r2.status_code == 200 and r2.json()["created"] is False
    assert r2.json()["chunk_id"] == chunk_id

    # 同键异载荷 → 409 IDEMPOTENCY_CONFLICT
    conflict = _body(kb, "qa-message:dup", text="完全不同的问题？")
    r3 = await client.post("/internal/chunks/ingest", json=conflict, headers=oh)
    assert r3.status_code == 409 and r3.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    async with async_session_maker() as session:
        total = len(
            list(
                (await session.execute(select(Chunk).where(Chunk.kind == "qa"))).scalars()
            )
        )
    assert total == 1  # 幂等：三次调用只产生一个 QA chunk


async def test_ingest_rejects_missing_citation(client, demo, ai_mock):
    kb, oh = demo["KB"], auth_header(demo["OWNER"])
    r = await client.post(
        "/internal/chunks/ingest",
        json=_body(kb, "qa-message:bad", cited=["no-such-chunk"]),
        headers=oh,
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "INGEST_INVALID_CITATION"


async def test_ingest_rejects_cross_kb_citation(client, demo, ai_mock):
    """引用别的知识库的 chunk → 422（EXT 以自身存储为准校验归属）。"""
    kb, oh = demo["KB"], auth_header(demo["OWNER"])
    async with async_session_maker() as session:
        owner = User(email="other@demo.dev", password_hash="x", display_name="o")
        session.add(owner)
        await session.flush()
        other_kb = KnowledgeBase(name="别的库", owner_id=owner.id)
        session.add(other_kb)
        await session.flush()
        session.add(KbMember(kb_id=other_kb.id, user_id=owner.id, role="owner"))
        foreign = Chunk(
            kb_id=other_kb.id, doc_id=None, readable_md="外库内容", summary="外库",
            kind="concept", token_len=5,
        )
        session.add(foreign)
        await session.commit()
        foreign_id = foreign.id

    r = await client.post(
        "/internal/chunks/ingest",
        json=_body(kb, "qa-message:xkb", cited=[foreign_id]),
        headers=oh,
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "INGEST_INVALID_CITATION"


async def test_ingest_requires_editor(client, demo, ai_mock):
    """viewer 不能摄取问题（与 adopt 同级 editor+）。"""
    import uuid

    kb = demo["KB"]
    async with async_session_maker() as session:
        viewer = User(
            email=f"v-{uuid.uuid4().hex[:6]}@demo.dev", password_hash="x", display_name="v"
        )
        session.add(viewer)
        await session.flush()
        session.add(KbMember(kb_id=kb, user_id=viewer.id, role="viewer"))
        await session.commit()
        viewer_id = viewer.id

    r = await client.post(
        "/internal/chunks/ingest",
        json=_body(kb, "qa-message:v"),
        headers=auth_header(viewer_id),
    )
    assert r.status_code == 403


async def test_default_search_excludes_qa_explicit_includes(client, demo, ai_mock):
    kb, oh = demo["KB"], auth_header(demo["OWNER"])
    await client.post(
        "/internal/chunks/ingest",
        json=_body(kb, "qa-message:s1", text="进程调度相关的问题？"),
        headers=oh,
    )

    # 默认检索不含 qa
    r = await client.get(f"/kbs/{kb}/chunks/search?q=进程&k=20", headers=oh)
    assert r.status_code == 200
    assert "qa" not in {i["kind"] for i in r.json()["items"]}

    # 显式 kinds=qa → 能检索到问题块
    r = await client.get(f"/kbs/{kb}/chunks/search?q=进程&k=20&kinds=qa", headers=oh)
    assert any(i["kind"] == "qa" for i in r.json()["items"])
