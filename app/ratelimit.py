"""Rate-limiting backends (NIST 800-53 SC-5).

Two backends behind one interface so the limit holds correctly in any topology:
- InMemoryRateLimiter: per-process fixed window. Correct for a single replica.
- RedisRateLimiter: shared fixed-window counter in Redis, so the limit holds
  ACROSS replicas (the production case behind a load balancer / in Kubernetes).

The backend is chosen by REDIS_URL at startup. In production the gateway also
rate-limits at the edge; this is defense-in-depth at the app tier.
"""
import time
from collections import defaultdict, deque
from typing import Optional, Protocol

from . import config


class RateLimiter(Protocol):
    async def check(self, key: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds) for one request from `key`."""
        ...


class InMemoryRateLimiter:
    """Per-process sliding window. Limits are per-replica only."""

    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)

    async def check(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return False, int(self.window - (now - hits[0])) + 1
        hits.append(now)
        return True, 0


class RedisRateLimiter:
    """Shared fixed-window counter in Redis — limits hold across replicas.

    `client` is any object exposing async incr/pexpire/pttl (redis.asyncio).
    Injected so the logic is unit-testable without a live Redis.
    """

    def __init__(self, client, limit: int, window_seconds: int) -> None:
        self.client = client
        self.limit = limit
        self.window = window_seconds

    async def check(self, key: str) -> tuple[bool, int]:
        bucket = int(time.time() // self.window)
        redis_key = f"ratelimit:{key}:{bucket}"
        count = await self.client.incr(redis_key)
        if count == 1:
            await self.client.pexpire(redis_key, self.window * 1000)
        if count > self.limit:
            ttl_ms = await self.client.pttl(redis_key)
            return False, max(1, int((ttl_ms or 0) / 1000) + 1)
        return True, 0


_limiter: Optional[RateLimiter] = None
_signature: Optional[tuple] = None


def get_rate_limiter() -> RateLimiter:
    """Build the limiter from config, rebuilding if the relevant config changed
    (so reconfiguration and test reloads take effect). Falls back to in-memory
    if a Redis URL is set but the client/connection is unavailable (fail-open to
    the per-replica limiter rather than crashing the service)."""
    global _limiter, _signature
    sig = (config.REDIS_URL, config.RATE_LIMIT_REQUESTS, config.RATE_LIMIT_WINDOW_SECONDS)
    if _limiter is not None and sig == _signature:
        return _limiter
    _signature = sig
    if config.REDIS_URL:
        try:
            import redis.asyncio as redis  # lazy: only needed for the Redis backend
            client = redis.from_url(config.REDIS_URL, encoding="utf-8", decode_responses=True)
            _limiter = RedisRateLimiter(client, config.RATE_LIMIT_REQUESTS,
                                        config.RATE_LIMIT_WINDOW_SECONDS)
            return _limiter
        except Exception:
            import logging
            logging.getLogger(__name__).warning(
                "REDIS_URL set but Redis unavailable; falling back to in-memory rate limiter.")
    _limiter = InMemoryRateLimiter(config.RATE_LIMIT_REQUESTS, config.RATE_LIMIT_WINDOW_SECONDS)
    return _limiter


def reset_limiter() -> None:
    """Test hook: force the next get_rate_limiter() to rebuild from current config."""
    global _limiter, _signature
    _limiter = None
    _signature = None
