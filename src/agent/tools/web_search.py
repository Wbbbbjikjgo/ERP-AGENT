"""
Web 搜索工具
使用支持 enable_search 的 OpenAI 兼容网关（DashScope / MaaS）实现联网搜索。

配置优先使用：
- SEARCH_BASE_URL / SEARCH_API_KEY / SEARCH_MODEL / SEARCH_ENABLE
未配置时，仅在主 LLM 网关本身支持搜索（DashScope/MaaS）时回退复用 LLM_*。
"""
import httpx
from langchain_core.tools import tool

from ..config import (
    LLM_API_KEY,
    LLM_BASE_URL,
    SEARCH_API_KEY,
    SEARCH_BASE_URL,
    SEARCH_ENABLE,
    SEARCH_MODEL,
)
from ..env_utils import get_env
from ..log_utils import agent_logger


def _search_config() -> tuple[str, str, str]:
    base = (SEARCH_BASE_URL or "").strip()
    key = (SEARCH_API_KEY or "").strip() or get_env("DASHSCOPE_API_KEY", "")

    # 未单独配置时，只有主网关是 DashScope/MaaS 才复用
    if not base:
        lower = (LLM_BASE_URL or "").lower()
        if "dashscope" in lower or "maas" in lower or "aliyuncs" in lower:
            base = LLM_BASE_URL
            key = key or LLM_API_KEY
    return base, key, SEARCH_MODEL


@tool
def web_search(query: str) -> str:
    """搜索互联网获取实时信息。

    Args:
        query: 搜索查询内容，例如"摩托车火花塞市场价格趋势 2026"

    Returns:
        搜索结果摘要文本.
    """
    base, api_key, model = _search_config()
    if not base or not api_key:
        return (
            "错误: 未配置联网搜索能力。请设置 SEARCH_BASE_URL / SEARCH_API_KEY / "
            "SEARCH_MODEL（需要支持 enable_search 的 OpenAI 兼容网关）。"
        )

    url = f"{base.rstrip('/')}/chat/completions"
    payload = {
        "model": model or "qwen-plus",
        "messages": [
            {
                "role": "system",
                "content": (
                    "你是一个搜索助手。请根据用户的查询，提供准确、有用的信息摘要。"
                    "如果无法确定信息，请明确说明。回复使用中文。"
                ),
            },
            {"role": "user", "content": f"请搜索并总结以下信息：{query}"},
        ],
        "enable_search": bool(SEARCH_ENABLE),
        "temperature": 0.3,
        "max_tokens": 2000,
    }

    try:
        response = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=60,
        )
        if response.status_code == 200:
            result = response.json()
            content = result["choices"][0]["message"]["content"]
            agent_logger.info(f"Web search completed for: {query[:50]}")
            return content

        try:
            error = response.json().get("error", {}).get("message", str(response.status_code))
        except Exception:
            error = (response.text or str(response.status_code))[:300]
        return f"搜索失败: {error}"

    except httpx.TimeoutException:
        return "搜索超时，请稍后重试"
    except Exception as e:
        agent_logger.error(f"Web search error: {e}")
        return f"搜索异常: {str(e)}"
