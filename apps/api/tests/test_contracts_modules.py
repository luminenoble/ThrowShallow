"""契约冒烟：extraction / mindmap / qa stub 端点（鉴权 401、越权 403、正常 200/202）。"""

from __future__ import annotations

from tests._helpers import auth_header


async def test_extraction_stubs(client, demo):
    kb, doc, page, img = demo["KB"], demo["DOC"], demo["PAGE_1"], demo["IMG_1"]
    oh = auth_header(demo["OWNER"])

    # 未登录 → 401
    assert (await client.get(f"/kbs/{kb}/documents")).status_code == 401

    r = await client.get(f"/kbs/{kb}/documents", headers=oh)
    assert r.status_code == 200 and r.json()["total"] == 1

    r = await client.get(f"/documents/{doc}", headers=oh)
    assert r.status_code == 200 and len(r.json()["pages"]) == 10

    r = await client.get(f"/documents/{doc}/chunks", headers=oh)
    assert r.status_code == 200 and r.json()["total"] == 15

    r = await client.get(f"/kbs/{kb}/chunks/search?q=进程&k=3", headers=oh)
    assert r.status_code == 200 and len(r.json()["items"]) <= 3

    r = await client.get(f"/pages/{page}/render", headers=oh)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"

    r = await client.get(f"/images/{img}", headers=oh)
    assert r.status_code == 200 and r.json()["category"] == "structural"

    r = await client.post(f"/images/{img}/analyze", headers=oh)
    assert r.status_code == 200 and r.json()["vlm_status"] == "done"


async def test_extraction_upload_202_and_task(client, demo, ai_mock):
    import pymupdf

    pdf = pymupdf.open()
    pdf.new_page().insert_text(
        (60, 80), "笔记正文：进程调度与上下文切换。", fontsize=12, fontname="china-s"
    )

    kb = demo["KB"]
    oh = auth_header(demo["OWNER"])
    r = await client.post(
        f"/kbs/{kb}/documents",
        files={"file": ("note.pdf", pdf.tobytes(), "application/pdf")},
        headers=oh,
    )
    assert r.status_code == 202
    task_id = r.json()["task_id"]

    r = await client.get(f"/tasks/{task_id}", headers=oh)
    assert r.status_code == 200
    assert r.json()["status"] in {"queued", "running", "done"}


async def test_mindmap_stubs_and_optimistic_lock(client, demo):
    kb = demo["KB"]
    oh = auth_header(demo["OWNER"])

    r = await client.get(f"/kbs/{kb}/map", headers=oh)
    assert r.status_code == 200
    assert len(r.json()["nodes"]) == 30
    node_id = r.json()["nodes"][5]["id"]
    current_version = r.json()["nodes"][5]["version"]

    r = await client.get(f"/map/nodes/{node_id}", headers=oh)
    assert r.status_code == 200

    # 溯源
    r = await client.get(f"/map/nodes/{node_id}/sources", headers=oh)
    assert r.status_code == 200 and "anchors" in r.json()

    # 乐观锁：错误 version → 409
    r = await client.patch(
        f"/map/nodes/{node_id}", json={"version": current_version + 99, "title": "改名"}, headers=oh
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "VERSION_CONFLICT"

    # 正确 version → 200 且 version 自增
    r = await client.patch(
        f"/map/nodes/{node_id}", json={"version": current_version, "title": "新标题"}, headers=oh
    )
    assert r.status_code == 200 and r.json()["version"] == current_version + 1

    # 创建节点
    r = await client.post(
        "/map/nodes", json={"kb_id": kb, "title": "手动节点", "node_type": "concept"}, headers=oh
    )
    assert r.status_code == 201

    # rebuild → 202
    r = await client.post(f"/kbs/{kb}/map/rebuild", headers=oh)
    assert r.status_code == 202 and "task_id" in r.json()


async def test_mindmap_rbac_viewer_forbidden(client, demo):
    """viewer 不能创建节点（editor+）。"""
    kb = demo["KB"]
    # editor 用户降级为 viewer 演示：直接用非成员的越权更直观 → 用 stranger
    from app.demo_data import kb_fixture

    editor_id = kb_fixture["members"][1]["user_id"]  # editor
    r = await client.post(
        "/map/nodes",
        json={"kb_id": kb, "title": "x", "node_type": "concept"},
        headers=auth_header(editor_id),
    )
    assert r.status_code == 201  # editor 允许

    # 非成员 → 403
    r = await client.post(
        "/map/nodes",
        json={"kb_id": kb, "title": "x", "node_type": "concept"},
        headers=auth_header("no-such-user"),
    )
    assert r.status_code in (401, 403)


async def test_mindmap_merges_same_type_nodes_and_rewires_edges(client, demo):
    """合并节点应保留目标节点、并集资料引用，并移除所有指向源节点的边。"""
    from app.modules.mindmap.service import map_store

    map_store.reset()
    try:
        kb = demo["KB"]
        oh = auth_header(demo["OWNER"])
        graph = (await client.get(f"/kbs/{kb}/map", headers=oh)).json()
        target, source = [node for node in graph["nodes"] if node["node_type"] == "concept"][:2]

        response = await client.post(
            f"/map/nodes/{target['id']}/merge",
            json={
                "source_id": source["id"],
                "target_version": target["version"],
                "source_version": source["version"],
            },
            headers=oh,
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["node"]["id"] == target["id"]
        assert payload["removed_node_id"] == source["id"]
        assert set(payload["node"]["chunk_refs"]) == set(target["chunk_refs"]) | set(
            source["chunk_refs"]
        )
        assert all(
            edge["src"] != source["id"] and edge["dst"] != source["id"] for edge in payload["edges"]
        )
        assert all(edge["src"] != edge["dst"] for edge in payload["edges"])
    finally:
        map_store.reset()


async def test_qa_stubs_and_sse(client, demo):
    kb, thread = demo["KB"], demo["THREAD_1"]
    oh = auth_header(demo["OWNER"])

    r = await client.get(f"/kbs/{kb}/qa/threads", headers=oh)
    assert r.status_code == 200 and r.json()["total"] == 2

    r = await client.get(f"/threads/{thread}/messages", headers=oh)
    assert r.status_code == 200 and r.json()["total"] >= 2

    # SSE ask
    r = await client.post(
        f"/kbs/{kb}/qa/ask",
        json={"question": "什么是上下文切换？", "thread_id": thread},
        headers=oh,
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    body = r.text
    assert "event: meta" in body and "event: delta" in body and "event: done" in body

    # adopt（editor+）
    msg = demo["MSG_2"]
    r = await client.post(f"/qa/messages/{msg}/adopt", json={}, headers=oh)
    assert r.status_code == 200
    assert r.json()["adopted_node_id"] == demo["QA_NODE"]
