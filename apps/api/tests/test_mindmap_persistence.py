"""MAP 数据库持久化：跨应用实例、关系保存与删除语义。"""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from tests._helpers import auth_header


async def _create_node(client, kb_id: str, headers: dict[str, str], title: str) -> dict:
    response = await client.post(
        "/map/nodes",
        json={"kb_id": kb_id, "title": title, "node_type": "concept"},
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


async def _create_edge(
    client,
    kb_id: str,
    headers: dict[str, str],
    src: str,
    dst: str,
) -> dict:
    response = await client.post(
        "/map/edges",
        json={"kb_id": kb_id, "src": src, "dst": dst, "relation": "contains"},
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


async def test_node_and_edge_survive_new_app_instance(client, demo):
    """重新创建 FastAPI 应用不应重置已经保存的节点、位置和边。"""

    from app.main import create_app

    kb_id = demo["KB"]
    headers = auth_header(demo["OWNER"])
    parent = await _create_node(client, kb_id, headers, "持久化父节点")
    child = await _create_node(client, kb_id, headers, "持久化子节点")
    edge = await _create_edge(client, kb_id, headers, parent["id"], child["id"])

    updated = await client.patch(
        f"/map/nodes/{child['id']}",
        json={
            "version": child["version"],
            "meta": {"created_by": "user", "position": {"x": 321, "y": 123}},
        },
        headers=headers,
    )
    assert updated.status_code == 200

    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://test/api/v1") as next_client:
        graph = (await next_client.get(f"/kbs/{kb_id}/map", headers=headers)).json()

    saved_node = next(node for node in graph["nodes"] if node["id"] == child["id"])
    assert saved_node["meta"]["position"] == {"x": 321, "y": 123}
    assert any(item["id"] == edge["id"] for item in graph["edges"])


async def test_delete_node_promotes_contains_children(client, demo):
    """默认删除中间节点后，父节点应直接连接原有子节点。"""

    kb_id = demo["KB"]
    headers = auth_header(demo["OWNER"])
    parent = await _create_node(client, kb_id, headers, "父节点")
    middle = await _create_node(client, kb_id, headers, "中间节点")
    child = await _create_node(client, kb_id, headers, "子节点")
    await _create_edge(client, kb_id, headers, parent["id"], middle["id"])
    await _create_edge(client, kb_id, headers, middle["id"], child["id"])

    response = await client.delete(f"/map/nodes/{middle['id']}", headers=headers)
    assert response.status_code == 204

    graph = (await client.get(f"/kbs/{kb_id}/map", headers=headers)).json()
    assert all(node["id"] != middle["id"] for node in graph["nodes"])
    assert any(
        edge["src"] == parent["id"]
        and edge["dst"] == child["id"]
        and edge["relation"] == "contains"
        for edge in graph["edges"]
    )


async def test_edge_rejects_cross_kb_or_missing_nodes(client, demo):
    """数据库层必须阻止把当前知识库连接到不存在的节点。"""

    kb_id = demo["KB"]
    headers = auth_header(demo["OWNER"])
    node = await _create_node(client, kb_id, headers, "有效节点")
    response = await client.post(
        "/map/edges",
        json={
            "kb_id": kb_id,
            "src": node["id"],
            "dst": "00000000-0000-4000-8000-000000000099",
            "relation": "contains",
        },
        headers=headers,
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "EDGE_INVALID"


async def test_delete_adopted_node_clears_qa_reference(client, demo):
    """删除已被 QA 消息采纳的节点时应解除外键引用并保留消息。"""

    from sqlalchemy import select

    from app.core.db import async_session_maker
    from app.models import QaMessage

    headers = auth_header(demo["OWNER"])
    response = await client.delete(f"/map/nodes/{demo['QA_NODE']}", headers=headers)
    assert response.status_code == 204

    async with async_session_maker() as session:
        message = await session.scalar(select(QaMessage).where(QaMessage.id == demo["MSG_2"]))
    assert message is not None
    assert message.adopted_node_id is None
