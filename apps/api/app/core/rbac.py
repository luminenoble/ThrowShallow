"""认证态与 RBAC：get_current_user + require_role 依赖 + 资源→kb 归属解析注册表。

角色序 owner > editor > viewer。业务端点统一声明 ``require_role(min_role)``；资源→kb_id
的解析在此层完成——路径含 ``kb_id`` 时直接取用，否则各模块注册的解析器按路径参数名解析。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.errors import AuthError, ForbiddenError, NotFoundError
from app.core.security import decode_token
from app.models import KbMember, User

ROLE_ORDER: dict[str, int] = {"viewer": 1, "editor": 2, "owner": 3}

_bearer = HTTPBearer(auto_error=False)

# 资源→kb_id 解析器注册表：{路径参数名: async (session, value) -> kb_id | None}
ResourceResolver = Callable[[AsyncSession, str], Awaitable[str | None]]
_resolvers: dict[str, ResourceResolver] = {}


def register_kb_resolver(param_name: str, resolver: ResourceResolver) -> None:
    """各模块 router 声明自己的资源解析器（如 doc_id / node_id → kb_id）。"""
    _resolvers[param_name] = resolver


@dataclass
class RoleContext:
    user: User
    kb_id: str
    role: str


async def get_current_user(
    cred: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: AsyncSession = Depends(get_session),
) -> User:
    if cred is None:
        raise AuthError("缺少登录凭证", code="AUTH_REQUIRED")
    payload = decode_token(cred.credentials)
    user_id = payload.get("sub")
    user = await session.get(User, user_id) if user_id else None
    if user is None:
        raise AuthError("用户不存在或登录态失效", code="AUTH_INVALID")
    return user


async def _member(session: AsyncSession, kb_id: str, user_id: str) -> KbMember | None:
    stmt = select(KbMember).where(KbMember.kb_id == kb_id, KbMember.user_id == user_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def assert_member(
    session: AsyncSession, kb_id: str, user_id: str, min_role: str = "viewer"
) -> str:
    """校验成员资格与角色，返回其角色；供 base 端点（如 /tasks）复用。"""
    member = await _member(session, kb_id, user_id)
    if member is None:
        raise ForbiddenError("无权访问该知识库", code="KB_FORBIDDEN")
    if ROLE_ORDER[member.role] < ROLE_ORDER[min_role]:
        raise ForbiddenError(
            "需要更高角色权限",
            code="ROLE_REQUIRED",
            detail={"required": min_role, "actual": member.role},
        )
    return member.role


async def _resolve_kb_id(request: Request, session: AsyncSession) -> str | None:
    params = request.path_params
    if "kb_id" in params:
        return params["kb_id"]
    for param_name, resolver in _resolvers.items():
        if param_name in params:
            kb_id = await resolver(session, params[param_name])
            if kb_id:
                return kb_id
    return None


def require_role(min_role: str = "viewer") -> Callable[..., Awaitable[RoleContext]]:
    """FastAPI 依赖工厂：解析资源归属 kb → 校验成员角色 ≥ min_role。"""

    async def dependency(
        request: Request,
        user: User = Depends(get_current_user),
        session: AsyncSession = Depends(get_session),
    ) -> RoleContext:
        kb_id = await _resolve_kb_id(request, session)
        if kb_id is None:
            raise NotFoundError("资源不存在或不属于任何知识库", code="KB_NOT_FOUND")
        role = await assert_member(session, kb_id, user.id, min_role)
        return RoleContext(user=user, kb_id=kb_id, role=role)

    return dependency
