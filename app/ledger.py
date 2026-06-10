"""Tamper-evident anchoring of determination records (NIST 800-53 AU-9, AU-10).

WHY: once an agent relies on a determination, it should be provable later that
the record existed in exactly that form at that time and has not been altered —
for appeals, IG audits, or litigation. We achieve that by anchoring a
cryptographic HASH of each determination to an append-only ledger.

WHAT GOES ON THE LEDGER: only the SHA-256 hash + minimal metadata (record id,
timestamp, model id, app version). NEVER images, applicant PII, or the record
body. This is the key design choice that keeps an immutable ledger compatible
with NARA retention and Privacy Act amendment/deletion rights — the deletable
record lives off-chain (see RETENTION.md); the on-chain hash is meaningless once
the record behind it is gone. See docs/BLOCKCHAIN.md for the full rationale and
the production path (AWS QLDB verifiable ledger / Hyperledger Fabric consortium).

BACKENDS (LEDGER_BACKEND):
- none  : disabled (default).
- local : a verifiable, append-only LINKED HASH CHAIN in SQLite. Each entry binds
          to the previous entry's hash, so any retroactive edit breaks the chain
          and is detectable by verify_chain(). This is a faithful, self-contained
          model of what QLDB's journal does in production.
"""
import hashlib
import json
import sqlite3
import time
import uuid
from typing import Optional, Protocol

from . import config

GENESIS = "0" * 64


def canonical_hash(payload: dict) -> str:
    """Deterministic SHA-256 over a determination payload (key-order independent).
    The same payload always hashes identically, so a stored record can be
    re-hashed later and checked against its anchor."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class LedgerAnchor(Protocol):
    def anchor(self, record_id: str, record_hash: str, meta: dict) -> Optional[str]: ...
    def get(self, record_id: str) -> Optional[dict]: ...
    def verify_chain(self) -> tuple[bool, int]: ...
    def enabled(self) -> bool: ...


class NullLedger:
    """Default: anchoring disabled."""
    def anchor(self, record_id: str, record_hash: str, meta: dict) -> Optional[str]: return None
    def get(self, record_id: str) -> Optional[dict]: return None
    def verify_chain(self) -> tuple[bool, int]: return (True, 0)
    def enabled(self) -> bool: return False


class LocalHashChainLedger:
    """Append-only linked hash chain in SQLite — a self-contained verifiable
    ledger. entry_hash = SHA256(prev_entry_hash + record_id + record_hash + ts).
    Tampering with any past row breaks every subsequent link."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._init()

    def _conn(self):
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def _init(self) -> None:
        with self._conn() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS ledger (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                record_id TEXT NOT NULL,
                record_hash TEXT NOT NULL,
                prev_hash TEXT NOT NULL,
                entry_hash TEXT NOT NULL,
                ts REAL NOT NULL,
                meta TEXT)""")

    @staticmethod
    def _entry_hash(prev_hash: str, record_id: str, record_hash: str, ts: float) -> str:
        return hashlib.sha256(f"{prev_hash}{record_id}{record_hash}{ts}".encode()).hexdigest()

    def anchor(self, record_id: str, record_hash: str, meta: dict) -> Optional[str]:
        ts = time.time()
        with self._conn() as c:
            row = c.execute("SELECT entry_hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()
            prev = row["entry_hash"] if row else GENESIS
            entry_hash = self._entry_hash(prev, record_id, record_hash, ts)
            c.execute("INSERT INTO ledger (record_id, record_hash, prev_hash, entry_hash, ts, meta) "
                      "VALUES (?,?,?,?,?,?)",
                      (record_id, record_hash, prev, entry_hash, ts, json.dumps(meta or {})))
        return entry_hash

    def get(self, record_id: str) -> Optional[dict]:
        with self._conn() as c:
            row = c.execute("SELECT * FROM ledger WHERE record_id=? ORDER BY seq DESC LIMIT 1",
                            (record_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["meta"] = json.loads(d.get("meta") or "{}")
        return d

    def verify_chain(self) -> tuple[bool, int]:
        """Recompute every link in order; return (intact, entries_checked)."""
        with self._conn() as c:
            rows = c.execute("SELECT * FROM ledger ORDER BY seq ASC").fetchall()
        prev = GENESIS
        for r in rows:
            expected = self._entry_hash(prev, r["record_id"], r["record_hash"], r["ts"])
            if r["prev_hash"] != prev or r["entry_hash"] != expected:
                return (False, len(rows))
            prev = r["entry_hash"]
        return (True, len(rows))

    def enabled(self) -> bool:
        return True


_ledger: Optional[LedgerAnchor] = None
_signature = None


def get_ledger() -> LedgerAnchor:
    global _ledger, _signature
    sig = (config.LEDGER_BACKEND, config.LEDGER_DB_PATH)
    if _ledger is not None and sig == _signature:
        return _ledger
    _signature = sig
    if config.LEDGER_BACKEND == "local":
        _ledger = LocalHashChainLedger(config.LEDGER_DB_PATH)
    else:
        _ledger = NullLedger()
    return _ledger


def reset_ledger() -> None:
    global _ledger, _signature
    _ledger = None
    _signature = None
