"""
中间件 6: 用户偏好自动提取 + 持久化（按 user_id 隔离，增量合并）

对话结束后从消息/工具调用中提取用户偏好信号 → merge_user_preferences() 更新。
存储结构统一使用 schema.UserPreferences：
    namespace = ("user-preferences", user_id)
    key       = "preferences"
"""
from typing import Any

from langchain.agents.middleware import AgentMiddleware, Runtime

from ..config import ASYNC_PREFERENCE
from ..log_utils import middleware_logger
from ..memory.preference_worker import enqueue
from ..schema import merge_user_preferences
from .runtime_utils import get_tenant_id, get_user_id


class MemoryUpdateMiddleware(AgentMiddleware):
    """
    用户偏好自动更新中间件

    职责：
    - after_agent: 从最近对话/工具调用中提取用户偏好信号
    - 提取维度：preferred_chart_type / preferred_output / preferred_currency /
      preferred_language / recent_suppliers / recent_queries
    - 通过 merge_user_preferences() 按 user_id 增量持久化到 MongoDB（跨会话保留）

    提取规则（关键词匹配，无需额外 LLM 调用）：
    - "以后都用饼图" → preferred_chart_type = "pie"
    - "用表格展示" → preferred_output = "table"
    - 调用 supplier_* 工具 → recent_suppliers 追加查询关键字
    - 每条用户消息 → recent_queries 追加（去重、保留最近 10 条）
    """

    # 图表偏好关键词映射
    CHART_KEYWORDS = {
        "饼图": "pie", "柱状图": "bar", "折线图": "line",
        "散点图": "scatter", "雷达图": "radar", "环形图": "donut",
        "热力图": "heatmap", "面积图": "area",
    }

    OUTPUT_KEYWORDS = {
        "表格": "table", "json": "json", "markdown": "markdown",
        "列表": "list",
    }

    CURRENCY_KEYWORDS = {
        "人民币": "CNY", "元": "CNY", "美元": "USD", "美金": "USD", "欧元": "EUR",
    }

    LANGUAGE_KEYWORDS = {
        "英文": "en", "english": "en", "中文": "zh", "汉语": "zh",
    }

    def __init__(self, store=None, user_id: str = "default_user"):
        self._store = store
        self._user_id = user_id
        self.tools = []

    @property
    def name(self) -> str:
        return "MemoryUpdateMiddleware"

    def after_agent(self, state: Any, runtime: Runtime) -> dict[str, Any] | None:
        """Agent 执行后提取并按 user_id 增量持久化用户偏好。"""
        if self._store is None:
            return None

        messages = state.get("messages", []) if isinstance(state, dict) else []
        if not messages:
            return None

        tenant_id = get_tenant_id(runtime, "default")
        user_id = get_user_id(runtime, self._user_id)
        updates: dict[str, Any] = {}

        # 扫描全部消息，取最近 3 条"真实用户消息"
        # （排除 RubricMiddleware 的 grader 反馈，它不是用户输入）
        user_messages = []
        for msg in reversed(messages):
            if len(user_messages) >= 3:
                break
            if getattr(msg, "type", "") != "human":
                continue
            if self._is_internal_message(msg):
                continue
            user_messages.append(msg)
        user_messages.reverse()

        # 工具调用同样扫描全量消息（含子Agent/MCP调用）
        recent_messages = messages

        recent_queries: list[str] = []
        for msg in user_messages:
            content = getattr(msg, "content", "")
            if not isinstance(content, str) or not content.strip():
                continue

            recent_queries.append(content.strip()[:120])
            self._extract_scalar_preferences(content, updates)

        # 从工具调用中提取最近查询的供应商（比纯文本更精确）
        recent_suppliers = self._extract_recent_suppliers(recent_messages)
        if recent_suppliers:
            updates["recent_suppliers"] = recent_suppliers
        if recent_queries:
            updates["recent_queries"] = recent_queries

        if not updates:
            return None

        try:
            merged = merge_user_preferences(self._store, user_id, updates, tenant_id)
            middleware_logger.info(
                f"User preferences updated for tenant={tenant_id} user={user_id}: "
                f"{ {k: v for k, v in updates.items() if k != 'recent_queries'} } "
                f"(total keys={len(merged.model_dump())})"
            )
        except Exception as e:
            middleware_logger.warning(f"Failed to persist preferences: {e}")

        return None

    # ============================================================
    # 内部：偏好抽取
    # ============================================================

    @staticmethod
    def _is_internal_message(msg: Any) -> bool:
        """判断是否为评审器/框架内部消息（不能当作真实用户输入）。"""
        name = str(getattr(msg, "name", "") or "").lower()
        if "grader" in name or "rubric" in name:
            return True
        content = getattr(msg, "content", "")
        if isinstance(content, str):
            head = content[:200]
            if head.startswith("A grader reviewed your work") or "Grader feedback:" in head:
                return True
        return False

    def _extract_scalar_preferences(self, content: str, updates: dict[str, Any]):
        """从单条用户消息中抽取标量偏好（图表/输出/货币/语言）。"""
        lowered = content.lower()
        explicit = any(kw in content for kw in ("以后", "默认", "总是", "都用", "统一"))

        # 图表类型
        for keyword, chart_type in self.CHART_KEYWORDS.items():
            if keyword in content and explicit:
                updates["preferred_chart_type"] = chart_type

        # 输出格式
        for keyword, output_fmt in self.OUTPUT_KEYWORDS.items():
            if keyword in content and ("用" in content or "格式" in content):
                updates["preferred_output"] = output_fmt

        # 货币单位
        for keyword, currency in self.CURRENCY_KEYWORDS.items():
            if keyword in content and explicit:
                updates["preferred_currency"] = currency

        # 语言
        for keyword, language in self.LANGUAGE_KEYWORDS.items():
            if keyword in lowered and explicit:
                updates["preferred_language"] = language

    @staticmethod
    def _extract_recent_suppliers(messages: list[Any]) -> list[str]:
        """从工具调用中提取最近查询的供应商名称/关键字。"""
        suppliers: list[str] = []
        for msg in messages:
            tool_calls = getattr(msg, "tool_calls", None) or []
            for tool_call in tool_calls:
                name = str(tool_call.get("name", ""))
                if "supplier" not in name.lower():
                    continue
                args = tool_call.get("args") or {}
                if not isinstance(args, dict):
                    continue
                value = args.get("name")
                if isinstance(value, str) and value.strip():
                    suppliers.append(value.strip())
        # 去重并保留顺序
        return list(dict.fromkeys(suppliers))
