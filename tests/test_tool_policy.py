import asyncio
from types import SimpleNamespace

from src.agent.tool_policy import ToolPolicyMiddleware, main_denied_tools


def _request(name):
    return SimpleNamespace(tool_call={"name": name, "id": "call-1"})


def test_main_denied_tools():
    denied = main_denied_tools({"order_create", "order_page", "supplier_query"})
    assert "order_create" in denied
    assert "order_page" not in denied


def test_blocked_tool_returns_error_message():
    mw = ToolPolicyMiddleware(denied_tools={"order_create"}, role="main")
    called = False

    async def handler(req):
        nonlocal called
        called = True
        return "ok"

    result = asyncio.run(mw.awrap_tool_call(_request("order_create"), handler))
    assert called is False
    assert result.status == "error"
    assert "权限拒绝" in result.content


def test_allowed_tool_passes_through():
    mw = ToolPolicyMiddleware(denied_tools={"order_create"}, role="main")

    async def handler(req):
        return "ok"

    result = asyncio.run(mw.awrap_tool_call(_request("supplier_query"), handler))
    assert result == "ok"
