"""MCP Server 侧 trace/tenant/user 上下文（从 HTTP header 注入）。"""
from contextvars import ContextVar

_trace_id: ContextVar[str] = ContextVar("mcp_trace_id", default="")
_tenant_id: ContextVar[str] = ContextVar("mcp_tenant_id", default="")
_user_id: ContextVar[str] = ContextVar("mcp_user_id", default="")


def bind(trace_id: str = "", tenant_id: str = "", user_id: str = "") -> None:
    if trace_id:
        _trace_id.set(trace_id)
    if tenant_id:
        _tenant_id.set(tenant_id)
    if user_id:
        _user_id.set(user_id)


def current_trace_id() -> str:
    return _trace_id.get()


def trace_headers() -> dict[str, str]:
    headers: dict[str, str] = {}
    if _trace_id.get():
        headers["X-Request-Id"] = _trace_id.get()
    if _tenant_id.get():
        headers["X-Tenant-Id"] = _tenant_id.get()
    if _user_id.get():
        headers["X-User-Id"] = _user_id.get()
    return headers
