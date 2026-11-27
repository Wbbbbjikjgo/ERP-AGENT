"""
MCP Server 配置模块
ERP 后端地址 + MCP 监听配置
"""
import os
from dotenv import load_dotenv

# 加载项目根目录 .env # 加载项目根目录 .env（MCP Server 独立运行，需要自己加载）
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '..', '.env'))

# Java ERP 后端地址
ERP_BASE_URL = os.getenv("ERP_BASE_URL", "http://47.92.108.163:8081")

# MCP Server 监听配置
MCP_HOST = os.getenv("MCP_HOST", "0.0.0.0")
MCP_PORT = int(os.getenv("MCP_PORT", "9000"))
# 生产推荐 streamable-http；sse 仅用于兼容旧客户端
MCP_TRANSPORT = os.getenv("MCP_TRANSPORT", "sse")
MCP_STREAMABLE_PATH = os.getenv("MCP_STREAMABLE_PATH", "/mcp")
MCP_AUTH_TOKEN = os.getenv("MCP_AUTH_TOKEN", "")

# HTTP 客户端配置
HTTP_TIMEOUT = int(os.getenv("HTTP_TIMEOUT", "30"))
HTTP_MAX_CONNECTIONS = int(os.getenv("HTTP_MAX_CONNECTIONS", "20"))

# 幂等存储（有副作用工具防重复执行）
MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
MONGODB_DB_NAME = os.getenv("MONGODB_DB_NAME", "erp_agent")
IDEMPOTENCY_REQUIRED = os.getenv("IDEMPOTENCY_REQUIRED", "true").lower() in ("1", "true", "yes")
IDEMPOTENCY_TTL_SECONDS = int(os.getenv("IDEMPOTENCY_TTL_SECONDS", "86400"))
