"""
身份认证与租户上下文。

- 生产：`AUTH_MODE=jwt`，从 `Authorization: Bearer <JWT>` 解析 tenant_id/user_id
- 开发：`AUTH_MODE=dev`，从 `X-Tenant-Id` / `X-User-Id` / `X-Username` 读取（便于联调）

禁止再信任请求体里的 user_id —— 身份必须由服务端鉴权结果决定。
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

import jwt
from fastapi import Header, HTTPException, Request, status

from ..agent.config import (
    APP_ENV,
    AUTH_MODE,
    DEFAULT_TENANT,
    DEFAULT_USER,
    JWT_ALGORITHM,
    JWT_SECRET,
    JWT_TTL_SECONDS,
)
from ..agent.log_utils import web_logger
from ..agent.observability import bind_identity


@dataclass(frozen=True)
class Identity:
    tenant_id: str
    user_id: str
    username: str = "用户"
    roles: tuple[str, ...] = ("user",)

    @property
    def key(self) -> str:
        return f"{self.tenant_id}:{self.user_id}"


def validate_security_config() -> None:
    """生产环境启动前校验安全配置，配置不安全时拒绝启动。"""
    if APP_ENV == "prod" and AUTH_MODE != "jwt":
        raise RuntimeError("APP_ENV=prod 时必须设置 AUTH_MODE=jwt，禁止无鉴权上线")
    if AUTH_MODE == "jwt" and JWT_SECRET == "dev-insecure-secret-change-me-32chars-min":
        if APP_ENV == "prod":
            raise RuntimeError("生产环境必须设置 JWT_SECRET，不能使用默认值")


def create_token(
    tenant_id: str,
    user_id: str,
    username: str = "用户",
    roles: tuple[str, ...] = ("user",),
    ttl_seconds: int | None = None,
) -> str:
    """签发 JWT（HS256），用于测试或对接统一登录服务。"""
    now = int(time.time())
    payload = {
        "sub": user_id,
        "tenant_id": tenant_id,
        "username": username,
        "roles": list(roles),
        "iat": now,
        "exp": now + int(ttl_seconds or JWT_TTL_SECONDS),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> Identity:
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="token 已过期")
    except jwt.InvalidTokenError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"token 无效: {e}")

    tenant_id = str(payload.get("tenant_id") or "")
    user_id = str(payload.get("sub") or "")
    if not tenant_id or not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="token 缺少 tenant_id/sub")

    roles = payload.get("roles") or ["user"]
    return Identity(
        tenant_id=tenant_id,
        user_id=user_id,
        username=str(payload.get("username") or "用户"),
        roles=tuple(str(r) for r in roles),
    )


async def get_identity(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    x_tenant_id: Optional[str] = Header(default=None),
    x_user_id: Optional[str] = Header(default=None),
    x_username: Optional[str] = Header(default=None),
) -> Identity:
    """FastAPI 依赖：解析并返回当前请求身份。"""
    if AUTH_MODE == "jwt":
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="缺少 Bearer token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        identity = decode_token(authorization.split(" ", 1)[1].strip())
        request.state.identity = identity
        bind_identity(identity.tenant_id, identity.user_id, getattr(request.state, "trace_id", None))
        return identity

    # dev 模式：允许通过 header 模拟不同租户/用户，便于本地联调与隔离测试
    identity = Identity(
        tenant_id=x_tenant_id or DEFAULT_TENANT,
        user_id=x_user_id or DEFAULT_USER,
        username=x_username or "用户",
    )
    request.state.identity = identity
    bind_identity(identity.tenant_id, identity.user_id, getattr(request.state, "trace_id", None))
    return identity


def apply_dev_identity(
    identity: Identity,
    user_id: str | None = None,
    username: str | None = None,
) -> Identity:
    """开发模式兼容：允许用请求体里的 user_id/username 模拟用户（生产模式忽略）。"""
    if AUTH_MODE != "dev":
        return identity
    if not user_id and not username:
        return identity

    # header 显式指定身份时优先；只有默认身份才允许请求体覆盖（兼容旧前端）
    final_user = identity.user_id
    if identity.user_id in ("", DEFAULT_USER) and user_id:
        final_user = user_id
    final_name = identity.username
    if identity.username in ("", "用户") and username:
        final_name = username

    if final_user == identity.user_id and final_name == identity.username:
        return identity

    new_identity = Identity(
        tenant_id=identity.tenant_id,
        user_id=final_user,
        username=final_name,
        roles=identity.roles,
    )
    bind_identity(new_identity.tenant_id, new_identity.user_id)
    return new_identity


def require_roles(*roles: str):
    """生成一个要求指定角色的依赖（示例：require_roles('admin')）。"""

    async def _checker(identity: Identity = None) -> Identity:  # type: ignore[assignment]
        # FastAPI 依赖注入无法直接嵌套带参 Depends，这里保留为扩展点
        if identity is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未认证")
        if not set(roles).intersection(identity.roles):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="权限不足")
        return identity

    return _checker


def log_security_boot_info() -> None:
    web_logger.info(
        f"Security config: env={APP_ENV}, auth_mode={AUTH_MODE}, "
        f"jwt_ttl={JWT_TTL_SECONDS}s"
    )
