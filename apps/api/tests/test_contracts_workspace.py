"""契约冒烟：workspace（认证 + 库 + 成员 + 邀请），覆盖 M0 验收主流程。"""

from __future__ import annotations


async def _register(client, email, password="pw123456"):
    r = await client.post(
        "/auth/register", json={"email": email, "password": password, "display_name": email}
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_register_login_me(client):
    data = await _register(client, "a@demo.dev")
    token = data["access_token"]
    assert data["user"]["email"] == "a@demo.dev"

    # 错误密码 → 401
    r = await client.post("/auth/login", json={"email": "a@demo.dev", "password": "wrong"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "AUTH_BAD_CREDENTIALS"

    # me
    r = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["email"] == "a@demo.dev"

    # 未登录 → 401
    assert (await client.get("/auth/me")).status_code == 401


async def test_kb_lifecycle_and_rbac(client):
    owner = await _register(client, "owner2@demo.dev")
    oh = {"Authorization": f"Bearer {owner['access_token']}"}

    r = await client.post("/kbs", json={"name": "我的复习库"}, headers=oh)
    assert r.status_code == 201
    kb_id = r.json()["id"]
    assert r.json()["role"] == "owner"

    r = await client.get("/kbs", headers=oh)
    assert r.json()["total"] == 1

    r = await client.get(f"/kbs/{kb_id}", headers=oh)
    assert r.status_code == 200

    # 非成员访问 → 403
    stranger = await _register(client, "stranger2@demo.dev")
    sh = {"Authorization": f"Bearer {stranger['access_token']}"}
    r = await client.get(f"/kbs/{kb_id}", headers=sh)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "KB_FORBIDDEN"


async def test_invite_flow_m0_acceptance(client):
    """Owner 建库 → 生成邀请 → 第二账号加入生效（M0 验收标准）。"""
    owner = await _register(client, "owner3@demo.dev")
    oh = {"Authorization": f"Bearer {owner['access_token']}"}
    kb_id = (await client.post("/kbs", json={"name": "协同库"}, headers=oh)).json()["id"]

    r = await client.post(f"/kbs/{kb_id}/invites", json={"role": "editor"}, headers=oh)
    assert r.status_code == 201
    token = r.json()["token"]

    joiner = await _register(client, "joiner3@demo.dev")
    jh = {"Authorization": f"Bearer {joiner['access_token']}"}
    r = await client.post("/invites/accept", json={"token": token}, headers=jh)
    assert r.status_code == 200
    assert r.json()["role"] == "editor"

    # 成员列表可见二人
    r = await client.get(f"/kbs/{kb_id}/members", headers=oh)
    assert r.json()["total"] == 2

    # 加入产生 member.joined 事件
    r = await client.get(f"/kbs/{kb_id}/events?since=0", headers=oh)
    assert r.status_code == 200
    assert any(e["event_type"] == "member.joined" for e in r.json()["events"])


async def test_workspace_settings_and_member_management(client):
    owner = await _register(client, "settings-owner@demo.dev")
    oh = {"Authorization": f"Bearer {owner['access_token']}"}
    kb_id = (await client.post("/kbs", json={"name": "旧名称"}, headers=oh)).json()["id"]

    r = await client.patch(
        f"/kbs/{kb_id}",
        json={"name": "新名称", "description": "新的知识库描述"},
        headers=oh,
    )
    assert r.status_code == 200
    assert r.json()["name"] == "新名称"
    assert r.json()["description"] == "新的知识库描述"

    member = await _register(client, "settings-member@demo.dev")
    mh = {"Authorization": f"Bearer {member['access_token']}"}
    r = await client.post(
        f"/kbs/{kb_id}/members",
        json={"email": "settings-member@demo.dev", "role": "viewer"},
        headers=oh,
    )
    assert r.status_code == 201
    member_id = r.json()["user_id"]

    r = await client.patch(f"/kbs/{kb_id}/members/{member_id}", json={"role": "editor"}, headers=oh)
    assert r.status_code == 200
    assert r.json()["role"] == "editor"

    r = await client.patch(f"/kbs/{kb_id}/members/{member_id}", json={"role": "viewer"}, headers=mh)
    assert r.status_code == 403

    r = await client.patch(
        f"/kbs/{kb_id}/members/{owner['user']['id']}",
        json={"role": "viewer"},
        headers=oh,
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "OWNER_IMMUTABLE"

    r = await client.delete(f"/kbs/{kb_id}/members/{member_id}", headers=oh)
    assert r.status_code == 204
    r = await client.get(f"/kbs/{kb_id}/members", headers=oh)
    assert r.json()["total"] == 1

    r = await client.delete(f"/kbs/{kb_id}", headers=oh)
    assert r.status_code == 204
    r = await client.get("/kbs", headers=oh)
    assert r.json()["total"] == 0
