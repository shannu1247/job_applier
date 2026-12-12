"""Rate limits (Redis, fixed window): login, AI calls, sends/submissions, uploads.

A key is counted with INCR and expires at the end of its window. Over the limit ->
429 with how many seconds to wait. Keys never contain raw emails (hashed) or tokens.

If Redis is down the request is allowed and a warning is logged ("fail open"): this
is a single-user app on your own machine, and locking you out of your own app because
Redis restarted would be worse than a few unthrottled requests.
"""

import hashlib
import logging
from typing import Protocol

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.redis_client import get_redis

logger = logging.getLogger(__name__)

PREFIX = "ja:rl:"

# (limit, window in seconds)
LOGIN_PER_EMAIL = (10, 15 * 60)
LOGIN_PER_IP = (30, 15 * 60)
LLM = (60, 60 * 60)  # job analysis, email drafts, rewrites
SEND = (30, 60 * 60)  # Gmail sends, browser submissions and starts
UPLOAD = (30, 60 * 60)  # resumes, Excel files


class RateLimitedError(AppError):
    status_code = 429


class Store(Protocol):
    def incr_with_ttl(self, key: str, window: int) -> tuple[int, int]: ...


class RedisStore:
    def incr_with_ttl(self, key: str, window: int) -> tuple[int, int]:
        r = get_redis()
        pipe = r.pipeline()
        pipe.incr(key)
        pipe.expire(key, window, nx=True)
        pipe.ttl(key)
        count, _, ttl = pipe.execute()
        return int(count), int(ttl if ttl and ttl > 0 else window)


_store: Store = RedisStore()


def set_store(store: Store) -> Store:
    """Tests swap in an in-memory store. Returns the previous one."""
    global _store
    old, _store = _store, store
    return old


def hashed(value: str) -> str:
    return hashlib.sha256(value.strip().lower().encode()).hexdigest()[:24]


def hit(key: str, rule: tuple[int, int], what: str = "requests") -> None:
    if not get_settings().rate_limit_enabled:
        return
    limit, window = rule
    try:
        count, ttl = _store.incr_with_ttl(PREFIX + key, window)
    except Exception as e:  # noqa: BLE001 (fail open, see module docstring)
        logger.warning("rate limit store unavailable", extra={"error": type(e).__name__})
        return
    if count > limit:
        minutes = max(1, round(ttl / 60))
        raise RateLimitedError(
            f"Too many {what}. Try again in about {minutes} minute{'s' if minutes != 1 else ''}.",
            retry_after=ttl,
        )
