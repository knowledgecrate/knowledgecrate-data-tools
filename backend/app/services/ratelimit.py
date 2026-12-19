"""Fixed-window rate limiting in Redis, keyed by pseudonymised client IP."""
from __future__ import annotations

from functools import lru_cache

import redis
from fastapi import HTTPException, Request

from app.config import get_settings
from app.security import client_ip, ip_hash


@lru_cache
def get_redis() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url, socket_timeout=2, socket_connect_timeout=2)


def hit(bucket: str, key: str, limit: int, window_s: int) -> bool:
    r = get_redis()
    k = f"rl:{bucket}:{key}"
    pipe = r.pipeline()
    pipe.incr(k)
    pipe.expire(k, window_s, nx=True)
    count, _ = pipe.execute()
    return int(count) <= limit


def rate_limit(bucket: str, limit: int, window_s: int, fail_open: bool = True, api: tuple[int, int] | None = None):
    """Per client IP. With `api=(limit, window_s)`, requests with an API key are counted per key instead."""

    def dep(request: Request) -> None:
        from app.deps import bearer_token
        from app.security import token_hash

        tok = bearer_token(request)
        try:
            if tok is not None and api:
                ok = hit(f"{bucket}:api", token_hash(tok[:200]), api[0], api[1])
                window = api[1]
            else:
                ok = hit(bucket, ip_hash(client_ip(request)), limit, window_s)
                window = window_s
        except redis.RedisError:
            # job endpoints fail open (PostgreSQL quotas still apply); auth endpoints fail closed
            if not fail_open:
                raise HTTPException(503, "Service temporarily unavailable.") from None
            ok = True
        if not ok:
            raise HTTPException(429, "Too many requests. Please slow down and try again shortly.", headers={"Retry-After": str(window)})

    return dep
