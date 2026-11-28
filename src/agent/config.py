"""
全局配置模块
LLM、Store、Checkpointer、沙箱连接参数
"""
import os
from langchain_openai import ChatOpenAI
from .env_utils import get_env, get_env_int


def _get_env_bool(key: str, default: bool = False) -> bool:
    return str(get_env(key, str(default))).strip().lower() in ("1", "true", "yes", "on")


def _get_env_list(key: str, default: str = "") -> list[str]:
    raw = get_env(key, default) or ""
    return [item.strip() for item in raw.split(",") if item.strip()]


# ============ 运行环境 / 安全 ============
APP_ENV = get_env("APP_ENV", "dev")                 # dev | prod
AUTH_MODE = get_env("AUTH_MODE", "dev")             # dev | jwt
JWT_SECRET = get_env("JWT_SECRET", "dev-insecure-secret-change-me-32chars-min")
JWT_ALGORITHM = "HS256"
JWT_TTL_SECONDS = get_env_int("JWT_TTL_SECONDS", 3600)
DEFAULT_TENANT = get_env("DEFAULT_TENANT", "default")
DEFAULT_USER = get_env("DEFAULT_USER", "default_user")
ALLOWED_ORIGINS = _get_env_list("ALLOWED_ORIGINS", "*")
RATE_LIMIT_RPM = get_env_int("RATE_LIMIT_RPM", 120)
RATE_LIMIT_BURST = get_env_int("RATE_LIMIT_BURST", 30)

