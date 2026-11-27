"""
用户偏好异步抽取 worker。

- 配置 REDIS_URL 时使用 Redis List 作为队列（多实例共享）
- 未配置时回退进程内 asyncio.Queue
- 抽取/合并在后台执行，不阻塞当前响应
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

from ..config import REDIS_URL
from ..log_utils import middleware_logger
from ..schema import merge_user_preferences

_QUEUE_KEY = "agent:preferences"

_queue: "asyncio.Queue[tuple[str, str, dict]] | None" = None
_worker_task: asyncio.Task | None = None
_store = None
_redis = None
_use_redis = False


async def _merge(tenant_id: str, user_id: str, updates: dict):
    if _store is None:
        return
    await asyncio.to_thread(merge_user_preferences, _store, user_id, updates, tenant_id)
    middleware_logger.info(
        f"Async preferences merged: tenant={tenant_id} user={user_id}"
    )


async def _local_worker_loop():
    assert _queue is not None
    while True:
        tenant_id, user_id, updates = await _queue.get()
        try:
            await _merge(tenant_id, user_id, updates)
        except Exception as e:
            middleware_logger.warning(f"Async preference merge failed: {e}")
        finally:
            _queue.task_done()


async def _redis_worker_loop():
    while True:
        try:
            item = await asyncio.to_thread(_redis.brpop, _QUEUE_KEY, 5)
            if not item:
                continue
            _, raw = item
            payload = json.loads(raw)
            await _merge(
                payload.get("tenant_id", "default"),
                payload.get("user_id", "default_user"),
                payload.get("updates") or {},
            )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            middleware_logger.warning(f"Redis preference worker error: {e}")
            await asyncio.sleep(1)


def ensure_worker(store) -> bool:
    """启动后台 worker（幂等）。返回是否已启动。"""
    global _queue, _worker_task, _store, _redis, _use_redis
    _store = store
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return False

    if REDIS_URL and _redis is None:
        try:
            import redis

            _redis = redis.Redis.from_url(
                REDIS_URL, decode_responses=True, socket_timeout=30, protocol=2
            )
            _redis.ping()
            _use_redis = True
            middleware_logger.info("Preference queue: Redis")
        except Exception as e:
            middleware_logger.warning(f"Redis preference queue unavailable ({e}), using local queue")
            _redis = None
            _use_redis = False

    if _worker_task is None or _worker_task.done():
        if _use_redis:
            _worker_task = loop.create_task(_redis_worker_loop())
        else:
            if _queue is None:
                _queue = asyncio.Queue(maxsize=1000)
            _worker_task = loop.create_task(_local_worker_loop())
        middleware_logger.info("Preference worker started")
    return True


def enqueue(tenant_id: str, user_id: str, updates: dict[str, Any]) -> bool:
    """入队（无 worker 或队列满时返回 False，由调用方回退同步处理）。"""
    if not isinstance(updates, dict) or not updates:
        return False
    if _worker_task is None or _worker_task.done():
        return False

    if _use_redis and _redis is not None:
        try:
            _redis.lpush(
                _QUEUE_KEY,
                json.dumps(
                    {"tenant_id": tenant_id or "default", "user_id": user_id, "updates": updates},
                    ensure_ascii=False,
                ),
            )
            return True
        except Exception as e:
            middleware_logger.warning(f"Redis enqueue failed: {e}")
            return False

    if _queue is None:
        return False
    try:
        _queue.put_nowait((tenant_id or "default", user_id, updates))
        return True
    except asyncio.QueueFull:
        middleware_logger.warning("Preference queue full, falling back to sync merge")
        return False


async def stop_worker() -> None:
    global _worker_task, _redis
    if _worker_task is not None and not _worker_task.done():
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
    _worker_task = None
    if _redis is not None:
        try:
            _redis.close()
        except Exception:
            pass
        _redis = None
