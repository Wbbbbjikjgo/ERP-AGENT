"""
数据模型定义
ProcurementContext、UserPreferences、ChatRequest 等 Pydantic 模型
定义整个项目中流转的数据结构。这是类型安全的保障——所有请求、响应、上下文都通过这些模型约束。
"""
from typing import Optional, List, Literal
from pydantic import BaseModel, Field, ConfigDict, model_validator
from datetime import datetime
from enum import Enum


class UserPreferences(BaseModel):
    """用户偏好模型

    这是用户偏好的**唯一规范结构**：
    - 加载：`load_user_preferences(store, user_id)`
    - 增量合并：`merge_user_preferences(store, user_id, updates)`
    - 注入提示词：`preferences_to_prompt(prefs)`
    每个用户独立存储于 namespace = ("user-preferences", user_id)，key = "preferences"。
    """
    #Field 是 Pydantic 库中的一个函数，用于为数据模型的字段添加元数据（额外的描述信息）和验证规则。 例如default  description 还有min_length max_length等等
    preferred_output: str = Field(default="markdown", description="首选输出格式: markdown/table/json")
    preferred_chart_type: str = Field(default="bar", description="首选图表类型: bar/line/pie/scatter等")
    preferred_currency: str = Field(default="CNY", description="首选货币单位")
    preferred_language: str = Field(default="zh", description="首选语言: zh/en")
    recent_suppliers: List[str] = Field(default_factory=list, description="最近查询的供应商")
    recent_queries: List[str] = Field(default_factory=list, description="最近的查询记录")

    @classmethod
    def from_dict(cls, data: dict | None) -> "UserPreferences":
        """从 store 中读出的 dict 构造（忽略未知字段，保证向后兼容）。"""
        if not isinstance(data, dict):
            return cls()
        allowed = {k: v for k, v in data.items() if k in cls.model_fields}
        return cls(**allowed)


class ProcurementContext(BaseModel):
    """采购上下文 - 每次请求注入到 Agent state"""
    tenant_id: str = Field(default="default", description="租户ID")
    user_id: str = Field(default="default_user", description="用户ID")
    username: str = Field(default="用户", description="用户名")
    preferences: dict = Field(default_factory=dict, description="用户偏好字典")
    session_start: str = Field(default_factory=lambda: datetime.now().isoformat())


class ChatRequest(BaseModel):
    """聊天请求模型"""
    message: str = Field(..., description="用户消息内容")
    thread_id: str = Field(default=None, description="会话线程ID，为空则创建新会话")
    user_id: str = Field(default="default_user", description="用户ID")
    username: str = Field(default="用户", description="用户名")


class ResumeRequest(BaseModel):
    """中断恢复请求模型

    兼容两种字段名：后端内部使用 `resume`，前端历史上发送 `resume_data`。
    """
    resume: Optional[dict] = Field(default=None, description="恢复数据，格式取决于中断类型")
    resume_data: Optional[dict] = Field(default=None, description="恢复数据（前端字段名，兼容）")
    user_id: Optional[str] = Field(default=None, description="用户ID（未传则从会话记录恢复）")
    username: Optional[str] = Field(default=None, description="用户名（未传则从会话记录恢复）")

    @model_validator(mode="after")
    def _normalize_resume(self) -> "ResumeRequest":
        if self.resume is None and self.resume_data is not None:
            self.resume = self.resume_data
        if self.resume is None:
            raise ValueError("resume 或 resume_data 至少提供一个")
        return self


class SSEEvent(BaseModel):
    """SSE 事件模型"""
    event: str = Field(..., description="事件类型: token/tool_start/tool_args/tool_result/tool_end/interrupt/done")
    data: dict = Field(default_factory=dict, description="事件数据")


class ConversationRecord(BaseModel):
    """会话记录"""
    tenant_id: str = "default"
    thread_id: str
    user_id: str
    username: str = "用户"
    title: str = "新对话"
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now().isoformat())


class DisplayMessage(BaseModel):
    """前端展示消息（与前端 ChatMessage 结构对齐，落库前用于校验/归一化）"""
    id: Optional[str] = Field(default=None, description="消息ID")
    role: str = Field(..., description="角色: user/assistant/tool")
    content: str = Field(default="", description="消息内容")
    toolCalls: Optional[List[dict]] = Field(default=None, description="工具调用信息")
    source: Optional[str] = Field(default=None, description="来源: main/analyst/order")
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())
    # 允许前端新增字段透传（例如未来的 attachments），避免落库时丢失
    model_config = ConfigDict(extra="allow")


# ============================================================
# Harness 架构结构化状态模型（Planning → Executing → Review → Result）
# 用于替代 prompt 软约束：阶段、计划、评审结果都是可校验的强类型数据
# ============================================================

class Phase(str, Enum):
    """Harness 工作流阶段（图状态机，非文本猜测）"""
    thinking = "thinking"      # 思考中（初始态）
    planning = "planning"      # Planning：生成任务规划
    executing = "executing"    # Executing：调用工具/子Agent执行
    reviewing = "reviewing"    # Review：评审器校验结果
    result = "result"          # Result：结构化输出最终结果