# ============ LLM 配置 ============
LLM_MODEL = get_env("LLM_MODEL", "qwen-plus")
# 支持通过 .env 切换任意 OpenAI 兼容网关（DeepSeek / DashScope / MaaS 等）
LLM_BASE_URL = get_env("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
# 优先使用通用 LLM_API_KEY；兼容旧的 DASHSCOPE_API_KEY
LLM_API_KEY = get_env("LLM_API_KEY") or get_env("DASHSCOPE_API_KEY", "")
LLM_TEMPERATURE = 0.1
LLM_MAX_TOKENS = get_env_int("LLM_MAX_TOKENS", 4096)
LLM_TIMEOUT = get_env_int("LLM_TIMEOUT", 60)
LLM_MAX_RETRIES = get_env_int("LLM_MAX_RETRIES", 2)
LLM_FALLBACK_MODEL = get_env("LLM_FALLBACK_MODEL", "")
LLM_FALLBACK_BASE_URL = get_env("LLM_FALLBACK_BASE_URL", "")
LLM_FALLBACK_API_KEY = get_env("LLM_FALLBACK_API_KEY", "")
LLM_INPUT_PRICE_PER_1K = float(get_env("LLM_INPUT_PRICE_PER_1K", "0"))
# 主模型是否开启联网搜索（qwen-plus 等模型支持）
LLM_ENABLE_SEARCH = _get_env_bool("LLM_ENABLE_SEARCH", False)

# ============ 联网搜索（web_search 工具） ============
# 可独立于主 LLM 配置；默认复用 DashScope/MaaS 网关
SEARCH_BASE_URL = get_env("SEARCH_BASE_URL", "")
SEARCH_API_KEY = get_env("SEARCH_API_KEY", "")
SEARCH_MODEL = get_env("SEARCH_MODEL", "qwen-plus")
SEARCH_ENABLE = _get_env_bool("SEARCH_ENABLE", True)
LLM_OUTPUT_PRICE_PER_1K = float(get_env("LLM_OUTPUT_PRICE_PER_1K", "0"))


def _build_chat_model(model: str, base_url: str, api_key: str) -> ChatOpenAI:
    extra_body = {"enable_search": True} if LLM_ENABLE_SEARCH else None
    return ChatOpenAI(
        model=model,
        base_url=base_url,
        api_key=api_key,
        temperature=LLM_TEMPERATURE,
        max_tokens=LLM_MAX_TOKENS,
        timeout=LLM_TIMEOUT,
        max_retries=LLM_MAX_RETRIES,
        extra_body=extra_body,
    )


def get_llm() -> ChatOpenAI:
    """获取主 LLM 实例（OpenAI 兼容接口，带超时与 SDK 重试）。"""
    return _build_chat_model(LLM_MODEL, LLM_BASE_URL, LLM_API_KEY)


def get_fallback_llm() -> ChatOpenAI | None:
    """获取备用 LLM（未配置时返回 None）。"""
    if not LLM_FALLBACK_MODEL:
        return None
    return _build_chat_model(
        LLM_FALLBACK_MODEL,
        LLM_FALLBACK_BASE_URL or LLM_BASE_URL,
        LLM_FALLBACK_API_KEY or LLM_API_KEY,
    )


# ============ MongoDB 配置 ============
MONGODB_URI = get_env("MONGODB_URI", "mongodb://localhost:27017")
MONGODB_DB_NAME = get_env("MONGODB_DB_NAME", "erp_agent")

# ============ MCP Server 配置 ============
MCP_SERVER_URL = get_env("MCP_SERVER_URL", "http://localhost:9000")
MCP_TRANSPORT = get_env("MCP_TRANSPORT", "sse")          # sse | streamable-http
MCP_STREAMABLE_PATH = get_env("MCP_STREAMABLE_PATH", "/mcp")
MCP_SSE_URL = f"{MCP_SERVER_URL}/sse"
MCP_STREAMABLE_URL = f"{MCP_SERVER_URL}{MCP_STREAMABLE_PATH}"
MCP_AUTH_TOKEN = get_env("MCP_AUTH_TOKEN", "")
MCP_TIMEOUT = get_env_int("MCP_TIMEOUT", 30)

# ============ 沙箱配置 ============
SANDBOX_IMAGE = get_env("SANDBOX_IMAGE", "python:3.11-slim")#Docker 镜像名称，具体是 Python 3.11 的 slim（精简）版本
SANDBOX_WORK_DIR = "/workspace"
SANDBOX_SKILLS_DIR = "/skills"
SANDBOX_MEMORIES_DIR = "/memories"
# existing: 复用外部已创建的容器（开发/单机）；managed: 每用户独立容器（生产推荐）
SANDBOX_MODE = get_env("SANDBOX_MODE", "existing")
SANDBOX_SHARED = _get_env_bool("SANDBOX_SHARED", True)
SANDBOX_READ_ONLY = _get_env_bool("SANDBOX_READ_ONLY", True)
SANDBOX_IDLE_TIMEOUT_MIN = get_env_int("SANDBOX_IDLE_TIMEOUT_MIN", 30)
SANDBOX_WARM_POOL_SIZE = get_env_int("SANDBOX_WARM_POOL_SIZE", 2)
SANDBOX_NETWORK_MODE = get_env("SANDBOX_NETWORK_MODE", "none")
SANDBOX_PREWARM = _get_env_bool("SANDBOX_PREWARM", False)
SANDBOX_RUNTIME = get_env("SANDBOX_RUNTIME", "")

# ============ Store 命名空间 ============
SKILLS_STORE_NAMESPACE = ("persisted-skills",)
PREFERENCES_STORE_NAMESPACE = ("user-preferences",)

# ============ Agent 配置 ============
MAX_MODEL_CALLS = get_env_int("MAX_MODEL_CALLS", 50)
MAX_TOOL_CALLS = get_env_int("MAX_TOOL_CALLS", 30)
SUMMARIZATION_THRESHOLD = 0.85  # 85% 上下文窗口时触发摘要
MAX_AGENTS_CACHE = get_env_int("MAX_AGENTS_CACHE", 32)

# ============ 可观测 / 异步 ============
METRICS_ENABLED = _get_env_bool("METRICS_ENABLED", True)
ASYNC_PREFERENCE = _get_env_bool("ASYNC_PREFERENCE", True)
IDEMPOTENCY_REQUIRED = _get_env_bool("IDEMPOTENCY_REQUIRED", True)
# Redis 异步队列/分布式限流（生产推荐；为空时回退进程内实现）
REDIS_URL = get_env("REDIS_URL", "")

# ============ 中断配置 ============
INTERRUPT_ON_TOOLS = {
    "order_create": {"allowed_decisions": ["approve", "reject"]},
    "order_update": {"allowed_decisions": ["approve", "reject"]},
}
