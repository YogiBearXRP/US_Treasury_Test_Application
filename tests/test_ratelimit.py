"""Tests for the rate-limit backends and gateway-identity resolution."""
import asyncio
import importlib

import pytest


def test_in_memory_limiter_blocks_over_limit():
    from app.ratelimit import InMemoryRateLimiter
    rl = InMemoryRateLimiter(limit=3, window_seconds=60)

    async def run():
        return [await rl.check("1.2.3.4") for _ in range(5)]
    results = asyncio.run(run())
    allowed = [a for a, _ in results]
    assert allowed[:3] == [True, True, True]
    assert allowed[3] is False
    assert results[3][1] >= 1  # retry-after seconds


class _FakeRedis:
    """Minimal async stand-in for redis.asyncio with incr/pexpire/pttl."""
    def __init__(self):
        self.store = {}
    async def incr(self, k):
        self.store[k] = self.store.get(k, 0) + 1
        return self.store[k]
    async def pexpire(self, k, ms):
        return True
    async def pttl(self, k):
        return 30000


def test_redis_limiter_shared_counter_blocks_over_limit():
    from app.ratelimit import RedisRateLimiter
    rl = RedisRateLimiter(_FakeRedis(), limit=2, window_seconds=60)

    async def run():
        return [await rl.check("client") for _ in range(4)]
    results = asyncio.run(run())
    assert [a for a, _ in results] == [True, True, False, False]
    assert results[2][1] >= 1


def test_redis_limiter_separates_clients():
    from app.ratelimit import RedisRateLimiter
    rl = RedisRateLimiter(_FakeRedis(), limit=1, window_seconds=60)

    async def run():
        return await rl.check("a"), await rl.check("b"), await rl.check("a")
    a1, b1, a2 = asyncio.run(run())
    assert a1[0] is True and b1[0] is True  # different clients each get their first
    assert a2[0] is False                   # second hit from 'a' blocked


def test_gateway_identity_trusted_only_when_enabled(monkeypatch):
    monkeypatch.setenv("TRUST_FORWARDED_IDENTITY", "true")
    import app.config as config, app.security as security
    importlib.reload(config); importlib.reload(security)

    class Req:
        headers = {"X-Forwarded-User": "agent.jdoe@ttb.gov"}
    assert security.principal_from_request(Req()) == "agent.jdoe@ttb.gov"

    monkeypatch.delenv("TRUST_FORWARDED_IDENTITY", raising=False)
    importlib.reload(config); importlib.reload(security)
    # When not trusting the gateway, the header is ignored (anti-spoofing).
    assert security.principal_from_request(Req()) == "anonymous"


@pytest.fixture(autouse=True)
def _restore(monkeypatch):
    yield
    for v in ("TRUST_FORWARDED_IDENTITY", "REDIS_URL"):
        monkeypatch.delenv(v, raising=False)
    import app.config as config, app.security as security, app.ratelimit as rl
    importlib.reload(config); importlib.reload(rl); importlib.reload(security)
