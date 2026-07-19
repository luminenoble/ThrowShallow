"""UI workspace 模块：认证 + 知识库/成员/邀请（M0 真实现，RBAC 与全体端点的依赖）。"""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.errors import AuthError, ConflictError, NotFoundError, ValidationFailed
from app.core.events import get_event_bus
from app.core.rbac import RoleContext, get_current_user, require_role
from app.core.security import (
    create_access_token,
    create_invite_token,
    decode_invite_token,
    hash_password,
    verify_password,
)
from app.models import Invite, KbMember, KnowledgeBase, User
from app.modules.workspace.service import delete_knowledge_base

router = APIRouter(tags=["workspace"])


# ---- Pydantic 契约 ----


class UserOut(BaseModel):
    id: str
    email: str
    display_name: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class RegisterIn(BaseModel):
    email: str
    password: str = Field(min_length=6)
    display_name: str | None = None


class LoginIn(BaseModel):
    email: str
    password: str


class KbIn(BaseModel):
    name: str = Field(min_length=1)
    description: str | None = None


class KbOut(BaseModel):
    id: str
    name: str
    description: str | None = None
    owner_id: str
    role: str | None = None


class MemberOut(BaseModel):
    user_id: str
    email: str
    display_name: str
    role: str


class MemberAddIn(BaseModel):
    email: str
    role: str = "viewer"


class RoleUpdateIn(BaseModel):
    role: str


class InviteIn(BaseModel):
    role: str = "viewer"


class InviteOut(BaseModel):
    id: str
    kb_id: str
    role: str
    token: str
    join_url: str
    expires_at: str


class InviteAcceptIn(BaseModel):
    token: str


_ASSIGNABLE_ROLES = {"viewer", "editor"}


def _user_out(user: User) -> UserOut:
    return UserOut(id=user.id, email=user.email, display_name=user.display_name)


async def _scalar(session: AsyncSession, stmt):
    return (await session.execute(stmt)).scalar_one_or_none()


def _kb_out(kb: KnowledgeBase, role: str | None = None) -> KbOut:
    return KbOut(
        id=kb.id, name=kb.name, description=kb.description, owner_id=kb.owner_id, role=role
    )


def _member_out(user: User, role: str) -> MemberOut:
    return MemberOut(user_id=user.id, email=user.email, display_name=user.display_name, role=role)


# ---- 认证 ----


