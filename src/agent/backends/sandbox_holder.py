"""
沙箱请求级持有器（ContextVar）

生产问题：全局单例会让并发请求互相串沙箱。
改造后：每次请求在进入 Agent 前 `set_sandbox()`，工具通过 `get_sandbox()` 读取
**当前请求上下文**里的沙箱；请求结束 `reset_sandbox(token)` 恢复。

保留一个显式 fallback（仅供单测/脚本使用），请求链路禁止依赖它。
"""
from contextvars import ContextVar, Token
from typing import Optional

_active_sandbox: ContextVar[Optional[object]] = ContextVar("active_sandbox", default=None)
_fallback_sandbox: Optional[object] = None


def set_sandbox(sandbox) -> Token:
    """设置当前请求上下文的沙箱，返回用于恢复的 token。"""
    return _active_sandbox.set(sandbox)


def reset_sandbox(token: Token) -> None:
    """恢复上一个上下文的沙箱（请求结束时调用）。"""
    try:
        _active_sandbox.reset(token)
    except Exception:
        pass


def set_fallback_sandbox(sandbox) -> None:
    """显式设置进程级 fallback（仅测试/脚本使用，生产请求不要用）。"""
    global _fallback_sandbox
    _fallback_sandbox = sandbox


def get_sandbox():
    """获取当前请求上下文的沙箱；没有则回退到显式 fallback。"""
    sandbox = _active_sandbox.get()
    return sandbox if sandbox is not None else _fallback_sandbox


def has_sandbox() -> bool:
    sandbox = get_sandbox()
    if sandbox is None:
        return False
    try:
        return bool(sandbox.ping())
    except Exception:
        return False
