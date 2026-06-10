# Determination Records — Data, Database & Retention

This document covers the **database side** of retaining determination records:
the data model, the approved-datastore choices, encryption/access, the
retention schedule, and the governance steps (PIA/SORN) that must be completed
before persistence is turned on.

> **Default posture: OFF.** With `RECORDS_BACKEND=none` (the default) the system
> persists nothing and stays PII-free, as described in `COMPLIANCE.md`. Retention
> is a deliberate, governed decision — not a default.

## 1. Why persist at all?
A determination an agent relies on may need to be **reproduced or defended
later** — for an appeal, a FOIA request, an IG audit, or quality review.
Retaining the *decision record* (not the source image) provides that evidentiary
trail. This is an AU-11 (audit record retention) and SI-12 (information handling)
concern, and it is what triggers privacy obligations.

## 2. Data model
One row per determination. Field-level detail is stored as JSON so the schema is
stable as checks evolve.

| Column | Type | Notes |
|---|---|---|
| `id` | TEXT (UUID) | Primary key; returned to the agent and on the printed record |
| `created_at` | REAL (epoch) | Drives the retention sweep |
| `record` | JSON/TEXT | overall verdict, per-field verdicts + details + CFR refs, timing, legibility |

What is **not** stored: the uploaded image bytes, and (by default) no applicant
PII beyond the application field values needed to defend the determination. If an
agency determines any retained field is PII, it is classified and protected
accordingly (see §5).

## 3. Approved datastore (production)
The prototype ships a stdlib **SQLite** backend (`SqliteRecordStore`) for a
single instance and for tests. Production swaps the backend — same interface —
for the agency's **approved, FedRAMP-authorized managed database**:

- **AWS GovCloud:** Amazon RDS for PostgreSQL (Multi-AZ), or Aurora PostgreSQL.
- **Azure Government:** Azure Database for PostgreSQL Flexible Server.
- Encryption **at rest** with a FIPS 140-3 validated, customer-managed key
  (KMS / Key Vault); encryption **in transit** with TLS (SC-28, SC-8).
- Least-privilege DB credentials from the secret store; no shared accounts;
  IAM/DB auth where available (AC-3, AC-6).
- Automated backups + point-in-time recovery; backups encrypted and covered by
  the same retention and destruction schedule (CP-9).
- Private networking only (DB in a private subnet; no public endpoint; reached
  over PrivateLink) — consistent with the default-deny NetworkPolicy (SC-7).

Migration path: implement `PostgresRecordStore(RecordStore)` (same `save/get/
purge_expired/enabled` interface) and select it via `RECORDS_BACKEND=postgres`.
No application logic changes.

## 4. Retention schedule
- Default `RECORDS_RETENTION_DAYS=90`. Records past the window are deleted by an
  automatic sweep (runs on each write; production should also run a scheduled
  job for idle periods).
- The actual retention period **must follow an approved NARA records schedule**
  for the record series before go-live. 90 days is a placeholder, not a
  determination of the legal schedule.
- Destruction is logged (the sweep returns a count; emit it to the audit log).

## 5. Privacy governance (must precede go-live)
Turning on persistence is the step that triggers privacy review:
- **Privacy Threshold Analysis (PTA)** → determine if PII is present.
- **Privacy Impact Assessment (PIA)** if PII is present — see
  `docs/PIA-template.md` (a starting template, to be completed by the agency
  Privacy Office).
- **System of Records Notice (SORN)** if records are retrieved by personal
  identifier under the Privacy Act — assess applicability with counsel.
- Data classification, role-based access to the records API, and inclusion in
  the system's continuous-monitoring and incident-response scope.

## 6. What the app already enforces
- Persistence is **opt-in** and **off by default**.
- The records API (`GET /api/records/{id}`) is **auth-gated** and returns 404
  when persistence is disabled.
- Retention purge is implemented and **tested** (`tests/test_records.py`).
- The store is an interface, so the approved managed DB drops in without
  touching verification logic.

> 📊 **Diagrams:** see [docs/DIAGRAMS.md](docs/DIAGRAMS.md) for all 8 architecture & flow charts (request flow, verification logic, batch, Zero Trust topology, end-user flow, analytics pipeline, agent architecture, records data model).
