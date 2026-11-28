"""
FastAPI 应用入口（生产加固版）

- 启动前校验安全配置（生产禁止无鉴权）
- TraceContextMiddleware：traceId / 延迟 / 状态码指标
- CORS 白名单
- /metrics Prometheus、/health、/ready
- lifespan 初始化持久化与异步偏好 worker
"""
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# 确保项目根目录在 path 中
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .api.chat import router as chat_router
from .api.history import router as history_router
from .agent_loader import agent_loader
from .security import Identity, decode_token, log_security_boot_info, validate_security_config
from .web_config import close_mongo_client
from ..agent.config import ALLOWED_ORIGINS, APP_ENV, AUTH_MODE, DEFAULT_TENANT, DEFAULT_USER, METRICS_ENABLED
from ..agent.log_utils import web_logger
from ..agent.observability import TraceContextMiddleware, metrics_response


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    validate_security_config()
    log_security_boot_info()
    web_logger.info("Starting ERP Agent Web Server...")
    await agent_loader.initialize()
    yield
    # Shutdown
    web_logger.info("Shutting down ERP Agent Web Server...")
    try:
        from ..agent.memory.preference_worker import stop_worker
        await stop_worker()
    except Exception:
        pass
    await agent_loader.close()
    await close_mongo_client()


app = FastAPI(
    title="DeepAgent 智能采购助手",
    description="基于 Harness Engineering 架构的摩托车零部件采购智能助手 API",
    version="1.0.0",
    lifespan=lifespan,
)

# Trace / metrics
app.add_middleware(TraceContextMiddleware)

# CORS 白名单（生产不要用 *）
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(chat_router)
app.include_router(history_router)

# 文件下载目录（图表等生成文件）
DOWNLOAD_DIR = Path(__file__).resolve().parent.parent / "download"
DOWNLOAD_DIR.mkdir(exist_ok=True)


@app.get("/api/download/{filename}")
async def download_file(
    filename: str,
    token: str | None = Query(default=None),
    authorization: str | None = Header(default=None),
):
    """提供生成文件的HTTP下载；支持 Authorization 或 ?token=（用于 <img> 内联展示）。"""
    safe_name = Path(filename).name

    if AUTH_MODE == "jwt":
        raw_token = token
        if not raw_token and authorization and authorization.lower().startswith("bearer "):
            raw_token = authorization[7:].strip()
        if not raw_token:
            raise HTTPException(status_code=401, detail="缺少鉴权 token")
        identity = decode_token(raw_token)
    else:
        identity = Identity(tenant_id=DEFAULT_TENANT, user_id=DEFAULT_USER)

    candidates = [
        DOWNLOAD_DIR / identity.tenant_id / identity.user_id / safe_name,
        DOWNLOAD_DIR / safe_name,  # 兼容旧数据
    ]
    file_path = next((p for p in candidates if p.exists() and p.is_file()), None)
    if file_path is None:
        raise HTTPException(status_code=404, detail=f"文件不存在: {safe_name}")

    import mimetypes
    media_type = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    return FileResponse(
        path=str(file_path),
        filename=safe_name,
        media_type=media_type,
    )


@app.get("/")
async def root():
    return {"message": "DeepAgent 智能采购助手 API", "version": "1.0.0"}


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/ready")
async def ready():
    """就绪探针：检查 MongoDB 连接。"""
    try:
        client = agent_loader._mongo_client
        if client is None:
            raise RuntimeError("mongo not initialized")
        client.admin.command("ping")
        return {"status": "ready"}
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"not ready: {e}")
if APP_ENV == "dev":
    @app.post("/api/auth/dev-token")
    async def dev_token(
        tenant_id: str = "default",
        user_id: str = "default_user",
        username: str = "用户",
    ):
        """仅开发环境：签发测试 JWT，方便前端联调生产鉴权模式。"""
        from .security import create_token
        return {
            "token": create_token(tenant_id, user_id, username),
            "token_type": "Bearer",
        }

if METRICS_ENABLED:
    @app.get("/metrics")
    async def metrics():
        return metrics_response()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
