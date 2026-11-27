"""
中间件 2: 用户上下文注入（工厂模式，请求级隔离）

真正做两件事：
1. before_agent: 根据 runtime.config 中的 user_id 从 Store 加载该用户的偏好
2. wrap_model_call / awrap_model_call: 把「当前请求的用户身份 + 偏好」动态追加到
   模型请求的 system message，保证单例 Agent 也能服务不同用户（每请求独立）。

为什么不能只在 before_agent 里返回 state：
- Agent 的系统提示词在创建时固定，单例 Agent 无法为每个用户重建；
- LangChain 的 ModelRequest 提供了 system_message 覆写能力，在模型调用前注入最合适。

设计要点：
- 使用 dict 按 thread_id 存储用户上下文，避免全局单例串扰
- create_middleware() 工厂方法为每个 Agent 实例创建独立中间件
- 偏好按 user_id 从 Store 读取，读写统一走 schema.UserPreferences
"""
import threading
from typing import Any, Dict

from langchain.agents.middleware import AgentMiddleware, Runtime
from langchain_core.messages import SystemMessage

from ..log_utils import middleware_logger
from ..schema import (
    ProcurementContext,
    UserPreferences,
    load_user_preferences,
    merge_user_preferences,
    preferences_to_prompt,
)
from .runtime_utils import get_tenant_id, get_thread_id, get_user_id, get_username


