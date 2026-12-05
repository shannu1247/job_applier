"""Shared Redis client (used for health checks now, rate limiting later)."""

from functools import lru_cache

import redis

from app.core.config import get_settings


@lru_cache
def get_redis() -> redis.Redis:
    return redis.Redis.from_url(
        get_settings().redis_url,
        socket_connect_timeout=3,
        socket_timeout=3,
        decode_responses=True,
    )


def check_redis() -> None:
    """Raise if Redis does not answer PING."""
    if not get_redis().ping():
        raise ConnectionError("Redis did not answer PING")
