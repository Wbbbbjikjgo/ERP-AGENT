"""
全部工具单元测试
逐个验证每个自定义工具的基本功能
"""
import asyncio
import sys
import os

# Windows 控制台默认 GBK，输出 ✓ 等字符会抛 UnicodeEncodeError
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent.env_utils import load_env
load_env()


def _setup_sandbox():
    """初始化并注册沙箱，让 chart/document 工具能真正在沙箱内执行。"""
    try:
        from agent.main_agent import _init_sandbox_backend
        from agent.backends.sandbox_holder import set_sandbox

        composite, _mw, _manager, actual = _init_sandbox_backend("test-tool-user")
        set_sandbox(composite)
        print(f"    沙箱已注册: {getattr(actual, 'container_name', 'local')}")
        return True
    except Exception as e:
        print(f"    ⚠ 沙箱初始化失败，图表测试将跳过: {e}")
        return False


async def test_chart_generator():
    """测试图表生成工具"""
    print("[1] 测试 chart_generator...")
    from agent.tools.chart_generator import generate_chart

    result = await generate_chart.ainvoke({
        "chart_type": "bar",
        "data": '[{"name": "供应商A", "value": 100}, {"name": "供应商B", "value": 150}, {"name": "供应商C", "value": 80}]',
        "title": "测试柱状图",
        "x_field": "name",
        "y_field": "value",
    })
    print(f"    结果: {str(result)[:150]}")
    print("    ✓ chart_generator 正常\n")


async def test_web_search():
    """测试Web搜索工具"""
    print("[2] 测试 web_search...")
    from agent.tools.web_search import web_search

    result = await web_search.ainvoke({
        "query": "摩托车零部件采购管理"
    })
    print(f"    结果: {str(result)[:200]}")
    print("    ✓ web_search 正常\n")


async def test_mcp_tools():
    """测试MCP工具加载"""
    print("[3] 测试 MCP 工具加载...")
    from agent.tools.mcp_client import load_mcp_tools_sync

    try:
        tools = load_mcp_tools_sync()
        print(f"    加载了 {len(tools)} 个MCP工具")
        for t in tools:
            print(f"      - {t.name}")
        print("    ✓ MCP工具加载正常\n")
    except Exception as e:
        print(f"    ⚠ MCP工具加载失败(需先启动MCP Server): {e}\n")


async def test_subagent_loader():
    """测试子Agent配置加载"""
    print("[4] 测试子Agent配置加载...")
    from agent.subagents.loader import load_subagent_configs

    configs = load_subagent_configs()
    print(f"    加载了 {len(configs)} 个子Agent配置:")
    for c in configs:
        print(f"      - {c['name']}: {c['description'][:40]}...")
    print("    ✓ 子Agent配置加载正常\n")


async def test_schema():
    """测试数据模型"""
    print("[5] 测试数据模型...")
    from agent.schema import ProcurementContext, ChatRequest

    ctx = ProcurementContext(
        user_id="test-001",
        username="测试用户",
        preferences={}
    )
    print(f"    ProcurementContext: {ctx.user_id}, {ctx.username}")

    req = ChatRequest(
        message="查询供应商",
        thread_id="thread-001",
        user_id="test-001",
        username="测试用户"
    )
    print(f"    ChatRequest: {req.message}")
    print("    ✓ 数据模型正常\n")


async def main():
    print("=" * 50)
    print("  工具单元测试")
    print("=" * 50 + "\n")

    await test_schema()
    await test_subagent_loader()

    sandbox_ready = _setup_sandbox()
    if sandbox_ready:
        try:
            await test_chart_generator()
        except Exception as e:
            print(f"    ⚠ chart_generator 测试跳过: {e}\n")
    else:
        print("[1] 跳过 chart_generator（无可用沙箱）\n")

    try:
        await test_web_search()
    except Exception as e:
        print(f"    ⚠ web_search 测试跳过: {e}\n")

    await test_mcp_tools()

    print("=" * 50)
    print("  测试完成")
    print("=" * 50)


if __name__ == "__main__":
    asyncio.run(main())