@router.post("/auth/register", response_model=TokenOut, status_code=201)
async def register(body: RegisterIn, session: AsyncSession = Depends(get_session)) -> TokenOut:
    exists = await _scalar(session, select(User).where(User.email == body.email))
    if exists is not None:
        raise ConflictError("邮箱已注册", code="AUTH_EMAIL_TAKEN")
    user = User(
        email=body.email,
        password_hash=hash_password(body.password),
        display_name=body.display_name or body.email.split("@")[0],
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return TokenOut(access_token=create_access_token(user.id), user=_user_out(user))


@router.post("/auth/login", response_model=TokenOut)
async def login(body: LoginIn, session: AsyncSession = Depends(get_session)) -> TokenOut:
    user = await _scalar(session, select(User).where(User.email == body.email))
    if user is None or not verify_password(body.password, user.password_hash):
        raise AuthError("邮箱或密码错误", code="AUTH_BAD_CREDENTIALS")
    return TokenOut(access_token=create_access_token(user.id), user=_user_out(user))


@router.get("/auth/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> UserOut:
    return _user_out(user)


# ---- 知识库 ----


@router.get("/kbs")
async def list_kbs(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> dict:
    stmt = (
        select(KnowledgeBase, KbMember.role)
        .join(KbMember, KbMember.kb_id == KnowledgeBase.id)
        .where(KbMember.user_id == user.id)
        .order_by(KnowledgeBase.created_at)
    )
    rows = (await session.execute(stmt)).all()
    items = [_kb_out(kb, role).model_dump() for kb, role in rows]
    return {"items": items, "total": len(items), "page": 1, "size": len(items)}


@router.post("/kbs", response_model=KbOut, status_code=201)
async def create_kb(
    body: KbIn, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> KbOut:
    kb = KnowledgeBase(name=body.name, description=body.description, owner_id=user.id)
    session.add(kb)
    await session.flush()
    session.add(KbMember(kb_id=kb.id, user_id=user.id, role="owner"))
    await session.commit()
    await session.refresh(kb)
    return _kb_out(kb, "owner")


@router.get("/kbs/{kb_id}", response_model=KbOut)
async def get_kb(
    kb_id: str,
    ctx: RoleContext = Depends(require_role("viewer")),
    session: AsyncSession = Depends(get_session),
) -> KbOut:
    kb = await session.get(KnowledgeBase, kb_id)
    if kb is None:
        raise NotFoundError("知识库不存在", code="KB_NOT_FOUND")
    return _kb_out(kb, ctx.role)


@router.patch("/kbs/{kb_id}", response_model=KbOut)
async def update_kb(
    kb_id: str,
    body: KbIn,
    ctx: RoleContext = Depends(require_role("owner")),
    session: AsyncSession = Depends(get_session),
) -> KbOut:
    kb = await session.get(KnowledgeBase, kb_id)
    if kb is None:
        raise NotFoundError("知识库不存在", code="KB_NOT_FOUND")
    kb.name = body.name
    kb.description = body.description
    await session.commit()
    return _kb_out(kb, ctx.role)


@router.delete("/kbs/{kb_id}", status_code=204)
async def delete_kb(
    kb_id: str,
    ctx: RoleContext = Depends(require_role("owner")),
    session: AsyncSession = Depends(get_session),
) -> None:
    kb = await session.get(KnowledgeBase, kb_id)
    if kb is not None:
        await delete_knowledge_base(session, kb_id)


# ---- 成员 ----


@router.get("/kbs/{kb_id}/members")
async def list_members(
    kb_id: str,
    ctx: RoleContext = Depends(require_role("viewer")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    stmt = (
        select(KbMember, User)
        .join(User, User.id == KbMember.user_id)
        .where(KbMember.kb_id == kb_id)
        .order_by(KbMember.created_at)
    )
    rows = (await session.execute(stmt)).all()
    items = [_member_out(u, m.role).model_dump() for m, u in rows]
    return {"items": items, "total": len(items), "page": 1, "size": len(items)}


@router.post("/kbs/{kb_id}/members", response_model=MemberOut, status_code=201)
async def add_member(
    kb_id: str,
    body: MemberAddIn,
    ctx: RoleContext = Depends(require_role("owner")),
    session: AsyncSession = Depends(get_session),
) -> MemberOut:
    if body.role not in _ASSIGNABLE_ROLES:
        raise ValidationFailed("非法角色", code="VALIDATION_ROLE")
    user = await _scalar(session, select(User).where(User.email == body.email))
    if user is None:
        raise NotFoundError("用户不存在", code="USER_NOT_FOUND")
    existing = (
        await session.execute(
            select(KbMember).where(KbMember.kb_id == kb_id, KbMember.user_id == user.id)
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("该用户已是成员", code="MEMBER_EXISTS")
    session.add(KbMember(kb_id=kb_id, user_id=user.id, role=body.role))
    await session.commit()
    return _member_out(user, body.role)


@router.patch("/kbs/{kb_id}/members/{user_id}", response_model=MemberOut)
async def update_member_role(
    kb_id: str,
    user_id: str,
    body: RoleUpdateIn,
    ctx: RoleContext = Depends(require_role("owner")),
    session: AsyncSession = Depends(get_session),
) -> MemberOut:
    if body.role not in _ASSIGNABLE_ROLES:
        raise ValidationFailed("非法角色", code="VALIDATION_ROLE")
    member = (
        await session.execute(
            select(KbMember).where(KbMember.kb_id == kb_id, KbMember.user_id == user_id)
        )
    ).scalar_one_or_none()
    if member is None:
        raise NotFoundError("成员不存在", code="MEMBER_NOT_FOUND")
    if member.role == "owner":
        raise ConflictError("知识库所有者的角色不可修改", code="OWNER_IMMUTABLE")
    member.role = body.role
    await session.commit()
    user = await session.get(User, user_id)
    return _member_out(user, body.role)


@router.delete("/kbs/{kb_id}/members/{user_id}", status_code=204)
async def remove_member(
    kb_id: str,
    user_id: str,
    ctx: RoleContext = Depends(require_role("owner")),
    session: AsyncSession = Depends(get_session),
) -> None:
    member = (
        await session.execute(
            select(KbMember).where(KbMember.kb_id == kb_id, KbMember.user_id == user_id)
        )
    ).scalar_one_or_none()
    if member is not None:
        if member.role == "owner":
            raise ConflictError("知识库所有者不可被移除", code="OWNER_IMMUTABLE")
        await session.delete(member)
        await session.commit()


# ---- 邀请 ----


@router.post("/kbs/{kb_id}/invites", response_model=InviteOut, status_code=201)
async def create_invite(
    kb_id: str,
    body: InviteIn,
    ctx: RoleContext = Depends(require_role("owner")),
    session: AsyncSession = Depends(get_session),
) -> InviteOut:
    if body.role not in _ASSIGNABLE_ROLES:
        raise ValidationFailed("非法角色", code="VALIDATION_ROLE")
    token = create_invite_token(kb_id, body.role)
    payload = decode_invite_token(token)
    expires_at = dt.datetime.fromtimestamp(payload["exp"], tz=dt.UTC)
    invite = Invite(
        kb_id=kb_id, role=body.role, token=token, expires_at=expires_at, created_by=ctx.user.id
    )
    session.add(invite)
    await session.commit()
    await session.refresh(invite)
    return InviteOut(
        id=invite.id,
        kb_id=kb_id,
        role=body.role,
        token=token,
        join_url=f"/join/{token}",
        expires_at=expires_at.isoformat(),
    )


@router.post("/invites/accept", response_model=KbOut)
async def accept_invite(
    body: InviteAcceptIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> KbOut:
    payload = decode_invite_token(body.token)
    kb_id = payload["kb_id"]
    role = payload["role"]
    kb = await session.get(KnowledgeBase, kb_id)
    if kb is None:
        raise NotFoundError("知识库不存在", code="KB_NOT_FOUND")
    existing = (
        await session.execute(
            select(KbMember).where(KbMember.kb_id == kb_id, KbMember.user_id == user.id)
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(KbMember(kb_id=kb_id, user_id=user.id, role=role))
        await session.commit()
        await get_event_bus().emit(
            kb_id, "member.joined", {"user_id": user.id, "role": role}, actor_id=user.id
        )
        final_role = role
    else:
        final_role = existing.role
    return KbOut(
        id=kb.id, name=kb.name, description=kb.description, owner_id=kb.owner_id, role=final_role
    )
