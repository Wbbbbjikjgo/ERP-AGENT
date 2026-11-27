"""
用户偏好异步抽取 worker。

为什么要异步：
- 偏好抽取不是当前请求的关键路径，放在响应返回后处理，避免增加首响延迟
- 生产可替换为 Redis/MQ + 独立 worker；这里先用进程内 asyncio.Queue 落地

使用：
    ensure_worker(store)        # FastAPI lifespan / AgentLoader 初始化时启动
    enqueue(tenant, user, updates)
"""
from __future__ import annotations

import asyncio
from typing import Any

from ..log_utils import middleware_logger
from ..schema import merge_user_preferences

_queue: "asyncio.Queue[tuple[str, str, dict]] | None" = None
_worker_task: asyncio.Task | None = None
_store = None


async def _worker_loop():
    assert _queue is not None
    while True:
        tenant_id, user_id, updates = await _queue.get()
        try:
            if _store is not None:
                # store 是同步 pymongo 实现，放到线程避免阻塞事件循环
                await asyncio.to_thread(
                    merge_user_preferences, _store, user_id, updates, tenant_id
                )
                middleware_logger.info(
                    f"Async preferences merged: tenant={tenant_id} user={user_id}"
                )
        except Exception as e:
            middleware_logger.warning(f"Async preference merge failed: {e}")
        finally:
            _queue.task_done()


def ensure_worker(store) -> bool:
    """启动后台 worker（幂等）。返回是否已启动。"""
    global _queue, _worker_task, _store
    _store = store
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return False

    if _queue is None:
        _queue = asyncio.Queue(maxsize=1000)
    if _worker_task is None or _worker_task.done():
        _worker_task = loop.create_task(_worker_loop())
        middleware_logger.info("Preference worker started")
    return True


def enqueue(tenant_id: str, user_id: str, updates: dict[str, Any]) -> bool:
    """入队（无 worker 或队列满时返回 False，由调用方回退同步处理）。"""
    if _queue is None or _worker_task is None or _worker_task.done():
        return False
    if not isinstance(updates, dict) or not updates:
        return False
    try:
        _queue.put_nowait((tenant_id or "default", user_id, updates))
        return True
    except asyncio.QueueFull:
        middleware_logger.warning("Preference queue full, falling back to sync merge")
        return False


async def stop_worker() -> None:
    global _worker_task
    if _worker_task is not None and not _worker_task.done():
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
    _worker_task = None
