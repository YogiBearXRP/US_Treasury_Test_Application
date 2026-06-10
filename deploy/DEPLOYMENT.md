# Deployment Guide

The application ships as a single hardened container image and runs unchanged
on any cloud. All behavior is controlled by environment variables, so the
*same* image is used for local demo, staging, and a hardened federal
production enclave — only the configuration differs.

## 1. Build the image

```bash
docker build -t ttb-label-verifier:1.1.0 .
```

The build is multi-stage and the runtime image:
- runs as a **non-root** user (uid 10001),
- contains **no build toolchain** and **no secrets**,
- declares a `HEALTHCHECK` against `/api/health`.

## 2. Configuration (environment variables)

| Variable | Prod value | Purpose / control |
|---|---|---|
| `ANTHROPIC_API_KEY` | *(secret)* | Vision API key — inject from the platform secret store |
| `EXTRACTOR` | `claude` | `mock` only for offline demo/CI |
| `REQUIRE_AUTH` | `true` | Bearer-token gate on `/api/*` (AC-3, IA-2) |
| `API_TOKENS` | *(secret)* | Comma-separated accepted tokens; rotate via secret store |
| `CORS_ALLOW_ORIGINS` | your UI origin | Boundary protection (SC-7) |
| `RATE_LIMIT_ENABLED` | `true` | DoS protection (SC-5) |
| `AUDIT_LOG_ENABLED` | `true` | Structured JSON audit log (AU-2/AU-3) |
| `ENABLE_HSTS` | `true` | Only when TLS-terminated (SC-8) |
| `DEPLOYMENT_ENV` | `production` | Tag in audit records |

Never pass secrets on the command line or in source. Use AWS Secrets Manager,
Azure Key Vault, or GCP Secret Manager and reference them at deploy time.

## 3. Platform targets

All three follow the same shape: push the image to the agency's hardened
registry, then run it behind the agency **API gateway / ingress** that does
TLS termination, WAF, and SSO/mTLS. The app never faces the public internet
directly.

**Local / single host**
```bash
ANTHROPIC_API_KEY=sk-... API_TOKENS=$(openssl rand -hex 24) docker compose up
```

**Kubernetes (EKS GovCloud / AKS Gov / GKE)**
```bash
kubectl create secret generic ttb-verifier-secrets \
  --from-literal=anthropic-api-key=sk-... \
  --from-literal=api-tokens=$(openssl rand -hex 24)
kubectl apply -f deploy/k8s/deployment.yaml
kubectl apply -f deploy/k8s/networkpolicy.yaml   # default-deny Zero Trust
```
The Deployment satisfies the **Restricted** Pod Security Standard (non-root,
read-only root FS, all capabilities dropped, seccomp RuntimeDefault). Put it
behind an ingress controller with TLS and your IdP.

**Serverless containers (Cloud Run / Azure Container Apps / AWS App Runner)**
Point the service at the image, set the env vars above, bind the secrets, and
require authenticated invocation. These platforms terminate TLS for you.

**Terraform** — see `deploy/terraform/` for a cloud-agnostic skeleton.

## 4. Air-gapped / fully in-boundary note

The only outbound dependency is the Anthropic API over HTTPS. In an enclave
that forbids commercial-cloud egress, remove the `:443` egress rule in the
NetworkPolicy and point `EXTRACTOR` at an in-boundary, FedRAMP-authorized model
endpoint (e.g. Claude via AWS Bedrock in GovCloud) by swapping the extractor
backend — the verification engine and UI are unchanged. See COMPLIANCE.md.

> 📊 **Diagrams:** see [../docs/DIAGRAMS.md](../docs/DIAGRAMS.md) — diagram #4 is the Zero Trust deployment topology.
