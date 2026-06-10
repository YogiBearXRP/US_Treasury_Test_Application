---
name: portable-cloud-deploy
description: Generate and validate portable, hardened deployment artifacts so a containerized service runs unchanged on any cloud (AWS GovCloud, Azure Government, GCP) under a Zero Trust posture. Use when the user asks to "make it deployable anywhere", "deploy to any cloud", "containerize it", "k8s manifests", "harden the Dockerfile", "make it cloud-agnostic", or "deploy under zero trust". Produces a multi-stage non-root Dockerfile, docker-compose, Restricted-PSS Kubernetes manifests with a default-deny NetworkPolicy, a Terraform skeleton, and a deploy guide.
---

# Portable, Hardened Cloud Deployment

Make a service deploy unchanged on any cloud, configured entirely by
environment variables, with a Zero Trust security posture. The principle:
**one hardened image, behavior controlled by config** — demo open, production
locked down, no code change.

## When to use
- "Deploy anywhere / any cloud", "cloud-agnostic", "containerize", "k8s
  manifests", "harden the Dockerfile", "deploy under Zero Trust".

## Artifacts to produce

1. **Multi-stage Dockerfile** (CM-7, AC-6, SC-39):
   - builder stage installs deps into a venv; runtime stage copies only the venv
     and app — no build toolchain in the final image;
   - create and run as a **non-root** user (e.g. uid 10001);
   - no secrets baked in; config via env;
   - `HEALTHCHECK` against the app's health endpoint;
   - run uvicorn/gunicorn with `--proxy-headers` so it sits behind a gateway.

2. **.dockerignore** — exclude `.git`, `.env`, tests, caches, docs, IaC state.

3. **docker-compose.yml** for single-host: `read_only: true`, `tmpfs: [/tmp]`,
   `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, healthcheck,
   secrets via env from the shell/`.env` (never committed).

4. **Kubernetes** (`deploy/k8s/`) to the **Restricted Pod Security Standard**:
   - `runAsNonRoot`, `readOnlyRootFilesystem`, `allowPrivilegeEscalation: false`,
     `capabilities.drop: [ALL]`, `seccompProfile: RuntimeDefault`,
     `automountServiceAccountToken: false`;
   - resource requests/limits; liveness + readiness probes;
   - `ClusterIP` Service only (front with ingress + TLS, never public);
   - config via ConfigMap, secrets via `secretKeyRef`;
   - a **default-deny NetworkPolicy** (SC-7/AC-4): allow ingress only from the
     ingress-gateway namespace; egress only DNS + HTTPS (remove HTTPS egress for
     air-gapped enclaves).

5. **Terraform skeleton** (`deploy/terraform/`) — cloud-agnostic: image pulled by
   digest from the agency registry, non-secret config as env, secrets from the
   platform secret store (Secrets Manager / Key Vault / Secret Manager), with
   commented ECS/Container Apps/Cloud Run variants.

6. **DEPLOYMENT.md** — build steps, the env-var table, and per-platform
   instructions (local, Kubernetes, serverless containers, air-gapped).

## Validation (always run before declaring done)
```bash
# YAML parses
python3 -c "import glob,yaml; [list(yaml.safe_load_all(open(f))) for f in glob.glob('deploy/k8s/*.yaml')+['docker-compose.yml']]" && echo "YAML OK"
# Dockerfile lints clean if hadolint is available
command -v hadolint >/dev/null && hadolint Dockerfile || echo "hadolint not installed (skip)"
# If Docker is available, build + health-probe the image
docker build -t svc:verify . && docker run -d --rm -e EXTRACTOR=mock -p 8099:8000 --name svc svc:verify \
  && sleep 4 && curl -fsS localhost:8099/api/health && docker stop svc
```

## Air-gapped / FedRAMP note
The only outbound dependency should be the model API over HTTPS. For enclaves
that forbid commercial-cloud egress, remove the `:443` egress allowance and
point the extractor at a FedRAMP-authorized in-boundary endpoint (e.g. Claude on
AWS Bedrock in GovCloud). Terminate TLS with FIPS 140-3 validated modules.
Pin images by digest in production. See the project's COMPLIANCE.md.
