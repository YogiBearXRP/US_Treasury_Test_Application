---
name: fedramp-zero-trust-check
description: Audit a web service or repository for federal FedRAMP readiness and Zero Trust posture (OMB M-22-09, CISA ZTMM, NIST SP 800-53 Rev 5). Use when the user asks to "check FedRAMP", "zero trust review", "is this federal-ready", "security/compliance gap analysis", "what do we need before an ATO", or to harden an app for government deployment. Produces a control-by-control findings table and a prioritized gap list. Does NOT claim or grant an ATO.
---

# FedRAMP / Zero Trust Readiness Check

Assess how close a service is to a defensible federal authorization posture and
produce an honest gap list. **Be explicit that this is a readiness assessment,
not an authorization** — a real ATO requires an SSP, a 3PAO assessment,
continuous monitoring, and an agency authorizing official's sign-off.

## When to use
- "Check FedRAMP / Zero Trust", "federal-ready?", "security gap analysis",
  "what's needed before an ATO", "harden for gov deployment".

## Frameworks to assess against
- **NIST SP 800-53 Rev 5** — control families (AC, IA, AU, SC, SI, CM, CA, RA, SR).
- **OMB M-22-09** — Federal Zero Trust Strategy (authenticate/authorize at the
  app layer; don't trust network location).
- **CISA Zero Trust Maturity Model v2** — five pillars: Identity, Devices,
  Networks, Applications & Workloads, Data.
- **FedRAMP Low/Moderate** baseline expectations; **FIPS 140-3** for crypto;
  **Section 508 / WCAG 2.1 AA** for the UI.

## Procedure

1. **Inventory the system** — identify the app tier, data handled and whether
   it is persisted (PII?), the trust boundary, outbound dependencies, and how
   secrets are supplied.

2. **Walk the control checklist** and mark each ✅ present / ⚠️ partial /
   ❌ missing with file evidence:

   | Area (control) | What to look for |
   |---|---|
   | Access control (AC-3/AC-6) | Auth gate on APIs; non-root container; least privilege |
   | Identity (IA-2) | Token/SSO/MFA; nothing trusted by network position alone |
   | Boundary (AC-4/SC-7) | Default-deny network policy; CORS allow-list; not public-facing |
   | Audit (AU-2/AU-3/AU-9) | Structured logs w/ correlation id; metadata only; tamper-evident pipeline |
   | DoS (SC-5) | Rate limiting; request/size/batch caps |
   | Transit (SC-8) | TLS at boundary; HSTS; FIPS-validated modules in prod |
   | Active code (SC-18) | CSP; X-Frame-Options; nosniff |
   | Isolation (SC-39/CM-7) | Read-only root FS; caps dropped; no-new-privileges; minimal image |
   | Input validation (SI-10/SI-11) | Type/size/schema checks; safe error messages |
   | Monitoring (CA-7) | Health/readiness probes; logs feed monitoring |
   | Supply chain (RA-5/SA-11/SR) | Pinned deps; image + dependency scanning in CI |
   | Data/privacy | Minimization; retention schedule; PIA/SORN if PII retained |
   | Accessibility (508) | Contrast, keyboard nav, labeled controls |

3. **Map to the five ZTMM pillars** and note maturity (Traditional → Initial →
   Advanced → Optimal) for each.

4. **Name the organizational gaps** that code cannot close: SSP/POA&M, personnel
   (PS), physical (PE), contingency (CP), incident-response program (IR),
   FedRAMP-authorized hosting + model endpoint, 3PAO assessment.

5. **Output**:
   - a findings table (control → status → evidence),
   - a prioritized "before ATO" gap list,
   - quick wins vs. organizational/process items,
   - an explicit disclaimer that this is readiness, not authorization.

## Hardening defaults to recommend
Non-root + read-only container, all caps dropped; auth required on every API;
default-deny egress (remove commercial-cloud egress for air-gapped enclaves and
use a FedRAMP-authorized in-boundary model endpoint); secrets only from a
managed secret store; security headers + HSTS; rate limiting at the gateway;
image and dependency scanning gated in CI.
