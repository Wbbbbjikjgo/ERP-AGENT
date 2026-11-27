"""
租户/用户级令牌桶限流。

- 按 `tenant:user` 维度限流
- 有 REDIS_URL 时使用 Redis 令牌桶（多实例共享），否则回退进程内限流
- Redis 故障时自动降级本地限流，保证可用性
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from fastapi import Depends, HTTPException, status

from ..agent.config import RATE_LIMIT_BURST, RATE_LIMIT_RPM, REDIS_URL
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

            if now - self._last_cleanup > 300:
                stale = [k for k, b in self._buckets.items() if now - b.last_refill > 600]
                for k in stale:
                    self._buckets.pop(k, None)
                self._last_cleanup = now

            return allowed, retry_after


class RedisTokenBucketLimiter:
    """Redis 版令牌桶（Lua 原子执行，多实例共享）。"""

    _LUA = """
local key = KEYS[1]
local rate = tonumber(ARGV[1])
local cap = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local data = redis.call('HMGET', key, 'tokens', 'ts')
local tokens = tonumber(data[1])
local ts = tonumber(data[2])
if tokens == nil then tokens = cap end
if ts == nil then ts = now end
tokens = math.min(cap, tokens + math.max(0, now - ts) * rate)
local allowed = 0
if tokens >= 1 then
  tokens = tokens - 1
  allowed = 1
end
redis.call('HMSET', key, 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', key, 120)
return allowed
"""

    def __init__(self, url: str, rpm: int, burst: int):
        import redis  # 延迟导入；未安装时上层回退本地限流

        self._client = redis.Redis.from_url(
            url, decode_responses=True, socket_timeout=1, protocol=2
        )
        self._rate_per_sec = max(1, rpm) / 60.0
        self._capacity = max(1, burst)
        self._script = self._client.register_script(self._LUA)

    def allow(self, key: str) -> tuple[bool, float]:
        allowed = self._script(
            keys=[f"agent:rate:{key}"],
            args=[self._rate_per_sec, self._capacity, time.time()],
        )
        if int(allowed) == 1:
            return True, 0.0
        return False, 1.0 / self._rate_per_sec


_local_limiter = TokenBucketLimiter(RATE_LIMIT_RPM, RATE_LIMIT_BURST)
_redis_limiter = None
if REDIS_URL:
    try:
        _redis_limiter = RedisTokenBucketLimiter(REDIS_URL, RATE_LIMIT_RPM, RATE_LIMIT_BURST)
    except Exception:
        _redis_limiter = None


def _allow(key: str) -> tuple[bool, float]:
    if _redis_limiter is not None:
        try:
            return _redis_limiter.allow(key)
        except Exception:
            pass
    return _local_limiter.allow(key)


async def rate_limit_dependency(identity: Identity = Depends(get_identity)) -> Identity:
    allowed, retry_after = _allow(identity.key)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="请求过于频繁，请稍后重试",
            headers={"Retry-After": str(max(1, int(retry_after)))},
        )
    return identity


def get_limiter() -> TokenBucketLimiter | None:
    return _redis_limiter or _local_limiter
