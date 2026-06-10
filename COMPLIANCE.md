# Compliance & Zero Trust Mapping

> **Scope and honesty note.** This document describes how the prototype is
> *designed to support* a federal authorization. It is **not** a claim of
> FedRAMP authorization. A real Authority to Operate (ATO) requires a
> System Security Plan, a 3PAO assessment, continuous monitoring, and an
> agency authorizing official's sign-off against the full control baseline.
> What this repo provides is a system built so that path is short and
> credible: the technical controls are implemented, documented, and tested,
> and the gaps that only an organization can close are named explicitly.

## 1. Data classification & privacy

For this prototype the system processes **label artwork and the public-facing
application fields** an applicant submits (brand, class/type, ABV, net
contents). It is designed to hold **no PII at rest**:

- Images and form data are processed **in memory and discarded**; nothing is
  written to disk or a database.
- Audit logs record **metadata only** (method, path, status, timing,
  correlation id, client IP) — never label content or form values
  (NIST 800-53 AU-3, privacy minimization).
- No cookies, no client-side storage, no tracking.

This keeps the prototype below the threshold where document-retention and
records-management obligations attach. A production system that *retains*
determinations would re-trigger those obligations and a privacy review (see §5).

## 2. NIST SP 800-53 Rev 5 control mapping (selected)

| Control | Name | How it is addressed in this codebase |
|---|---|---|
| **AC-3 / AC-6** | Access enforcement / least privilege | `REQUIRE_AUTH` bearer gate on `/api/*`; container runs as non-root uid 10001, read-only root FS, all Linux capabilities dropped |
| **AC-4 / SC-7** | Information flow / boundary protection | Default-deny `NetworkPolicy`; CORS allow-list; app sits behind agency gateway, never public |
| **IA-2** | Identification & authentication | Bearer token at app tier; SSO/mTLS expected at the gateway in production |
| **AU-2 / AU-3** | Audit events / content | Structured JSON audit record per API request with correlation id; metadata only |
| **AU-9** | Protection of audit info | Logs emitted to stdout for capture by the platform's tamper-evident log pipeline |
| **SC-5** | Denial-of-service protection | Per-client rate limiting (`RateLimitMiddleware`), request size & batch caps |
| **SC-8** | Transmission confidentiality | HSTS header; TLS terminated at gateway (FIPS 140-3 validated modules in prod) |
| **SC-18** | Mobile/active code | Strict Content-Security-Policy; `X-Content-Type-Options`, `X-Frame-Options: DENY` |
| **SC-39** | Process isolation | Containerized, non-root, no-new-privileges, seccomp RuntimeDefault |
| **SI-10** | Input validation | Content-type allow-list, image decode validation, Pydantic schema validation, size limits |
| **SI-11** | Error handling | User-safe messages; internal exceptions logged, never leaked to clients |
| **CM-7** | Least functionality | Multi-stage image with no build tools or shells beyond what runtime needs |
| **AU-9 / AU-10** | Audit protection / non-repudiation | Opt-in tamper-evident ledger anchors a SHA-256 of each determination (hashes only, never PII); `/api/records/{id}/verify` proves a record is unaltered — see docs/BLOCKCHAIN.md |
| **CA-7** | Continuous monitoring | `/api/health` liveness/readiness; structured logs feed the monitoring stack |
| **RA-5 / SA-11** | Vuln scanning / dev testing | Pinned dependencies; comprehensive automated suite incl. security tests; image is scannable by Trivy/Grype in CI |

Controls an **organization** must provide (not codeable here): personnel
security (PS), physical (PE), contingency/backup (CP), formal incident
response program (IR), supply-chain (SR) beyond pinning, and the SSP/POA&M
documentation set.

## 3. Federal Zero Trust Strategy (OMB M-22-09) & CISA ZTMM

Mapping to the five CISA Zero Trust Maturity Model pillars:

- **Identity** — No implicit trust. Every `/api/*` call is authenticated
  (bearer token at the app, SSO/MFA at the gateway). Health is the only
  intentionally open endpoint and exposes nothing sensitive.
- **Devices** — Out of app scope; enforced by the agency's managed-device and
  endpoint posture at the gateway.
