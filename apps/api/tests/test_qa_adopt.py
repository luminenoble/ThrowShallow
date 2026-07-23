from __future__ import annotations

import json

import pytest
from sqlalchemy import func, select

from app.core.db import async_session_maker
from app.core.errors import PipelineError
from app.models import Chunk, MapEdge, MapNode, QaMessage, SyncEvent
from app.modules.extraction.service import get_question_ingestor
from app.modules.mindmap.service import get_map_writer
from app.modules.qa.schemas import AdoptIn
from app.modules.qa.service import QaService
from tests._helpers import auth_header


def _assistant_id(body: str) -> str:
    for frame in body.strip().split("\n\n"):
        lines = frame.splitlines()
        if "event: meta" in lines:
            data = next(line for line in lines if line.startswith("data:"))
            return json.loads(data.removeprefix("data:").strip())["message_id"]
    raise AssertionError("SSE 缺少 meta 事件")


async def _ask(client, demo) -> str:
    response = await client.post(
        f"/kbs/{demo['KB']}/qa/ask",
        json={"question": "什么是上下文切换？", "thread_id": demo["THREAD_1"]},
        headers=auth_header(demo["OWNER"]),
    )
    assert response.status_code == 200
    return _assistant_id(response.text)


async def test_adopt_creates_chunk_node_edge_writeback_and_event(client, demo, ai_mock):
    message_id = await _ask(client, demo)
    payload = {
        "title": "上下文切换问答",
        "summary_md": "保存当前现场并恢复目标进程现场。",
        "parent_node_id": demo["NODE_1"],
    }
    response = await client.post(
        f"/qa/messages/{message_id}/adopt",
        json=payload,
        headers=auth_header(demo["OWNER"]),
    )
    assert response.status_code == 200
    node_id = response.json()["adopted_node_id"]

    async with async_session_maker() as session:
        message = await session.get(QaMessage, message_id)
        node = await session.get(MapNode, node_id)
        edge = await session.scalar(
            select(MapEdge).where(
                MapEdge.src == node_id,
                MapEdge.dst == demo["NODE_1"],
                MapEdge.relation == "derived_from",
            )
        )
        chunk = await session.scalar(
            select(Chunk).where(Chunk.idempotency_key.like("qa-message:%"))
        )
        events = list(
            (
                await session.execute(
                    select(SyncEvent).where(
                        SyncEvent.event_type == "qa.adopted",
                        SyncEvent.payload["message_id"].as_string() == message_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        assert message is not None and message.adopted_node_id == node_id
        assert node is not None and node.node_type == "qa"
        assert node.title == payload["title"]
        assert chunk is not None and chunk.id in node.chunk_refs
        assert chunk.doc_id is None and chunk.anchors
        assert edge is not None
        assert len(events) == 1
        assert events[0].payload == {
            "thread_id": message.thread_id,
            "message_id": message_id,
            "adopted_node_id": node_id,
            "actor_id": demo["OWNER"],
        }

    repeated = await client.post(
        f"/qa/messages/{message_id}/adopt",
        json=payload,
        headers=auth_header(demo["OWNER"]),
    )
    assert repeated.status_code == 200
    assert repeated.json()["adopted_node_id"] == node_id
    async with async_session_maker() as session:
        assert (
            await session.scalar(
                select(func.count())
                .select_from(MapNode)
                .where(MapNode.idempotency_key.like("qa-message:%"))
            )
            == 1
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(SyncEvent)
                .where(SyncEvent.event_type == "qa.adopted")
            )
            == 1
        )

    graph = await client.get(f"/kbs/{demo['KB']}/map", headers=auth_header(demo["OWNER"]))
    assert node_id in {node["id"] for node in graph.json()["nodes"]}


class FailingIngestor:
    async def ingest_question(self, command):
        del command
        raise PipelineError("EXT 暂时不可用", code="PIPELINE_INGEST_FAILED")


class FailingMapWriter:
    async def create_qa_node(self, command):
        del command
        raise PipelineError("MAP 暂时不可用", code="MAP_WRITE_FAILED")


async def test_ext_failure_preserves_question_and_answer(client, demo):
    message_id = await _ask(client, demo)
    service = QaService(
        question_ingestor=FailingIngestor(),
        map_writer=get_map_writer(),
    )
    with pytest.raises(PipelineError, match="EXT 暂时不可用"):
        await service.adopt(message_id, AdoptIn(), demo["OWNER"])

    async with async_session_maker() as session:
        message = await session.get(QaMessage, message_id)
        assert message is not None
        assert message.content_md
        assert message.adopted_node_id is None


async def test_map_failure_preserves_qa_and_retry_reuses_ingested_chunk(client, demo, ai_mock):
    message_id = await _ask(client, demo)
    failing = QaService(
        question_ingestor=get_question_ingestor(),
        map_writer=FailingMapWriter(),
    )
    with pytest.raises(PipelineError, match="MAP 暂时不可用"):
        await failing.adopt(message_id, AdoptIn(), demo["OWNER"])

    async with async_session_maker() as session:
        message = await session.get(QaMessage, message_id)
        assert message is not None and message.adopted_node_id is None
        before = await session.scalar(
            select(func.count())
            .select_from(Chunk)
            .where(Chunk.idempotency_key.like("qa-message:%"))
        )
        assert before == 1

    retry = QaService(
        question_ingestor=get_question_ingestor(),
        map_writer=get_map_writer(),
    )
    adopted = await retry.adopt(message_id, AdoptIn(), demo["OWNER"])
    assert adopted.created is True
    async with async_session_maker() as session:
        after = await session.scalar(
            select(func.count())
            .select_from(Chunk)
            .where(Chunk.idempotency_key.like("qa-message:%"))
        )
        assert after == 1
