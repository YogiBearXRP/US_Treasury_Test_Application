# Privacy Impact Assessment (PIA) — Template

> Starting template for the agency Privacy Office to complete **before** enabling
> determination-record persistence (`RECORDS_BACKEND` != none). Not legal advice.

## 1. System overview
- System name: TTB Label Verifier (AI-assisted label compliance check).
- Purpose: assist agents by comparing label artwork to application data; when
  enabled, retain the *determination record* for audit/appeal.

## 2. Information collected
- Label application field values (brand, class/type, alcohol content, net
  contents) and the AI-derived label readings, plus decision metadata.
- Source images: processed in memory, **not retained**.
- Determine whether any retained field constitutes PII in your context.

## 3. Authority & purpose
- Cite the statutory/regulatory authority for collection (e.g. FAA Act / 27 CFR).
- Purpose specification and use limitation.

## 4. Data flows & storage
- Where records are stored (approved managed DB), encryption at rest/in transit,
  access controls, backups, and the destruction schedule (see RETENTION.md).

## 5. Retention & disposal
- Approved NARA records schedule and retention period; automated purge.

## 6. Access, sharing & safeguards
- Who can access the records API; role-based access; audit logging of access.
- Any sharing outside the agency (default: none).

## 7. Individual rights
- Privacy Act applicability; whether a SORN is required; redress process.

## 8. Risks & mitigations
- Enumerate privacy risks and the mitigations (minimization, encryption,
  access control, retention limits, audit).

## 9. Approvals
- Privacy Officer, ISSO, System Owner sign-off.
