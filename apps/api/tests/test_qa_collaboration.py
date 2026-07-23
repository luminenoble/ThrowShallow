from __future__ import annotations

import json

from sqlalchemy import func, select

from app.core.db import async_session_maker
from app.models import QaMessage, QaThread, SyncEvent
from app.modules.qa.service import QaService
from tests._helpers import auth_header


def _events(body: str) -> list[tuple[str, dict]]:
    parsed: list[tuple[str, dict]] = []
    for frame in body.strip().split("\n\n"):
        lines = frame.splitlines()
        event = next(line for line in lines if line.startswith("event:"))[6:].strip()
        data = json.loads(next(line for line in lines if line.startswith("data:"))[5:].strip())
        parsed.append((event, data))
    return parsed


async def _ask(client, kb_id: str, user_id: str, **body) -> list[tuple[str, dict]]:
    response = await client.post(
        f"/kbs/{kb_id}/qa/ask", json=body, headers=auth_header(user_id)
    )
    assert response.status_code == 200
    return _events(response.text)


async def test_two_members_see_threads_and_creator_name(client, demo):
    for user_id in (demo["OWNER"], demo["EDITOR"]):
        response = await client.get(
            f"/kbs/{demo['KB']}/qa/threads", headers=auth_header(user_id)
        )
        assert response.status_code == 200
        thread = next(item for item in response.json()["items"] if item["id"] == demo["THREAD_1"])
        assert thread["created_by"] == demo["OWNER"]
        assert thread["created_by_display_name"] == "演示 Owner"


async def test_other_thread_is_read_only_and_fork_is_independent(client, demo, ai_mock):
    source_before = await client.get(
        f"/threads/{demo['THREAD_1']}/messages", headers=auth_header(demo["EDITOR"])
    )
    denied = await client.post(
        f"/kbs/{demo['KB']}/qa/ask",
        json={
            "question": "不能写原线程",
            "thread_id": demo["THREAD_1"],
            "request_id": "readonly-attempt",
        },
        headers=auth_header(demo["EDITOR"]),
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "QA_THREAD_READ_ONLY"

    forked = await client.post(
        f"/qa/threads/{demo['THREAD_1']}/fork", headers=auth_header(demo["EDITOR"])
    )
    assert forked.status_code == 201
    fork = forked.json()
    assert fork["created_by"] == demo["EDITOR"]
    assert fork["forked_from_thread_id"] == demo["THREAD_1"]

    snapshot = await client.get(
        f"/threads/{fork['id']}/messages", headers=auth_header(demo["EDITOR"])
    )
    assert [item["content_md"] for item in snapshot.json()["items"]] == [
        item["content_md"] for item in source_before.json()["items"]
    ]
    assert all(item["snapshot_of_message_id"] for item in snapshot.json()["items"])

    follow_up = await _ask(
        client,
        demo["KB"],
        demo["EDITOR"],
        question="什么是进程？",
        thread_id=fork["id"],
        request_id="fork-follow-up",
    )
    answer_message_id = follow_up[0][1]["answer_message_id"]
    adopted = await client.post(
        f"/qa/messages/{answer_message_id}/adopt",
        json={"title": "协同 fork 沉淀", "summary_md": "由 Editor 从 fork 线程沉淀。"},
        headers=auth_header(demo["EDITOR"]),
    )
    assert adopted.status_code == 200, adopted.text
    source_after = await client.get(
        f"/threads/{demo['THREAD_1']}/messages", headers=auth_header(demo["EDITOR"])
    )
    fork_after = await client.get(
        f"/threads/{fork['id']}/messages", headers=auth_header(demo["EDITOR"])
    )
    assert source_after.json()["items"] == source_before.json()["items"]
    assert len(fork_after.json()["items"]) == len(snapshot.json()["items"]) + 2


async def test_request_id_retry_reuses_exchange_and_event(client, demo):
    body = {
        "question": "什么是上下文切换？",
        "thread_id": demo["THREAD_1"],
        "request_id": "stable-exchange-1",
    }
    first = await _ask(client, demo["KB"], demo["OWNER"], **body)
    second = await _ask(client, demo["KB"], demo["OWNER"], **body)
    first_meta = first[0][1]
    second_meta = second[0][1]
    assert second_meta["recovered"] is True
    assert second_meta["question_message_id"] == first_meta["question_message_id"]
    assert second_meta["answer_message_id"] == first_meta["answer_message_id"]
    assert "reset" in [name for name, _ in second]
    first_done = next(payload for name, payload in first if name == "done")
    assert first_done["metrics"]["first_delta_ms"] < 3000

    async with async_session_maker() as session:
        message_count = await session.scalar(
            select(func.count())
            .select_from(QaMessage)
            .where(QaMessage.request_id == body["request_id"])
        )
        events = list(
            (
                await session.execute(
                    select(SyncEvent).where(
                        SyncEvent.event_type == "qa.asked",
                        SyncEvent.payload["answer_message_id"].as_string()
                        == first_meta["answer_message_id"],
                    )
                )
            ).scalars()
        )
    assert message_count == 2
    assert len(events) == 1
    assert events[0].payload == {
        "thread_id": demo["THREAD_1"],
        "question_message_id": first_meta["question_message_id"],
        "answer_message_id": first_meta["answer_message_id"],
        "actor_id": demo["OWNER"],
    }


async def test_viewer_can_ask_but_cannot_adopt(client, demo, make_user, add_member):
    viewer = await make_user("viewer@demo.dev")
    await add_member(demo["KB"], viewer, "viewer")
    events = await _ask(
        client,
        demo["KB"],
        viewer,
        question="什么是进程？",
        request_id="viewer-question",
    )
    message_id = events[0][1]["answer_message_id"]
    denied = await client.post(
        f"/qa/messages/{message_id}/adopt", json={}, headers=auth_header(viewer)
    )
    assert denied.status_code == 403


async def test_failed_assistant_is_hidden_and_retry_reuses_it(demo):
    service = QaService()
    exchange = await service.start_exchange(
        demo["KB"], "待恢复问题", demo["OWNER"], demo["THREAD_1"], "failed-request"
    )
    await service.fail_assistant(exchange.assistant_message_id)
    visible = await service.messages_for(demo["THREAD_1"])
    assert exchange.assistant_message_id not in {item["id"] for item in visible}

    recovered = await service.start_exchange(
        demo["KB"], "待恢复问题", demo["OWNER"], demo["THREAD_1"], "failed-request"
    )
    assert recovered.recovered is True
    assert recovered.completed is False
    assert recovered.assistant_message_id == exchange.assistant_message_id


async def test_fork_model_preserves_source_reference(demo):
    service = QaService()
    fork = await service.fork_thread(demo["THREAD_1"], demo["EDITOR"])
    async with async_session_maker() as session:
        row = await session.get(QaThread, fork["id"])
        assert row is not None
        assert row.forked_from_thread_id == demo["THREAD_1"]
