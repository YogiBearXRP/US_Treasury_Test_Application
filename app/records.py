"""Opt-in determination-record persistence (NIST 800-53 AU-11 retention, SI-12).

DEFAULT IS OFF. With RECORDS_BACKEND=none (default) nothing is persisted and the
system stays PII-free, matching COMPLIANCE.md. When an agency decides to RETAIN
determinations (for audit/appeal), set RECORDS_BACKEND=sqlite — but only after
completing the governance steps in RETENTION.md (records schedule + PIA/SORN).

Stored fields are decision metadata + the application/label values needed to
defend a determination. A retention sweep deletes records older than
RECORDS_RETENTION_DAYS so data is not kept beyond its approved schedule.
"""
import json
import sqlite3
import time
import uuid
from typing import Optional, Protocol

from . import config


class RecordStore(Protocol):
    def save(self, record: dict) -> Optional[str]: ...
    def get(self, record_id: str) -> Optional[dict]: ...
    def purge_expired(self) -> int: ...
    def enabled(self) -> bool: ...


class NullRecordStore:
    """Default: persistence disabled — the system retains nothing."""
    def save(self, record: dict) -> Optional[str]: return None
    def get(self, record_id: str) -> Optional[dict]: return None
    def purge_expired(self) -> int: return 0
    def enabled(self) -> bool: return False


class SqliteRecordStore:
    """Minimal stdlib-sqlite store. For a single instance / prototype. Production
    would use the agency's approved managed datastore (e.g. RDS in GovCloud) via
    the same interface."""

    def __init__(self, path: str, retention_days: int) -> None:
        self.path = path
        self.retention_days = retention_days
        self._init()

    def _conn(self):
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def _init(self) -> None:
        with self._conn() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS determinations (
                id TEXT PRIMARY KEY, created_at REAL NOT NULL, record TEXT NOT NULL)""")

    def save(self, record: dict) -> Optional[str]:
        rid = uuid.uuid4().hex
        with self._conn() as c:
            c.execute("INSERT INTO determinations (id, created_at, record) VALUES (?,?,?)",
                      (rid, time.time(), json.dumps(record)))
        self.purge_expired()
        return rid

    def get(self, record_id: str) -> Optional[dict]:
        with self._conn() as c:
            row = c.execute("SELECT record, created_at FROM determinations WHERE id=?",
                            (record_id,)).fetchone()
        if not row:
            return None
        rec = json.loads(row["record"])
        rec["_record_id"] = record_id
        rec["_created_at"] = row["created_at"]
        return rec

    def purge_expired(self) -> int:
        cutoff = time.time() - self.retention_days * 86400
        with self._conn() as c:
            cur = c.execute("DELETE FROM determinations WHERE created_at < ?", (cutoff,))
            return cur.rowcount

    def enabled(self) -> bool:
        return True


_store: Optional[RecordStore] = None
_signature = None


def get_store() -> RecordStore:
    global _store, _signature
    sig = (config.RECORDS_BACKEND, config.RECORDS_DB_PATH, config.RECORDS_RETENTION_DAYS)
    if _store is not None and sig == _signature:
        return _store
    _signature = sig
    if config.RECORDS_BACKEND == "sqlite":
        _store = SqliteRecordStore(config.RECORDS_DB_PATH, config.RECORDS_RETENTION_DAYS)
    else:
        _store = NullRecordStore()
    return _store


def reset_store() -> None:
    global _store, _signature
    _store = None
    _signature = None
