"""
子Agent中间件工厂（Harness 架构 — 完整中间件栈）

为 analyst / order 子Agent 提供专用中间件配置。
每个子Agent都有完整的中间件栈，而非仅一个 demo 中间件。

中间件栈（子Agent版）：
1. ContextInjectionMiddleware      — 子Agent专用上下文注入（按 user_id 加载偏好）
2. SkillsSyncMiddleware            — 技能文件同步（子Agent执行代码时需要）
3. ToolsSummarizationMiddleware    — 上下文长度监控（采购领域定制）
4. SandboxCircuitBreakerMiddleware — 沙箱熔断器（防止子Agent陷入无限重试）

与主Agent中间件栈的关系：
- 主Agent：7个自定义中间件 + 框架内置
- 子Agent：4个精选中间件 + 框架内置（含自动摘要 SummarizationMiddleware）
"""
from pathlib import Path

from .middlewares.context_injection import create_context_middleware
from .middlewares.skills_sync import SkillsSyncMiddleware
from .middlewares.sandbox_breaker import SandboxCircuitBreakerMiddleware
from .middlewares.tools_summarization import ToolsSummarizationMiddleware
from .schema import ProcurementContext


# 技能目录
SKILLS_DIR = Path(__file__).parent.parent / "skills"


def _build_common_middlewares(
    user_context: ProcurementContext | None,
    store=None,
    sandbox_backend=None,
) -> list:
    """构建子Agent通用中间件栈（主/子 Agent 共享同一套能力）。

    Args:
        user_context: 用户上下文（含 user_id / username）
        store: LangGraph Store（用于按用户加载偏好）
        sandbox_backend: 沙箱实例/代理（不传则子Agent无法把技能脚本同步到沙箱）
    """
    context = user_context or ProcurementContext()

    return [
        # 1. 上下文注入（按 user_id 加载偏好，并在模型调用前注入 system message）
        create_context_middleware(user_context=context, store=store),

        # 2. 技能同步（子Agent执行代码时需要沙箱中的 skills/ 脚本）
        SkillsSyncMiddleware(skills_dir=SKILLS_DIR, sandbox_backend=sandbox_backend),

        # 3. 摘要监控（采购领域定制；自动压缩由框架内置 SummarizationMiddleware 负责）
        ToolsSummarizationMiddleware(),

        # 4. 沙箱熔断器（连续失败时降级，避免子Agent无限重试）
        SandboxCircuitBreakerMiddleware(failure_threshold=3, recovery_timeout=60),
    ]


def get_analyst_middleware(
    user_context: ProcurementContext | None = None,
    store=None,
    sandbox_backend=None,
) -> list:
    """获取采购分析子Agent的中间件列表。"""
    return _build_common_middlewares(user_context, store, sandbox_backend)


def get_order_middleware(
    user_context: ProcurementContext | None = None,
    store=None,
    sandbox_backend=None,
) -> list:
    """获取采购订单子Agent的中间件列表。"""
    return _build_common_middlewares(user_context, store, sandbox_backend)


def get_all_subagent_middlewares(
    user_context: ProcurementContext | None = None,
    store=None,
    sandbox_backend=None,
) -> dict:
    """
    获取所有子Agent的中间件配置（main_agent 创建子Agent时统一挂载）

    Returns:
        {subagent_name: [middleware_list]}
    """
    return {
        "procurement-analyst": get_analyst_middleware(user_context, store, sandbox_backend),
        "procurement-order": get_order_middleware(user_context, store, sandbox_backend),
    }
