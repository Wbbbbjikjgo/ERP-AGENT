"""
中间件 1: 沙箱健康检查 + 自动恢复

在每次 Agent 执行前 ping 沙箱；不可达时通过 SandboxManager 重建，
并热替换 SandboxBackendProxy 的底层实例（工具无需重启即可继续使用新沙箱）。
"""
import time
from typing import Any

from langchain.agents.middleware import AgentMiddleware, Runtime

from ..log_utils import middleware_logger
from .runtime_utils import get_tenant_id, get_user_id


class SandboxHealthMiddleware(AgentMiddleware):
    """
    沙箱健康检查中间件

    生产模式（传入 SandboxManager / SandboxBackendProxy）：
    - before_agent: ping 当前用户沙箱容器
    - 连续失败 → sandbox_manager.rebuild(user_id) → 热替换 proxy 的底层沙箱
    - 健康状态 + 失败次数记录，避免误判

    开发模式（两者都未传入）：
    - LocalShellBackend 始终视为健康，仅记录心跳
    """

    def __init__(
        self,
        sandbox_manager=None,
        sandbox_backend=None,
        check_interval: float = 60.0,
        user_id: str = "default_user",
        tenant_id: str = "default",
    ):
        self._sandbox_manager = sandbox_manager
        self._sandbox_backend = sandbox_backend
        self._check_interval = check_interval
        self._user_id = user_id
        self._tenant_id = tenant_id
        self._last_check: float = 0
        self._healthy: bool = True
        self._consecutive_failures: int = 0
        self.tools = []

    @property
    def name(self) -> str:
        return "SandboxHealthMiddleware"

    def before_agent(self, state: Any, runtime: Runtime) -> dict[str, Any] | None:
        """Agent 执行前检查沙箱健康状态，故障时重建并热替换。"""
        # 开发模式：没有 manager / backend 时不做真实检查
        if self._sandbox_manager is None and self._sandbox_backend is None:
            self._healthy = True
            return None

        now = time.time()
        # 限频：避免每次调用都检查
        if now - self._last_check < self._check_interval:
            return None
        self._last_check = now

        user_id = get_user_id(runtime, self._user_id)
        tenant_id = get_tenant_id(runtime, self._tenant_id)
        sandbox_key = f"{tenant_id}:{user_id}"

        try:
            if self._ping_sandbox(sandbox_key):
                self._healthy = True
                self._consecutive_failures = 0
                middleware_logger.debug(f"Sandbox health check: OK (user={user_id})")
                return None

            self._consecutive_failures += 1
            middleware_logger.warning(
                f"Sandbox health check FAILED for {sandbox_key} "
                f"({self._consecutive_failures} consecutive)"
            )

            if self._consecutive_failures >= 2 and self._sandbox_manager is not None:
                middleware_logger.info(f"Rebuilding sandbox for {sandbox_key}...")
                new_backend = self._sandbox_manager.rebuild(sandbox_key)
                self._hot_swap(new_backend)
                self._consecutive_failures = 0
                self._healthy = new_backend is not None
        except Exception as e:
            middleware_logger.error(f"Sandbox health check error: {e}")
            self._healthy = False

        return None

    # ============================================================
    # 内部：探测 / 热替换
    # ============================================================

    def _ping_sandbox(self, sandbox_key: str) -> bool:
        """Ping 沙箱，返回是否存活。

        优先使用注入的 backend/proxy（与工具实际使用的实例一致），
        再回退到 SandboxManager 的活跃容器检测。
        """
        backend = self._sandbox_backend
        if backend is not None:
            ping = getattr(backend, "ping", None)
            if callable(ping):
                try:
                    if ping():
                        return True
                except Exception:
                    pass

        if self._sandbox_manager is not None:
            try:
                return bool(self._sandbox_manager.get_active_container(sandbox_key))
            except Exception:
                return False

        return False

    def _hot_swap(self, new_backend):
        """把新的沙箱实例热替换到 proxy（工具持有的稳定句柄）。"""
        if new_backend is None:
            return
        replace = getattr(self._sandbox_backend, "replace_backend", None)
        if callable(replace):
            replace(new_backend)
            middleware_logger.info("Sandbox backend hot-swapped into proxy")
        else:
            # 没有 proxy 时退化为直接更新引用（下次请求生效）
            self._sandbox_backend = new_backend
            middleware_logger.info("Sandbox backend reference updated")
