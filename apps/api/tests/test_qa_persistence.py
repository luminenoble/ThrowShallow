from __future__ import annotations

import json

from sqlalchemy import select

from app.core.db import async_session_maker
from app.models import QaMessage
from app.modules.qa.prompts import UNCOVERED_ANSWER
from tests._helpers import auth_header


def _sse_events(body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for frame in body.strip().split("\n\n"):
        event = "message"
        data = {}
        for line in frame.splitlines():
            if line.startswith("event:"):
                event = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data = json.loads(line.removeprefix("data:").strip())
        events.append((event, data))
    return events


async def test_ask_stream_is_ordered_and_persisted(client, demo):
    thread = demo["THREAD_1"]
    headers = auth_header(demo["OWNER"])

    response = await client.post(
        f"/kbs/{demo['KB']}/qa/ask",
        json={"question": "什么是上下文切换？", "thread_id": thread},
        headers=headers,
    )

    assert response.status_code == 200
    events = _sse_events(response.text)
    names = [name for name, _ in events]
    assert names[0] == "meta"
    assert "delta" in names
    assert names[-2:] == ["citations", "done"]
    assert events[-2][1]["citations"]

    message_id = events[0][1]["message_id"]
    messages = await client.get(f"/threads/{thread}/messages", headers=headers)
    persisted = next(item for item in messages.json()["items"] if item["id"] == message_id)
    assert persisted["content_md"]
    assert persisted["citations"] == events[-2][1]["citations"]

    items = messages.json()["items"]
    answer_index = next(index for index, item in enumerate(items) if item["id"] == message_id)
    assert items[answer_index - 1]["role"] == "user"
    assert items[answer_index - 1]["content_md"] == "什么是上下文切换？"

    async with async_session_maker() as session:
        stored = await session.scalar(select(QaMessage).where(QaMessage.id == message_id))
        assert stored is not None
        assert stored.evidence_chunk_ids


async def test_uncovered_answer_is_persisted_without_citations(client, demo):
    headers = auth_header(demo["OWNER"])
    response = await client.post(
        f"/kbs/{demo['KB']}/qa/ask",
        json={"question": "法国首都的旅游天气如何？", "thread_id": demo["THREAD_1"]},
        headers=headers,
    )

    events = _sse_events(response.text)
    answer = "".join(data["text"] for name, data in events if name == "delta")
    assert answer == UNCOVERED_ANSWER
    assert next(data for name, data in events if name == "citations")["citations"] == []