- **Networks** — Default-deny `NetworkPolicy`; egress limited to DNS + HTTPS
  (removable for air-gapped enclaves). The service is `ClusterIP` only and is
  never directly exposed.
- **Applications & Workloads** — Non-root, read-only, capability-dropped
  container; CSP and security headers; per-request rate limiting; input
  validation on every field. "Authenticate and authorize at the application
  layer," per M-22-09, is implemented rather than assumed from network
  position.
- **Data** — Data minimization by default (nothing persisted); audit logs
  carry metadata only. Encryption in transit via TLS at the boundary.

This satisfies the core M-22-09 principle that authorization decisions do not
rely on network location.

## 4. FedRAMP readiness

The prototype is built to the **FedRAMP Low/Moderate technical posture**:
container hardening, encryption in transit, audit logging, access control,
boundary protection, and continuous health monitoring are all present and
testable. To pursue an actual authorization an agency would additionally:

1. Author the **System Security Plan (SSP)** using this control mapping as the
   technical basis.
2. Use **FedRAMP-authorized underlying services** — deploy on AWS GovCloud,
   Azure Government, or GCP Assured Workloads, and call the model through a
   FedRAMP-authorized endpoint (e.g. Claude on AWS Bedrock in GovCloud) instead
   of the commercial API, eliminating commercial-cloud egress.
3. Terminate TLS with **FIPS 140-3 validated** cryptographic modules.
4. Stand up **continuous monitoring**, vulnerability scanning, and a POA&M.
5. Engage a **3PAO** for assessment, then obtain the agency ATO.

## 5. Production hardening — status

The items below were called out as gaps and have now been implemented in the
codebase (with the infra/governance portions that live outside the app clearly
marked):

- [x] **Shared-store rate limiting (SC-5).** Pluggable backend (`app/ratelimit.py`):
      in-memory by default, Redis (`REDIS_URL`) so limits hold across replicas.
      The gateway also rate-limits at the edge (defense-in-depth).
- [x] **Gateway SSO + mTLS as the primary control (AC-3/IA-2).** The app consumes
      and audits the gateway-verified principal (`TRUST_FORWARDED_IDENTITY` +
      `IDENTITY_HEADER`) and keeps the bearer token as defense-in-depth. SSO/mTLS
      are enforced at the gateway (see `deploy/k8s/ingress.yaml`).
- [x] **In-boundary, FedRAMP-authorized model (SC-7).** `EXTRACTOR=bedrock` routes
      inference to Claude via AWS Bedrock inside the boundary; the GovCloud
      NetworkPolicy (`deploy/k8s/networkpolicy-govcloud.yaml`) removes public
      HTTPS egress (DNS + in-VPC Bedrock endpoint only).
- [x] **CI image scanning + dependency SCA gate (RA-5/SA-11/SI-2).**
      `.github/workflows/ci.yml` runs the tests, a Trivy image scan (fails on
      HIGH/CRITICAL), and `pip-audit` (fails on vulnerable deps); emits an SBOM.
      Dependabot keeps deps current.
- [x] **Retained determinations (AU-11/SI-12).** Opt-in persistence
      (`RECORDS_BACKEND`, off by default), an auth-gated retrieval API, and an
      automatic retention purge — see `RETENTION.md` for the data model, the
      approved-managed-DB path, the retention schedule, and the PIA/SORN steps
      (`docs/PIA-template.md`) that an agency completes before go-live.

Controls that remain inherently organizational (cannot be "done" in code):
the SSP/POA&M document set, a 3PAO assessment and agency ATO, personnel (PS),
physical (PE), and the formal incident-response program (IR).
- [x] Section 508 / WCAG 2.1 AA: the UI ships with a skip link, ARIA tab/tabpanel
      roles with roving tabindex + arrow-key navigation, `aria-live` status
      regions, labeled controls, visible focus rings, high-contrast color, and
      verdicts reinforced by icon + text (not color alone). A formal
      axe/Lighthouse audit remains a pre-production step.

> 📊 **Diagrams:** see [docs/DIAGRAMS.md](docs/DIAGRAMS.md) for all 8 architecture & flow charts (request flow, verification logic, batch, Zero Trust topology, end-user flow, analytics pipeline, agent architecture, records data model).
