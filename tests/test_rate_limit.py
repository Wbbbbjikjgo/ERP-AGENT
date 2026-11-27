import time

from src.api_view.rate_limit import TokenBucketLimiter


def test_burst_then_deny():
    limiter = TokenBucketLimiter(rpm=60, burst=3)
    results = [limiter.allow("t:u")[0] for _ in range(3)]
    assert results == [True, True, True]
    allowed, retry_after = limiter.allow("t:u")
    assert allowed is False
    assert retry_after > 0


def test_keys_isolated():
    limiter = TokenBucketLimiter(rpm=60, burst=1)
    assert limiter.allow("t1:u1")[0] is True
    assert limiter.allow("t1:u1")[0] is False
    assert limiter.allow("t2:u1")[0] is True
