"""core/rbac：require_role 三角色矩阵 + 非成员 + 未登录。"""

from __future__ import annotations

from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.errors import install_error_handlers
from app.core.rbac import RoleContext, require_role
from tests._helpers import auth_header


def _build_app() -> FastAPI:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/kbs/{kb_id}/probe")
    async def _probe(ctx: RoleContext = Depends(require_role("editor"))):
        return {"role": ctx.role, "kb_id": ctx.kb_id}

    return app


async def test_require_role_matrix(make_user, make_kb, add_member):
    owner = await make_user(email="owner@x.com")
    editor = await make_user(email="editor@x.com")
    viewer = await make_user(email="viewer@x.com")
    stranger = await make_user(email="stranger@x.com")
    kb = await make_kb(owner)
    await add_member(kb, owner, "owner")
    await add_member(kb, editor, "editor")
    await add_member(kb, viewer, "viewer")

    transport = ASGITransport(app=_build_app())
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # editor 及以上放行
        assert (await ac.get(f"/kbs/{kb}/probe", headers=auth_header(owner))).status_code == 200
        assert (await ac.get(f"/kbs/{kb}/probe", headers=auth_header(editor))).status_code == 200

        # viewer 角色不足 → 403 ROLE_REQUIRED
        r = await ac.get(f"/kbs/{kb}/probe", headers=auth_header(viewer))
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "ROLE_REQUIRED"

        # 非成员 → 403 KB_FORBIDDEN
        r = await ac.get(f"/kbs/{kb}/probe", headers=auth_header(stranger))
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "KB_FORBIDDEN"

        # 未登录 → 401
        r = await ac.get(f"/kbs/{kb}/probe")
        assert r.status_code == 401
