"""Tests for the opt-in, metadata-only analytics layer + AI insight fallback."""
import importlib

import pytest
from fastapi.testclient import TestClient

from app.models import (
    FieldResult, OverallVerdict, Verdict, VerificationResult,
)


def _result(overall, fields):
    return VerificationResult(
        overall=overall,
        fields=[FieldResult(field=f, verdict=v, detail="") for f, v in fields],
        processing_seconds=1.2,
    )


@pytest.fixture()
def store_on(monkeypatch):
    monkeypatch.setenv("ANALYTICS_ENABLED", "true")
    import app.config as config
    import app.analytics as analytics
    importlib.reload(config)
    importlib.reload(analytics)
    analytics.store._events.clear()
    return analytics


def test_disabled_records_nothing(monkeypatch):
    monkeypatch.delenv("ANALYTICS_ENABLED", raising=False)
    import app.config as config
    import app.analytics as analytics
    importlib.reload(config)
    importlib.reload(analytics)
    analytics.store._events.clear()
    analytics.store.record(_result(OverallVerdict.PASS, [("brand_name", Verdict.MATCH)]))
    assert analytics.store.summary()["total"] == 0


def test_records_metadata_only_and_aggregates(store_on):
    a = store_on
    a.store.record(_result(OverallVerdict.PASS, [
        ("brand_name", Verdict.MATCH), ("alcohol_content", Verdict.MATCH),
        ("government_warning", Verdict.MATCH)]))
    a.store.record(_result(OverallVerdict.FAIL, [
        ("brand_name", Verdict.MATCH), ("alcohol_content", Verdict.MISMATCH),
        ("government_warning", Verdict.MISSING)]))
    s = a.store.summary()
    assert s["total"] == 2
    assert s["outcomes"] == {"pass": 1, "fail": 1, "needs_review": 0}
    # government_warning + alcohol_content each failed once of two checks
    rates = {d["field"]: d["problem_rate"] for d in s["top_problem_fields"]}
    assert rates["alcohol_content"] == 0.5
    assert rates["government_warning"] == 0.5
    assert rates["brand_name"] == 0.0


def test_event_has_no_pii_fields(store_on):
    a = store_on
    a.store.record(_result(OverallVerdict.PASS, [("brand_name", Verdict.MATCH)]))
    ev = a.store.snapshot()[0]
    # Only metadata attributes exist — no brand text, values, or images.
    assert set(vars(ev).keys()) == {"ts", "overall", "field_verdicts", "processing_seconds"}


def test_fallback_insight_offline(store_on, monkeypatch):
    import asyncio
    monkeypatch.setenv("EXTRACTOR", "mock")
    import app.config as config
    importlib.reload(config)
    a = store_on
    for _ in range(5):
        a.store.record(_result(OverallVerdict.PASS, [("brand_name", Verdict.MATCH)]))
    a.store.record(_result(OverallVerdict.FAIL, [("government_warning", Verdict.MISSING)]))
    # mock extractor + no key -> deterministic fallback narrative
    text = asyncio.run(a.generate_ai_insight(a.store.summary()))
    assert text and "labels checked" in text


def test_summary_endpoint_404_when_disabled(monkeypatch):
    monkeypatch.delenv("ANALYTICS_ENABLED", raising=False)
    monkeypatch.setenv("EXTRACTOR", "mock")
    import app.config as config, app.analytics as analytics, app.main as main
    importlib.reload(config); importlib.reload(analytics); importlib.reload(main)
    client = TestClient(main.app)
    assert client.get("/api/analytics/summary").status_code == 404


def test_summary_endpoint_ok_when_enabled(monkeypatch):
    monkeypatch.setenv("ANALYTICS_ENABLED", "true")
    monkeypatch.setenv("EXTRACTOR", "mock")
    import app.config as config, app.analytics as analytics, app.main as main
    importlib.reload(config); importlib.reload(analytics); importlib.reload(main)
    analytics.store._events.clear()
    client = TestClient(main.app)
    r = client.get("/api/analytics/summary")
    assert r.status_code == 200
    assert r.json()["total"] == 0


@pytest.fixture(autouse=True)
def _restore(monkeypatch):
    yield
    for v in ("ANALYTICS_ENABLED", "EXTRACTOR"):
        monkeypatch.delenv(v, raising=False)
    import app.config as config, app.analytics as analytics, app.main as main
    importlib.reload(config); importlib.reload(analytics); importlib.reload(main)


def test_seed_demo_populates_store(store_on):
    a = store_on
    a.store._events.clear()
    a.seed_demo()
    s = a.store.summary()
    assert s["total"] == 100  # 60+22+10+8 synthetic outcomes
    assert s["outcomes"]["pass"] == 60
