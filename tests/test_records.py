"""Tests for the opt-in determination-record store + retention purge."""
import importlib
import time

import pytest
from fastapi.testclient import TestClient


def _reload(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import app.config as config, app.records as records, app.main as main
    importlib.reload(config); importlib.reload(records); importlib.reload(main)
    records.reset_store()
    return config, records, main


def test_default_is_null_store(monkeypatch):
    _, records, _ = _reload(monkeypatch)
    store = records.get_store()
    assert store.enabled() is False
    assert store.save({"x": 1}) is None


def test_sqlite_save_get_roundtrip(tmp_path, monkeypatch):
    db = str(tmp_path / "rec.sqlite3")
    _, records, _ = _reload(monkeypatch, RECORDS_BACKEND="sqlite", RECORDS_DB_PATH=db)
    store = records.get_store()
    assert store.enabled() is True
    rid = store.save({"overall": "pass", "fields": []})
    assert rid
    rec = store.get(rid)
    assert rec["overall"] == "pass"
    assert rec["_record_id"] == rid


def test_retention_purges_old_records(tmp_path, monkeypatch):
    db = str(tmp_path / "rec.sqlite3")
    _, records, _ = _reload(monkeypatch, RECORDS_BACKEND="sqlite",
                            RECORDS_DB_PATH=db, RECORDS_RETENTION_DAYS="1")
    store = records.get_store()
    rid = store.save({"overall": "pass"})        # fresh record survives the save-time purge
    assert store.get(rid) is not None
    # Backdate it beyond the 1-day retention window, then sweep.
    import sqlite3
    with sqlite3.connect(db) as c:
        c.execute("UPDATE determinations SET created_at = ?", (time.time() - 2 * 86400,))
    assert store.purge_expired() >= 1
    assert store.get(rid) is None


def test_records_endpoint_404_when_disabled(monkeypatch):
    _, _, main = _reload(monkeypatch, EXTRACTOR="mock")
    client = TestClient(main.app)
    assert client.get("/api/records/abc").status_code == 404


def test_records_endpoint_returns_saved(tmp_path, monkeypatch):
    db = str(tmp_path / "rec.sqlite3")
    _, records, main = _reload(monkeypatch, RECORDS_BACKEND="sqlite",
                               RECORDS_DB_PATH=db, EXTRACTOR="mock")
    rid = records.get_store().save({"overall": "fail", "fields": []})
    client = TestClient(main.app)
    r = client.get(f"/api/records/{rid}")
    assert r.status_code == 200
    assert r.json()["overall"] == "fail"


@pytest.fixture(autouse=True)
def _restore(monkeypatch):
    yield
    for v in ("RECORDS_BACKEND", "RECORDS_DB_PATH", "RECORDS_RETENTION_DAYS", "EXTRACTOR"):
        monkeypatch.delenv(v, raising=False)
    import app.config as config, app.records as records, app.main as main
    importlib.reload(config); importlib.reload(records); importlib.reload(main)
    records.reset_store()
