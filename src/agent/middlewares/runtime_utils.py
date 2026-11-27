"""
中间件运行时工具：从 runtime 中稳定读取 configurable 配置。

背景：langgraph 的 `Runtime` 本身不包含 `config`（官方建议用 `get_config()`），
而不同的调用路径/测试桩可能又直接提供了 `runtime.config`。
这里统一兼容三种来源：
1. `runtime.config.configurable`（测试/旧版本）
2. `langgraph.config.get_config().configurable`（正式运行时）
3. `runtime.context`（通过 context_schema 传入的结构）
"""
from typing import Any


def _get_config(runtime: Any) -> dict:
    """获取当前运行的 RunnableConfig（尽力而为）。"""
    config = getattr(runtime, "config", None)
    if isinstance(config, dict):
        return config
    try:
        from langgraph.config import get_config
        cfg = get_config()
        if isinstance(cfg, dict):
            return cfg
    except Exception:
        pass
    return {}


def _get_context_value(runtime: Any, key: str):
    ctx = getattr(runtime, "context", None)
    if isinstance(ctx, dict):
        return ctx.get(key)
    if ctx is not None:
        return getattr(ctx, key, None)
    return None


def get_configurable(runtime: Any, key: str):
    """读取 configurable 中的配置，回退到 runtime.context。"""
    configurable = _get_config(runtime).get("configurable")
    if isinstance(configurable, dict) and key in configurable:
        return configurable.get(key)
    return _get_context_value(runtime, key)


def get_tenant_id(runtime: Any, default: str = "default") -> str:
    """获取当前请求的 tenant_id。"""
    value = get_configurable(runtime, "tenant_id")
    return value if isinstance(value, str) and value else default


def get_user_id(runtime: Any, default: str = "default_user") -> str:
    """获取当前请求的 user_id。"""
    value = get_configurable(runtime, "user_id")
    return value if isinstance(value, str) and value else default


def get_username(runtime: Any, default: str = "用户") -> str:
    """获取当前请求的 username。"""
    value = get_configurable(runtime, "username")
    return value if isinstance(value, str) and value else default


def get_thread_id(runtime: Any, default: str = "default") -> str:
    """获取当前请求的 thread_id。"""
    value = get_configurable(runtime, "thread_id")
    return value if isinstance(value, str) and value else default
