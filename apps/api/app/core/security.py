"""认证原语：JWT 签发/校验、密码哈希、邀请签名 token。"""

from __future__ import annotations

import datetime as dt
from typing import Any

import jwt
from passlib.context import CryptContext

from app.core.config import get_settings
from app.core.errors import AuthError, ValidationFailed

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def create_access_token(
    sub: str, *, extra: dict[str, Any] | None = None, expires_minutes: int | None = None
) -> str:
    settings = get_settings()
    now = _now()
    exp = now + dt.timedelta(minutes=expires_minutes or settings.jwt_expire_minutes)
    payload: dict[str, Any] = {"sub": sub, "iat": int(now.timestamp()), "exp": int(exp.timestamp())}
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_alg)


def decode_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_alg])
    except jwt.PyJWTError as exc:
        raise AuthError("登录态无效或已过期", code="AUTH_INVALID") from exc


def create_invite_token(kb_id: str, role: str, *, expires_hours: int | None = None) -> str:
    """邀请链接 = 签名 token（kb_id + role + 过期时间）。"""
    settings = get_settings()
    now = _now()
    exp = now + dt.timedelta(hours=expires_hours or settings.invite_expire_hours)
    payload = {
        "typ": "invite",
        "kb_id": kb_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_alg)


def decode_invite_token(token: str) -> dict[str, Any]:
    payload = decode_token(token)
    if payload.get("typ") != "invite":
        raise ValidationFailed("邀请令牌无效", code="VALIDATION_INVITE")
    return payload