class PlanStep(BaseModel):
    """规划中的单个步骤（对应 TodoListMiddleware 的 todo 项，但增加 result 回填）"""
    id: str = Field(..., description="步骤唯一标识")
    content: str = Field(..., description="步骤描述")
    status: Literal["pending", "in_progress", "completed"] = Field(
        default="pending", description="步骤状态"
    )
    result: Optional[str] = Field(default=None, description="步骤执行结果摘要")


class Plan(BaseModel):
    """Harness Planning 阶段的产物：结构化任务规划"""
    steps: List[PlanStep] = Field(default_factory=list, description="规划步骤列表")
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    current_step: Optional[str] = Field(default=None, description="当前执行中的步骤 id")


class ReviewResult(BaseModel):
    """Harness Review 阶段的产物：评审器对执行结果的判定

    由 RubricMiddleware 的 grader 子Agent 产出，结构化而非 LLM 自述文本。
    """
    verdict: Literal[
        "satisfied", "needs_revision", "failed",
        "max_iterations_reached", "grader_error",
    ] = Field(..., description="评审判定")
    explanation: str = Field(default="", description="评审结论说明")
    criteria: List[dict] = Field(default_factory=list, description="逐条评审标准判定")
    iteration: int = Field(default=0, description="评审迭代次数")


# ============================================================
# 用户偏好：Store 读写辅助（tenant + user 隔离，增量合并）
# ============================================================

def _preferences_namespace(tenant_id: str, user_id: str) -> tuple[str, ...]:
    """用户偏好的 store namespace：("user-preferences", tenant_id, user_id)。"""
    from .config import PREFERENCES_STORE_NAMESPACE
    return tuple(PREFERENCES_STORE_NAMESPACE) + (tenant_id or "default", user_id)


def _legacy_preferences_namespace(user_id: str) -> tuple[str, ...]:
    """旧版 namespace，仅用于默认租户的兼容读取。"""
    from .config import PREFERENCES_STORE_NAMESPACE
    return tuple(PREFERENCES_STORE_NAMESPACE) + (user_id,)


def load_user_preferences(
    store,
    user_id: str = "default_user",
    tenant_id: str = "default",
) -> UserPreferences:
    """从 Store 加载指定租户/用户的偏好（store 不可用时返回默认偏好）。"""
    if store is None:
        return UserPreferences()
    try:
        item = store.get(_preferences_namespace(tenant_id, user_id), "preferences")
        # 兼容旧数据：默认租户回退读取旧 namespace
        if item is None and (tenant_id or "default") == "default":
            item = store.get(_legacy_preferences_namespace(user_id), "preferences")
        if item is None:
            return UserPreferences()
        value = getattr(item, "value", item)
        return UserPreferences.from_dict(value if isinstance(value, dict) else None)
    except Exception:
        return UserPreferences()


def save_user_preferences(
    store,
    user_id: str,
    preferences: UserPreferences,
    tenant_id: str = "default",
) -> bool:
    """将完整偏好写回 Store（按租户+用户隔离）。返回是否写入成功。"""
    if store is None or not isinstance(preferences, UserPreferences):
        return False
    try:
        store.put(
            _preferences_namespace(tenant_id, user_id),
            "preferences",
            preferences.model_dump(),
        )
        return True
    except Exception:
        return False


def merge_user_preferences(
    store,
    user_id: str,
    updates: dict | None,
    tenant_id: str = "default",
) -> UserPreferences:
    """增量合并用户偏好并持久化（按租户+用户隔离）。

    - 标量偏好（图表类型/输出格式/货币/语言）：直接覆盖
    - 列表偏好（recent_suppliers / recent_queries）：去重追加，仅保留最近 10 条
    - 仅写入发生变化的字段，避免无意义覆盖
    """
    current = load_user_preferences(store, user_id, tenant_id)
    if not isinstance(updates, dict) or not updates:
        return current

    data = current.model_dump()
    for key, value in updates.items():
        if key not in data or value is None:
            continue
        if key in ("recent_suppliers", "recent_queries") and isinstance(value, list):
            merged = list(data.get(key) or [])
            for item in value:
                if item and item not in merged:
                    merged.append(item)
            data[key] = merged[-10:]
        else:
            data[key] = value

    merged_prefs = UserPreferences(**data)
    if merged_prefs.model_dump() != current.model_dump():
        save_user_preferences(store, user_id, merged_prefs, tenant_id)
    return merged_prefs


def preferences_to_prompt(preferences: UserPreferences | dict | None) -> str:
    """将用户偏好渲染为可注入 system prompt 的中文文本块。"""
    if isinstance(preferences, UserPreferences):
        prefs = preferences
    else:
        prefs = UserPreferences.from_dict(
            preferences if isinstance(preferences, dict) else None
        )

    lines = [
        f"- 首选输出格式: {prefs.preferred_output}",
        f"- 首选图表类型: {prefs.preferred_chart_type}",
        f"- 首选货币单位: {prefs.preferred_currency}",
        f"- 首选语言: {prefs.preferred_language}",
    ]
    if prefs.recent_suppliers:
        lines.append(f"- 最近查询供应商: {', '.join(prefs.recent_suppliers[-5:])}")
    if prefs.recent_queries:
        lines.append(f"- 最近查询: {' | '.join(prefs.recent_queries[-3:])}")
    return "\n".join(lines)
