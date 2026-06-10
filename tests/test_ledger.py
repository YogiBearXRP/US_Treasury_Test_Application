"""Tests for the tamper-evident ledger: hashing, chain linking, tamper detection,
and the end-to-end record-verification endpoint."""
import importlib
import sqlite3

import pytest
from fastapi.testclient import TestClient


def test_canonical_hash_is_deterministic_and_order_independent():
    from app.ledger import canonical_hash
    a = {"overall": "pass", "fields": [{"field": "brand_name", "verdict": "match"}]}
    b = {"fields": [{"verdict": "match", "field": "brand_name"}], "overall": "pass"}
    assert canonical_hash(a) == canonical_hash(b)
    c = {"overall": "fail", "fields": []}
    assert canonical_hash(a) != canonical_hash(c)


def test_local_ledger_links_and_verifies(tmp_path):
    from app.ledger import LocalHashChainLedger, GENESIS
    led = LocalHashChainLedger(str(tmp_path / "l.sqlite3"))
    e1 = led.anchor("rec1", "hash1", {})
    e2 = led.anchor("rec2", "hash2", {})
    assert e1 != e2
    # second entry's prev_hash links to the first entry's hash
    assert led.get("rec2")["prev_hash"] == e1
    intact, count = led.verify_chain()
    assert intact is True and count == 2


def test_tampering_breaks_the_chain(tmp_path):
    from app.ledger import LocalHashChainLedger
    db = str(tmp_path / "l.sqlite3")
    led = LocalHashChainLedger(db)
    led.anchor("rec1", "hash1", {})
    led.anchor("rec2", "hash2", {})
    assert led.verify_chain()[0] is True
    # Retroactively alter a stored record hash — chain must now fail.
    with sqlite3.connect(db) as c:
        c.execute("UPDATE ledger SET record_hash='TAMPERED' WHERE record_id='rec1'")
    assert led.verify_chain()[0] is False


def _reload(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import app.config as config, app.records as records, app.ledger as ledger, app.main as main
    importlib.reload(config); importlib.reload(records); importlib.reload(ledger); importlib.reload(main)
    records.reset_store(); ledger.reset_ledger()
    return config, records, ledger, main


def test_ledger_disabled_by_default(monkeypatch):
    _, _, ledger, _ = _reload(monkeypatch)
    assert ledger.get_ledger().enabled() is False


def test_verify_endpoint_confirms_unaltered_record(tmp_path, monkeypatch):
    rdb = str(tmp_path / "rec.sqlite3"); ldb = str(tmp_path / "led.sqlite3")
    _, records, ledger, main = _reload(
        monkeypatch, EXTRACTOR="mock", RECORDS_BACKEND="sqlite", RECORDS_DB_PATH=rdb,
        LEDGER_BACKEND="local", LEDGER_DB_PATH=ldb)
    # Persist a determination and anchor it the same way the app does.
    payload = {"overall": "pass", "legible": True, "processing_seconds": 1.0,
               "fields": [{"field": "brand_name", "verdict": "match", "detail": ""}]}
    rid = records.get_store().save(payload)
    ledger.get_ledger().anchor(rid, ledger.canonical_hash(payload), {})

    client = TestClient(main.app)
    r = client.get(f"/api/records/{rid}/verify")
    assert r.status_code == 200
    body = r.json()
    assert body["verified"] is True
    assert body["chain_intact"] is True
    assert body["recomputed_hash"] == body["anchored_hash"]


def test_verify_endpoint_detects_altered_record(tmp_path, monkeypatch):
    rdb = str(tmp_path / "rec.sqlite3"); ldb = str(tmp_path / "led.sqlite3")
    _, records, ledger, main = _reload(
        monkeypatch, EXTRACTOR="mock", RECORDS_BACKEND="sqlite", RECORDS_DB_PATH=rdb,
        LEDGER_BACKEND="local", LEDGER_DB_PATH=ldb)
    payload = {"overall": "pass", "legible": True, "processing_seconds": 1.0,
               "fields": [{"field": "brand_name", "verdict": "match", "detail": ""}]}
    rid = records.get_store().save(payload)
    ledger.get_ledger().anchor(rid, ledger.canonical_hash(payload), {})
    # Tamper with the stored record AFTER anchoring.
    import json as _json
    with sqlite3.connect(rdb) as c:
        bad = dict(payload); bad["overall"] = "fail"
        c.execute("UPDATE determinations SET record=? WHERE id=?", (_json.dumps(bad), rid))

    client = TestClient(main.app)
    body = client.get(f"/api/records/{rid}/verify").json()
    assert body["verified"] is False           # recomputed hash no longer matches the anchor


def test_ledger_integrity_endpoint(tmp_path, monkeypatch):
    ldb = str(tmp_path / "led.sqlite3")
    _, _, ledger, main = _reload(monkeypatch, EXTRACTOR="mock",
                                 LEDGER_BACKEND="local", LEDGER_DB_PATH=ldb)
    ledger.get_ledger().anchor("rec1", "h1", {})
    client = TestClient(main.app)
    body = client.get("/api/ledger/integrity").json()
    assert body["intact"] is True and body["entries"] == 1


@pytest.fixture(autouse=True)
def _restore(monkeypatch):
    yield
    for v in ("EXTRACTOR", "RECORDS_BACKEND", "RECORDS_DB_PATH", "LEDGER_BACKEND", "LEDGER_DB_PATH"):
        monkeypatch.delenv(v, raising=False)
    import app.config as config, app.records as records, app.ledger as ledger, app.main as main
    importlib.reload(config); importlib.reload(records); importlib.reload(ledger); importlib.reload(main)
    records.reset_store(); ledger.reset_ledger()
