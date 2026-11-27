"""
日志工具模块
结构化日志配置，按模块分 logger
"""
import json
import logging
import sys
from datetime import datetime

from .observability import current_tenant_id, current_trace_id, current_user_id


class JSONFormatter(logging.Formatter):
    """JSON 格式日志（自动附加 traceId / tenant / user，便于全链路归因）"""

    def format(self, record):
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "level": record.levelname,
            "module": record.name,
            "message": record.getMessage(),
        }
        trace_id = current_trace_id()
        tenant_id = current_tenant_id()
        user_id = current_user_id()
        if trace_id:
            log_entry["trace_id"] = trace_id
        if tenant_id:
            log_entry["tenant_id"] = tenant_id
        if user_id:
            log_entry["user_id"] = user_id
        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_entry, ensure_ascii=False, default=str)


def get_logger(name: str) -> logging.Logger:
    """获取模块 logger"""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JSONFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


# 预定义模块 logger 预定义 5 个模块 logger，各模块按需导入使用
agent_logger = get_logger("agent")        # Agent 核心逻辑
mcp_logger = get_logger("mcp")            # MCP 工具相关
sandbox_logger = get_logger("sandbox")    # 沙箱操作
web_logger = get_logger("web")            # Web API 层
middleware_logger = get_logger("middleware")  # 中间件
