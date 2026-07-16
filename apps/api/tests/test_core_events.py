"""core/events：EventBus cursor 自增 + list_since 过滤。"""

from __future__ import annotations

from app.core.events import EventBus


async def test_cursor_monotonic_and_filter(make_user, make_kb):
    owner = await make_user()
    kb = await make_kb(owner)
    bus = EventBus()

    c1 = await bus.emit(kb, "doc.ingested", {"doc": "a"}, actor_id=owner)
    c2 = await bus.emit(kb, "map.node_changed", {"node": "b"})
    c3 = await bus.emit(kb, "qa.asked", {"q": "c"})
    assert c1 < c2 < c3

    # 从头拉取
    rows = await bus.list_since(kb, 0)
    assert [r.event_type for r in rows] == ["doc.ingested", "map.node_changed", "qa.asked"]

    # 增量：只拉 c1 之后
    rows = await bus.list_since(kb, c1)
    assert [r.cursor for r in rows] == [c2, c3]


async def test_events_isolated_by_kb(make_user, make_kb):
    owner = await make_user()
    kb_a = await make_kb(owner, name="A")
    kb_b = await make_kb(owner, name="B")
    bus = EventBus()

    await bus.emit(kb_a, "doc.ingested", {})
    await bus.emit(kb_b, "doc.ingested", {})

    assert len(await bus.list_since(kb_a, 0)) == 1
    assert len(await bus.list_since(kb_b, 0)) == 1
