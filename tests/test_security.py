"""Tests for the Zero Trust security layer: headers, auth gate, rate limiting."""
import importlib

import pytest
from fastapi.testclient import TestClient


def _fresh_app(monkeypatch, **env):
    """Reload config + app with the given environment so middleware/deps pick
    up the new settings (they're read at import time)."""
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("EXTRACTOR", "mock")
    import app.config as config
    import app.security as security
    import app.main as main
    importlib.reload(config)
    importlib.reload(security)
    importlib.reload(main)
    return main.app


def test_security_headers_present(monkeypatch):
    app = _fresh_app(monkeypatch)
    client = TestClient(app)
    r = client.get("/api/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "Content-Security-Policy" in r.headers
    assert r.headers["Referrer-Policy"] == "no-referrer"


def test_request_id_echoed(monkeypatch):
    app = _fresh_app(monkeypatch)
    client = TestClient(app)
    r = client.get("/api/health", headers={"X-Request-ID": "abc-123"})
    assert r.headers["X-Request-ID"] == "abc-123"


def test_hsts_only_when_enabled(monkeypatch):
    app = _fresh_app(monkeypatch, ENABLE_HSTS="true")
    client = TestClient(app)
    r = client.get("/api/health")
    assert "Strict-Transport-Security" in r.headers


def test_health_open_without_auth(monkeypatch):
    app = _fresh_app(monkeypatch, REQUIRE_AUTH="true", API_TOKENS="secret-token")
    client = TestClient(app)
    assert client.get("/api/health").status_code == 200


def test_verify_requires_token_when_enabled(monkeypatch):
    app = _fresh_app(monkeypatch, REQUIRE_AUTH="true", API_TOKENS="secret-token")
    client = TestClient(app)
    r = client.post("/api/verify", data={"brand_name": "X"},
                    files={"image": ("x.png", b"data", "image/png")})
    assert r.status_code == 401


def test_verify_rejects_wrong_token(monkeypatch):
    app = _fresh_app(monkeypatch, REQUIRE_AUTH="true", API_TOKENS="secret-token")
    client = TestClient(app)
    r = client.post("/api/verify", data={"brand_name": "X"},
                    files={"image": ("x.png", b"data", "image/png")},
                    headers={"Authorization": "Bearer wrong"})
    assert r.status_code == 403


def test_rate_limit_returns_429(monkeypatch):
    app = _fresh_app(monkeypatch, RATE_LIMIT_ENABLED="true",
                     RATE_LIMIT_REQUESTS="3", RATE_LIMIT_WINDOW_SECONDS="60")
    client = TestClient(app)
    codes = [client.get("/api/health").status_code for _ in range(5)]
    assert 429 in codes
    assert codes[:3] == [200, 200, 200]


def test_no_auth_required_by_default(monkeypatch):
    app = _fresh_app(monkeypatch, RATE_LIMIT_ENABLED="false")
    client = TestClient(app)
    # default config: open, so a malformed verify still reaches validation (400),
    # not an auth rejection.
    r = client.post("/api/verify", data={"brand_name": "X"},
                    files={"image": ("x.txt", b"hi", "text/plain")})
    assert r.status_code in (400, 422)


@pytest.fixture(autouse=True)
def _restore(monkeypatch):
    yield
    # Reload modules back to default env after each test to avoid leakage.
    import app.config as config
    import app.security as security
    import app.main as main
    for var in ("REQUIRE_AUTH", "API_TOKENS", "ENABLE_HSTS", "RATE_LIMIT_ENABLED",
                "RATE_LIMIT_REQUESTS", "RATE_LIMIT_WINDOW_SECONDS"):
        monkeypatch.delenv(var, raising=False)
    importlib.reload(config)
    importlib.reload(security)
    importlib.reload(main)
