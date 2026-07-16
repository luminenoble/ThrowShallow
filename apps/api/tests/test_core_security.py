"""core/security：JWT 往返、密码哈希、邀请签名 token。"""

from __future__ import annotations

import pytest

from app.core.errors import AuthError, ValidationFailed
from app.core.security import (
    create_access_token,
    create_invite_token,
    decode_invite_token,
    decode_token,
    hash_password,
    verify_password,
)


def test_jwt_roundtrip():
    token = create_access_token("user-123", extra={"role": "owner"})
    payload = decode_token(token)
    assert payload["sub"] == "user-123"
    assert payload["role"] == "owner"


def test_jwt_invalid_raises_auth_error():
    with pytest.raises(AuthError):
        decode_token("not-a-real-token")


def test_password_hash_and_verify():
    h = hash_password("s3cret-pw")
    assert h != "s3cret-pw"
    assert verify_password("s3cret-pw", h)
    assert not verify_password("wrong", h)


def test_invite_token_roundtrip():
    token = create_invite_token("kb-1", "editor")
    payload = decode_invite_token(token)
    assert payload["kb_id"] == "kb-1"
    assert payload["role"] == "editor"
    assert payload["typ"] == "invite"


def test_non_invite_token_rejected():
    access = create_access_token("user-1")
    with pytest.raises(ValidationFailed):
        decode_invite_token(access)
