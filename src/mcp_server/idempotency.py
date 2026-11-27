"""
有副作用工具的幂等执行。

原理：由 Harness/工具层根据「工具名 + 规范化参数」生成幂等键，执行前查表：
- 未执行过 → 标记 in_progress 并真正执行
- 已完成 → 直接返回缓存结果（防重复下单/重复扣款）
- in_progress → 拒绝并发重复执行
- failed → 允许重试

存储：MongoDB `tool_idempotency`（TTL 自动过期）。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

from .server_config import (
    IDEMPOTENCY_REQUIRED,
    IDEMPOTENCY_TTL_SECONDS,
    MONGODB_DB_NAME,
    MONGODB_URI,
)
from ..agent.log_utils import mcp_logger


def compute_key(tool_name: str, payload: Any) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(f"{tool_name}:{canonical}".encode("utf-8")).hexdigest()


class IdempotencyStore:
    def __init__(self):
        self._collection = None
        try:
            client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=3000)
            db = client[MONGODB_DB_NAME]
            self._collection = db["tool_idempotency"]
            self._collection.create_index("created_at", expireAfterSeconds=IDEMPOTENCY_TTL_SECONDS)
            mcp_logger.info("Idempotency store ready")
        except Exception as e:
            mcp_logger.warning(f"Idempotency store unavailable: {e}")
            self._collection = None

    def begin(self, key: str) -> tuple[str, Any]:
        """返回 (状态, 缓存结果)。状态: new | completed | in_progress | retry | disabled。"""
        if self._collection is None:
            if IDEMPOTENCY_REQUIRED:
                raise RuntimeError("幂等存储不可用，拒绝执行有副作用的写操作")
            return "disabled", None

        now = datetime.now(timezone.utc)
        try:
            self._collection.insert_one(
                {
                    "_id": key,
                    "status": "in_progress",
                    "created_at": now,
                    "updated_at": now,
                }
            )
            return "new", None
        except DuplicateKeyError:
            doc = self._collection.find_one({"_id": key})
            if not doc:
                return "retry", None
            status = doc.get("status")
            if status == "completed":
                return "completed", doc.get("result")
            if status == "failed":
                self._collection.update_one(
                    {"_id": key}, {"$set": {"status": "in_progress", "updated_at": now}}
                )
                return "retry", None
            return "in_progress", None
        except Exception as e:
            mcp_logger.error(f"Idempotency begin error: {e}")
            if IDEMPOTENCY_REQUIRED:
                raise
            return "disabled", None

    def finish(self, key: str, result: Any):
        if self._collection is None:
            return
        try:
            self._collection.update_one(
                {"_id": key},
                {
                    "$set": {
                        "status": "completed",
                        "result": result,
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
            )
        except Exception as e:
            mcp_logger.warning(f"Idempotency finish error: {e}")

    def fail(self, key: str, error: str):
        if self._collection is None:
            return
        try:
            self._collection.update_one(
                {"_id": key},
                {
                    "$set": {
                        "status": "failed",
                        "error": error,
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
            )
        except Exception as e:
            mcp_logger.warning(f"Idempotency fail error: {e}")


idempotency_store = IdempotencyStore()


def run_idempotent(tool_name: str, payload: Any, fn):
    """执行 fn()，并用幂等表保证同一 payload 只执行一次。"""
    key = compute_key(tool_name, payload)
    status, cached = idempotency_store.begin(key)

    if status == "completed":
        mcp_logger.info(f"Idempotent replay: {tool_name} key={key[:12]}")
        return cached
    if status == "in_progress":
        return json.dumps(
            {"code": 409, "message": "同一操作正在执行中，请勿重复提交"},
            ensure_ascii=False,
        )

    try:
        result = fn()
    except Exception as e:
        idempotency_store.fail(key, str(e))
        raise

    idempotency_store.finish(key, result)
    return result


async def arun_idempotent(tool_name: str, payload: Any, fn):
    """异步版本：fn 返回 awaitable。"""
    key = compute_key(tool_name, payload)
    status, cached = idempotency_store.begin(key)

    if status == "completed":
        mcp_logger.info(f"Idempotent replay: {tool_name} key={key[:12]}")
        return cached
    if status == "in_progress":
        return json.dumps(
            {"code": 409, "message": "同一操作正在执行中，请勿重复提交"},
            ensure_ascii=False,
        )

    try:
        result = await fn()
    except Exception as e:
        idempotency_store.fail(key, str(e))
        raise

    idempotency_store.finish(key, result)
    return result
