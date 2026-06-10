# Tamper-Evident Ledger Anchoring (Determination Provenance)

This explains the ledger-anchoring feature: what it does, why it's built the way
it is, what is (and isn't) implemented, and the production path. It is **opt-in
and off by default** (`LEDGER_BACKEND=none`).

## The problem it solves
Once an agent relies on a determination, it should be provable later — for an
appeal, an IG audit, or litigation — that the record existed in exactly that
form at that time and has not been altered. A normal database can be edited; we
want **tamper-evidence**, not just storage.

## How it works
Every determination produces a canonical JSON payload (overall verdict, per-field
verdicts + CFR citations, timing, legibility). We compute its **SHA-256 hash**
and append `{record_id, record_hash, prev_entry_hash, entry_hash, timestamp,
meta}` to an **append-only ledger**. Each entry binds to the previous entry's
hash:

```
entry_hash = SHA256(prev_entry_hash + record_id + record_hash + timestamp)
```

Because each link includes the prior link's hash, **any retroactive edit to a
past entry breaks every subsequent link** and is detected by `verify_chain()`.
To prove a stored determination is unaltered, re-hash the off-chain record and
compare it to its on-chain anchor (the `/api/records/{id}/verify` endpoint does
exactly this).

## What goes on the ledger — and what never does
**On-ledger:** only the hash + minimal metadata (record id, timestamp, model id,
app version, overall verdict). **Never:** images, applicant PII, or the record
body. This single rule is what makes an immutable ledger compatible with federal
privacy law (below).

## Why hashes only — the privacy-law reason
Immutability collides with NARA retention schedules and Privacy Act
amendment/deletion rights: you cannot delete from an append-only ledger. So the
**deletable record lives off-chain** (the approved managed DB in `RETENTION.md`),
and only its **hash** is anchored. When the off-chain record is destroyed per its
retention schedule, the on-chain hash becomes a meaningless 64-character string —
no personal data persists on the ledger. Putting PII on-chain would be a
compliance failure; this design avoids it by construction.

## What's implemented here
- `LEDGER_BACKEND=local`: a self-contained, verifiable **linked hash chain in
  SQLite** — a faithful, dependency-free model of a verifiable ledger's journal.
- Anchoring wired into every verification; `record_hash` + `ledger_anchor`
  returned in the API response.
- Endpoints (auth-gated): `GET /api/ledger/{record_id}`,
  `GET /api/ledger/integrity` (verify the whole chain),
  `GET /api/records/{id}/verify` (prove a stored record is unaltered).
- Tests cover hash determinism, chain linking, tamper detection, and the
  verification endpoints.

## Production path (not implemented; recommended)
The `LedgerAnchor` interface is the seam. For a federal deployment, implement one
of these against the same interface — **no application logic changes**:

- **AWS QLDB (recommended for single-agency):** a managed, cryptographically
  verifiable, immutable ledger with built-in Merkle-proof digests. Available in
  AWS GovCloud. This is almost always the right answer — all the tamper-evidence,
  none of the consensus-network or token baggage.
- **Hyperledger Fabric (consortium):** justified only when multiple
  mutually-distrusting organizations must share write access — e.g. TTB + state
  ABC boards + importers co-maintaining label-approval provenance, so an importer
  can prove "TTB approved this exact artwork on this date" and no one can forge it.
- **Public-chain Merkle anchoring:** periodically anchor a daily Merkle root to a
  public chain for third-party-verifiable permanence. Rarely needed for
  government; adds key-management and optics considerations.

## Honest framing
For a single agency, this is best understood as a **verifiable audit ledger**, not
"a blockchain." A plain signed append-only log on WORM storage (e.g. S3 Object
Lock) achieves most of the same tamper-evidence with less complexity. A true
distributed/consortium blockchain earns its keep specifically when there is a
**multi-party trust** problem (cross-stakeholder label provenance / anti-counterfeit
certificates) — not for the internal audit trail alone.

## Federal control mapping
AU-9 (protection of audit information), AU-10 (non-repudiation), SI-7 (software/
information integrity). Keys for any signing/anchoring use FIPS 140-3 validated
modules (KMS/HSM). See COMPLIANCE.md.

> 📊 **Diagrams:** see [DIAGRAMS.md](DIAGRAMS.md) — diagram #9 is the anchoring & verification flow.
