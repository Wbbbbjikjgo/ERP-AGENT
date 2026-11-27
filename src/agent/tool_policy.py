"""
工具权限策略（最小权限 + 执行前拦截）。

- 主 Agent 不应直接持有高危写工具，写操作必须委派给订单子 Agent
- 子 Agent 只能调用 YAML 声明的工具
- 在工具执行前做一次代码级拦截（防御 Prompt 注入绕过）
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from langchain.agents.middleware import AgentMiddleware, Runtime, ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from .log_utils import middleware_logger
from .observability import record_tool_call

# 高危写工具：主 Agent 默认不可直接调用
HIGH_RISK_WRITE_TOOLS: set[str] = {
    "order_create",
    "order_update",
    "order_update_status",
    "supplier_create",
    "supplier_update_status",
    "part_create",
    "inventory_inbound",
    "inventory_outbound",
    "assign_skill",
}


class ToolPolicyMiddleware(AgentMiddleware):
    """在工具执行前按名称做拒绝/允许判断。"""

    def __init__(self, denied_tools: set[str] | None = None, role: str = "main"):
        self._denied = set(denied_tools or ())
        self._role = role
        self.tools = []

    @property
    def name(self) -> str:
        return f"ToolPolicyMiddleware[{self._role}]"

    def _is_denied(self, tool_name: str) -> bool:
        return tool_name in self._denied

    def _blocked_message(self, request: ToolCallRequest, tool_name: str) -> ToolMessage:
        record_tool_call(tool_name, "blocked")
        middleware_logger.warning(
            f"Tool blocked by policy: role={self._role}, tool={tool_name}"
        )
        return ToolMessage(
            content=(
                f"[权限拒绝] 当前角色 `{self._role}` 不允许直接调用工具 `{tool_name}`。"
                f"如需执行该操作，请委派给有权限的子 Agent。"
            ),
            tool_call_id=request.tool_call.get("id", ""),
            status="error",
        )

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        tool_name = str(request.tool_call.get("name", ""))
        if self._is_denied(tool_name):
            return self._blocked_message(request, tool_name)
        return handler(request)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        tool_name = str(request.tool_call.get("name", ""))
        if self._is_denied(tool_name):
            return self._blocked_message(request, tool_name)
        return await handler(request)


def main_denied_tools(all_tool_names: set[str]) -> set[str]:
    """主 Agent 需要拒绝的高危工具（只处理真实存在的工具）。"""
    return set(all_tool_names).intersection(HIGH_RISK_WRITE_TOOLS)


def subagent_denied_tools(all_tool_names: set[str], allowed_names: set[str]) -> set[str]:
    """子 Agent 拒绝所有未在 YAML 中声明的业务工具。"""
    return set(all_tool_names) - set(allowed_names)
