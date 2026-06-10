# Security Policy

## Posture summary

This service is built defense-in-depth and "secure by configuration": the same
image runs open in demo and fully hardened in production purely via environment
variables. See `COMPLIANCE.md` for the NIST 800-53 and Zero Trust mapping.

Implemented application-tier controls:
- Optional bearer-token authentication gate on all `/api/*` endpoints.
- Strict security response headers (CSP, HSTS, `X-Frame-Options: DENY`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `Permissions-Policy`).
- Per-client rate limiting with `429` + `Retry-After`.
- Structured JSON audit logging with a per-request correlation id; **no**
  request bodies, label images, or form values are logged.
- Input validation: content-type allow-list, real image-decode check, size and
  batch caps, schema validation.
- User-safe error messages; internal errors are logged, never returned to the
  caller.

## Secure configuration for production

Set at minimum:
```
DEPLOYMENT_ENV=production
REQUIRE_AUTH=true
API_TOKENS=<rotate via secret store>
RATE_LIMIT_ENABLED=true
AUDIT_LOG_ENABLED=true
ENABLE_HSTS=true          # only behind TLS
CORS_ALLOW_ORIGINS=<your UI origin>
```
Inject `ANTHROPIC_API_KEY` and `API_TOKENS` from the platform secret store
(AWS Secrets Manager / Azure Key Vault / GCP Secret Manager). Never commit
secrets; `.env` is git-ignored.

## Data handling

No persistence. Images and application data are processed in memory and
discarded after the response. No cookies or client storage.

## Dependencies & supply chain

Dependencies are version-pinned in `requirements.txt`. Scan the built image
(Trivy/Grype) and run dependency SCA in CI before release. Pin the image by
digest in production manifests.

## Reporting a vulnerability

This is a prototype/proof-of-concept. In a deployed federal context, route
reports through the agency's vulnerability disclosure program (per CISA BOD
20-01) and the system's security point of contact. Do not file sensitive
details in a public issue tracker.

> 📊 **Diagrams:** see [docs/DIAGRAMS.md](docs/DIAGRAMS.md) for all 8 architecture & flow charts (request flow, verification logic, batch, Zero Trust topology, end-user flow, analytics pipeline, agent architecture, records data model).
