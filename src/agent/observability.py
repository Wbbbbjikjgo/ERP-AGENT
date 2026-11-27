"""
可观测性基础设施：traceId 上下文、请求指标、Token/成本统计、Prometheus 输出。

设计目标：
- 一条请求从 HTTP → Agent → Tool/MCP → ERP 都能带上同一个 traceId
- 日志自动附 trace_id / tenant_id / user_id
- 指标覆盖请求、延迟、LLM token、工具错误、成本
"""
from __future__ import annotations

import time
import uuid
from contextvars import ContextVar
from typing import Optional

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from .config import LLM_INPUT_PRICE_PER_1K, LLM_OUTPUT_PRICE_PER_1K

# ============================================================
# 上下文变量
# ============================================================

_trace_id: ContextVar[str] = ContextVar("trace_id", default="")
_tenant_id: ContextVar[str] = ContextVar("tenant_id", default="")
_user_id: ContextVar[str] = ContextVar("user_id", default="")


def new_trace_id() -> str:
    return uuid.uuid4().hex


def bind_identity(tenant_id: str, user_id: str, trace_id: str | None = None) -> None:
    """绑定当前请求的身份与 trace（在同一请求任务内生效）。"""
    _tenant_id.set(tenant_id or "")
    _user_id.set(user_id or "")
    if trace_id:
        _trace_id.set(trace_id)


def bind_trace(trace_id: str) -> None:
    _trace_id.set(trace_id or "")


def current_trace_id() -> str:
    return _trace_id.get()


def current_tenant_id() -> str:
    return _tenant_id.get()


def current_user_id() -> str:
    return _user_id.get()


def trace_headers() -> dict[str, str]:
    """向下游（MCP / ERP）透传的追踪头。"""
    headers: dict[str, str] = {}
    if current_trace_id():
        headers["X-Request-Id"] = current_trace_id()
    if current_tenant_id():
        headers["X-Tenant-Id"] = current_tenant_id()
    if current_user_id():
        headers["X-User-Id"] = current_user_id()
    return headers


# ============================================================
# Prometheus 指标
# ============================================================

from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST  # noqa: E402

REQUESTS = Counter(
    "agent_http_requests_total",
    "HTTP requests",
    ["method", "path", "status"],
)
REQUEST_LATENCY = Histogram(
    "agent_http_request_duration_seconds",
    "HTTP request latency",
    ["method", "path"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120),
)
ACTIVE_REQUESTS = Gauge("agent_active_requests", "In-flight requests")
ERRORS = Counter("agent_errors_total", "Application errors", ["kind"])

LLM_TOKENS = Counter(
    "agent_llm_tokens_total",
    "LLM tokens",
    ["model", "kind"],  # kind: prompt | completion
)
LLM_COST = Counter("agent_llm_cost_total", "Estimated LLM cost", ["model"])
TOOL_CALLS = Counter(
    "agent_tool_calls_total",
    "Tool calls",
    ["tool", "status"],  # status: ok | error | blocked
)


def record_llm_usage(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """记录 token 与估算成本，返回本次成本。"""
    prompt_tokens = max(0, int(prompt_tokens or 0))
    completion_tokens = max(0, int(completion_tokens or 0))
    LLM_TOKENS.labels(model=model or "unknown", kind="prompt").inc(prompt_tokens)
    LLM_TOKENS.labels(model=model or "unknown", kind="completion").inc(completion_tokens)
    cost = (
        prompt_tokens / 1000.0 * LLM_INPUT_PRICE_PER_1K
        + completion_tokens / 1000.0 * LLM_OUTPUT_PRICE_PER_1K
    )
    if cost:
        LLM_COST.labels(model=model or "unknown").inc(cost)
    return cost


def record_tool_call(tool: str, status: str = "ok") -> None:
    TOOL_CALLS.labels(tool=tool or "unknown", status=status).inc()


def metrics_response():
    from starlette.responses import Response

    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ============================================================
# FastAPI 中间件
# ============================================================

class TraceContextMiddleware(BaseHTTPMiddleware):
    """为每个请求生成/透传 traceId，并记录请求耗时与状态码。"""

    async def dispatch(self, request: Request, call_next):
        incoming = request.headers.get("X-Request-Id") or request.headers.get("X-Trace-Id")
        trace_id = incoming or new_trace_id()
        bind_trace(trace_id)
        request.state.trace_id = trace_id

        ACTIVE_REQUESTS.inc()
        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-Id"] = trace_id
            return response
        finally:
            elapsed = time.perf_counter() - start
            ACTIVE_REQUESTS.dec()
            path = request.url.path
            REQUESTS.labels(method=request.method, path=path, status=str(status_code)).inc()
            REQUEST_LATENCY.labels(method=request.method, path=path).observe(elapsed)
