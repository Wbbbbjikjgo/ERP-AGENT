"""
租户/用户级令牌桶限流。

- 按 `tenant:user` 维度限流，避免单个用户打爆 LLM/ERP
- 默认 RPM/Burst 来自 config
- 通过 FastAPI 依赖使用：`dependencies=[Depends(rate_limit_dependency)]`
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from fastapi import Depends, HTTPException, status

from ..agent.config import RATE_LIMIT_BURST, RATE_LIMIT_RPM
from .security import Identity, get_identity


@dataclass
class _Bucket:
    tokens: float
    last_refill: float


class TokenBucketLimiter:
    def __init__(self, rpm: int, burst: int):
        self._rate_per_sec = max(1, rpm) / 60.0
        self._capacity = max(1, burst)
        self._buckets: dict[str, _Bucket] = {}
        self._lock = threading.Lock()
        self._last_cleanup = time.time()

    def allow(self, key: str) -> tuple[bool, float]:
        """返回 (是否允许, 建议等待秒数)。"""
        now = time.time()
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = _Bucket(tokens=float(self._capacity), last_refill=now)
                self._buckets[key] = bucket

            elapsed = max(0.0, now - bucket.last_refill)
            bucket.tokens = min(self._capacity, bucket.tokens + elapsed * self._rate_per_sec)
            bucket.last_refill = now

            if bucket.tokens >= 1.0:
                bucket.tokens -= 1.0
                allowed, retry_after = True, 0.0
            else:
                allowed = False
                retry_after = (1.0 - bucket.tokens) / self._rate_per_sec

            # 周期性清理闲置 key，避免内存泄漏
            if now - self._last_cleanup > 300:
                stale = [
                    k for k, b in self._buckets.items()
                    if now - b.last_refill > 600
                ]
                for k in stale:
                    self._buckets.pop(k, None)
                self._last_cleanup = now

            return allowed, retry_after


_limiter = TokenBucketLimiter(RATE_LIMIT_RPM, RATE_LIMIT_BURST)


async def rate_limit_dependency(identity: Identity = Depends(get_identity)) -> Identity:
    allowed, retry_after = _limiter.allow(identity.key)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="请求过于频繁，请稍后重试",
            headers={"Retry-After": str(max(1, int(retry_after)))},
        )
    return identity


def get_limiter() -> TokenBucketLimiter:
    return _limiter
