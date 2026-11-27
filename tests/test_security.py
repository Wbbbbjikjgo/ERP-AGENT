import time

import pytest
from fastapi import HTTPException

from src.api_view.security import Identity, create_token, decode_token


def test_token_roundtrip():
    token = create_token("tenant-a", "user-1", "张三", ("user",), ttl_seconds=60)
    identity = decode_token(token)
    assert isinstance(identity, Identity)
    assert identity.tenant_id == "tenant-a"
    assert identity.user_id == "user-1"
    assert identity.username == "张三"
    assert identity.key == "tenant-a:user-1"


def test_expired_token_rejected():
    token = create_token("t", "u", ttl_seconds=-1)
    with pytest.raises(HTTPException) as exc:
        decode_token(token)
    assert exc.value.status_code == 401


def test_invalid_token_rejected():
    with pytest.raises(HTTPException) as exc:
        decode_token("not-a-jwt")
    assert exc.value.status_code == 401