class ContextInjectionMiddleware(AgentMiddleware):
    """
    用户上下文注入中间件（请求级隔离 + 偏好真实注入）

    职责：
    - 在每次模型调用前，把当前用户的身份与偏好追加到 system message
    - 使用 thread_id 隔离不同会话的上下文，防止并发串扰
    - 每次请求从 Store 加载最新偏好（按 user_id 隔离）
    - Agent 结束后把当前偏好安全合并回 Store（兜底写入）

    隔离机制：
    - _context_store: Dict[thread_id, ProcurementContext]
    - 线程安全：使用 threading.Lock 保护并发读写
    """

    def __init__(self, user_context: ProcurementContext | None = None, store=None):
        # 默认上下文（仅作为 fallback）
        self._default_context = user_context or ProcurementContext()
        self._store = store
        # 请求级隔离存储：thread_id → ProcurementContext
        self._context_store: Dict[str, ProcurementContext] = {}
        # 请求开始时加载的偏好快照（用于判断上下文是否真的变化）
        self._baseline_preferences: Dict[str, dict] = {}
        self._lock = threading.Lock()
        self.tools = []

    @property
    def name(self) -> str:
        return "ContextInjectionMiddleware"

    # ============================================================
    # Agent 生命周期钩子
    # ============================================================

    def before_agent(self, state: Any, runtime: Runtime) -> dict[str, Any] | None:
        """在 Agent 执行前加载并缓存当前用户的上下文与偏好。"""
        ctx = self._resolve_context(runtime)
        middleware_logger.debug(
            f"Context loaded: thread={self._get_thread_id(runtime)}, "
            f"user={ctx.user_id}, prefs={list(ctx.preferences.keys())}"
        )
        return None

    def after_agent(self, state: Any, runtime: Runtime) -> dict[str, Any] | None:
        """Agent 执行后把上下文中的偏好合并回 Store（兜底，按 user_id 隔离）。"""
        if self._store is None:
            return None

        thread_id = self._get_thread_id(runtime)
        ctx = self._get_context(thread_id)
        if not ctx.preferences:
            return None

        # 仅当上下文偏好相对"请求开始时"发生变化才写回，
        # 否则会用加载时的旧快照覆盖 MemoryUpdateMiddleware 刚写入的新偏好。
        baseline = self._baseline_preferences.get(thread_id)
        if baseline is not None and ctx.preferences == baseline:
            return None

        try:
            merge_user_preferences(self._store, ctx.user_id, ctx.preferences, ctx.tenant_id)
        except Exception as e:
            middleware_logger.warning(f"Failed to persist context preferences: {e}")
        return None

    # ============================================================
    # 模型调用钩子：把偏好真正注入 system message
    # ============================================================

    def wrap_model_call(self, request, handler):
        """同步路径：注入运行时上下文。"""
        return handler(self._inject_context(request))

    async def awrap_model_call(self, request, handler):
        """异步路径（Web 端使用）：注入运行时上下文。"""
        return await handler(self._inject_context(request))

    def _inject_context(self, request):
        """把当前用户上下文追加到 request.system_message，返回新的 request。"""
        ctx = self._resolve_context(request.runtime)
        block = self._format_context(ctx)

        base = request.system_message
        base_text = ""
        if base is not None:
            content = base.content
            base_text = content if isinstance(content, str) else str(content)

        new_message = SystemMessage(content=base_text + block)
        return request.override(system_message=new_message)

    @staticmethod
    def _format_context(ctx: ProcurementContext) -> str:
        """渲染运行时上下文文本块。"""
        prefs = UserPreferences.from_dict(ctx.preferences)
        return (
            "\n\n---\n\n"
            "## 运行时用户上下文（每次请求动态注入，以此为准）\n"
            f"- 用户ID: {ctx.user_id}\n"
            f"- 用户名: {ctx.username}\n"
            "- 用户偏好:\n"
            f"{preferences_to_prompt(prefs)}\n"
            "请严格遵循以上用户偏好（图表类型、输出格式、货币、语言）；"
            "若用户在本轮对话中明确提出新的偏好，以最新指令为准。"
        )

    # ============================================================
    # 上下文管理
    # ============================================================

    def update_context(
        self,
        user_context: ProcurementContext,
        thread_id: str = "",
    ):
        """更新用户上下文（新请求时调用）。"""
        with self._lock:
            if thread_id:
                self._context_store[thread_id] = user_context
                middleware_logger.debug(
                    f"Context updated for thread {thread_id}: user={user_context.user_id}"
                )
            else:
                self._default_context = user_context

    def get_current_context(self, thread_id: str = "") -> ProcurementContext:
        """获取当前上下文。"""
        return self._get_context(thread_id)

    def clear_context(self, thread_id: str):
        """清除指定线程的上下文（会话结束时调用）。"""
        with self._lock:
            self._context_store.pop(thread_id, None)
            self._baseline_preferences.pop(thread_id, None)

    # ============================================================
    # 内部方法
    # ============================================================

    def _resolve_context(self, runtime: Runtime) -> ProcurementContext:
        """解析当前请求的用户上下文（带 thread 级缓存 + Store 加载）。"""
        thread_id = self._get_thread_id(runtime)
        tenant_id = get_tenant_id(runtime, self._default_context.tenant_id)
        user_id = get_user_id(runtime, self._default_context.user_id)
        username = get_username(runtime, self._default_context.username)

        with self._lock:
            cached = self._context_store.get(thread_id)

        # 同一线程同一用户：直接复用（偏好已在请求开始时加载）
        if cached is not None and cached.user_id == user_id and cached.tenant_id == tenant_id:
            return cached

        prefs = load_user_preferences(self._store, user_id, tenant_id)
        ctx = ProcurementContext(
            tenant_id=tenant_id,
            user_id=user_id,
            username=username,
            preferences=prefs.model_dump(),
        )
        with self._lock:
            self._context_store[thread_id] = ctx
            self._baseline_preferences[thread_id] = prefs.model_dump()

        middleware_logger.debug(
            f"Preferences loaded for tenant={tenant_id} user={user_id}: {prefs.model_dump()}"
        )
        return ctx

    def _get_context(self, thread_id: str) -> ProcurementContext:
        """获取指定线程的上下文（线程安全）。"""
        with self._lock:
            return self._context_store.get(thread_id, self._default_context)

    def _get_thread_id(self, runtime: Runtime) -> str:
        """从 runtime 提取 thread_id（兼容 runtime.config / get_config）。"""
        return get_thread_id(runtime, "default")


# ============================================================
# 工厂函数（为每个 Agent 实例创建独立中间件）
# ============================================================

def create_context_middleware(
    user_context: ProcurementContext | None = None,
    store=None,
) -> ContextInjectionMiddleware:
    """工厂函数：创建用户上下文注入中间件。"""
    return ContextInjectionMiddleware(user_context=user_context, store=store)
