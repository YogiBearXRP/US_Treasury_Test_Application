# TTB Label Verifier

An AI-powered prototype that checks alcohol beverage label artwork against the data an applicant submitted — the routine "does the number on the form match the number on the label" work that TTB compliance agents do by eye today.

Upload a label image and enter the application details (brand name, class/type, alcohol content, net contents). The app reads the label with Claude's vision model and returns a clear, field-by-field verdict in a few seconds, including a strict check of the mandatory Government Health Warning. It also handles batch uploads for peak-season volume.

> 📊 **Visual overview:** [docs/DIAGRAMS.md](docs/DIAGRAMS.md) has all 9 architecture & flow charts — request flow, verification logic, batch, Zero Trust deployment topology, end-user flow, AI analytics pipeline, agent architecture, records data model, and ledger anchoring.

## What it checks

| Field | How it's compared |
|---|---|
| **Brand name** | Text match, tolerant of capitalization and punctuation differences (so `STONE'S THROW` vs `Stone's Throw` passes), with near-misses flagged for human review |
| **Class / type** | Same tolerant text match |
| **Alcohol content** | Parses ABV from either side (`45`, `45% Alc./Vol.`, `90 Proof`) and compares numerically; flags ABV/proof inconsistencies |
| **Net contents** | Normalizes units to mL (`750 mL`, `0.75 L`, `12 FL OZ`) and compares |
| **UPC / barcode** | *Optional.* Decodes the UPC/EAN barcode printed on the label and cross-checks it against the UPC entered on the application; tolerant of formatting and EAN-13 framing, and flags an invalid check digit. Enter the UPC by hand or **scan it with your camera** |
| **Government Warning** | Strict, word-for-word check per 27 CFR 16.21; the `GOVERNMENT WARNING:` prefix must be in all capital letters. Pinpoints the first wrong word |

Each label gets an overall verdict of **Pass**, **Fail**, or **Needs Review**, with per-field detail.

## Setup (one command)

```bash
# macOS / Linux
./setup.sh
# Windows (PowerShell)
./setup.ps1
```
This creates a virtual environment, installs the package (`pip install -e ".[dev]"`),
generates the sample labels, and runs the test suite. Afterward:

```bash
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
EXTRACTOR=mock ttb-verifier        # offline demo, no API key -> http://localhost:8000
```

Prefer to do it by hand? See **Quick start** below.

## Quick start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2a. Run with no API key (offline demo / tests) using generated sample labels
python scripts/generate_test_labels.py            # writes ./test_labels/*.png
EXTRACTOR=mock uvicorn app.main:app --reload

# 2b. Or run for real with Claude vision
export ANTHROPIC_API_KEY=sk-ant-...               # (Windows: set ANTHROPIC_API_KEY=...)
uvicorn app.main:app --reload
```

Then open <http://localhost:8000>.

`EXTRACTOR=mock` runs the entire pipeline with no network and no API key by reading ground-truth fields embedded in the generated sample images — useful for demos, CI, and reviewers. `EXTRACTOR=claude` (the default) uses the real vision model.

## Running the tests

```bash
python scripts/generate_test_labels.py            # tests use these images
pytest -q
```

A comprehensive automated suite covers the verification logic (parsing, fuzzy matching, the warning check, overall-verdict rules) and the API (single + batch endpoints, error handling), all using the mock extractor so they need no API key.

## Proving the real vision path & the container

The automated suite uses a deterministic **mock** extractor (no key, no network),
so it proves the pipeline and the verification logic but not the live model. Two
helpers close that gap:

```bash
# 1. Make photo-realistic, imperfect test images (perspective, glare, blur, noise)
python scripts/generate_hard_labels.py            # -> test_labels_hard/

# 2. Run the REAL Claude vision path against them and get an accuracy read
ANTHROPIC_API_KEY=sk-ant-... EXTRACTOR=claude     python scripts/live_vision_check.py test_labels_hard/
```

`live_vision_check.py` prints what Claude extracted per image and, because the
generated images carry embedded ground truth, a field-by-field accuracy score —
an objective read on real-world performance before you submit or deploy.
(`generate_hard_labels.py` uses `numpy` for the perspective warp if present, and
degrades gracefully without it.)

**Container build verification.** The image contents are verified by replaying
the Dockerfile's steps — `pip install -r requirements.txt` into a fresh venv,
then booting with the exact `CMD` and running the verbatim `HEALTHCHECK` (returns
healthy). A real `docker build` requires a machine with Docker; do one before
deploying:

```bash
docker build -t ttb-label-verifier:1.2.0 .
docker run --rm -e EXTRACTOR=mock -p 8000:8000 ttb-label-verifier:1.2.0
curl localhost:8000/api/health
```

## Configuration

Copy `.env.example` to `.env`. All settings have sensible defaults; only `ANTHROPIC_API_KEY` is required for live extraction.

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Required for live AI extraction |
| `CLAUDE_MODEL` | `claude-haiku-4-5-20251001` | Vision model; Haiku chosen for speed |
| `EXTRACTOR` | `claude` | `mock` to run offline against generated labels |
| `MAX_UPLOAD_BYTES` | 10 MB | Per-image size cap |
| `MAX_BATCH_SIZE` | 50 | Labels per batch request |
| `BATCH_CONCURRENCY` | 5 | Concurrent extractions in a batch |

## Deployment (Render)

The repo includes `render.yaml` and a `Dockerfile`.

1. Push this repo to GitHub.
2. In Render: **New → Blueprint**, point it at the repo.
3. After the service is created, open its **Environment** tab and add `ANTHROPIC_API_KEY`.
4. Render serves the app at the provided URL; `/api/health` is the health check.

## Project layout

```
app/
  main.py           FastAPI endpoints (/api/verify, /api/verify-batch)
  verification.py   The comparison engine — pure, testable functions
  extraction.py     Claude vision + mock extractors (swappable)
  barcode.py        UPC/EAN decode (zxing-cpp, optional) + GTIN check-digit helpers
  models.py         Pydantic request/response models
  config.py         Environment-driven settings
  static/           Single-page frontend (HTML/CSS/vanilla JS)
scripts/
  generate_test_labels.py   Creates sample labels with embedded ground truth
tests/              Unit + API tests (no API key needed)
```

See **APPROACH.md** for the design decisions, how stakeholder feedback shaped the build, and known limitations.

## Federal deployment & compliance

This prototype is built to a federal Zero Trust posture and is portable across
clouds. It is **FedRAMP-ready, not FedRAMP-authorized** — an ATO is an agency
process; see `COMPLIANCE.md` for an honest scope statement and the control
mapping.

- **`SECURITY.md`** — security posture, secure-configuration cheat sheet.
- **`COMPLIANCE.md`** — NIST SP 800-53 Rev 5 control mapping, OMB M-22-09 /
  CISA ZTMM Zero Trust mapping, FedRAMP readiness and known gaps.
- **`docs/BLOCKCHAIN.md`** — opt-in tamper-evident ledger anchoring (hash-only) and the QLDB/Fabric production path.
- **`deploy/DEPLOYMENT.md`** — build the hardened image and deploy on any cloud
  (local, Kubernetes/EKS-AKS-GKE, serverless containers, air-gapped).
- **`deploy/k8s/`** — Restricted-PSS Deployment + default-deny NetworkPolicy.
- **`deploy/terraform/`** — cloud-agnostic IaC skeleton.
- **`docs/DIAGRAMS.md`** — all 9 architecture & flow charts (render on GitHub):
  request flow, verification logic, batch, Zero Trust topology, end-user flow,
  analytics pipeline, agent architecture, records data model, and ledger anchoring.

Security behavior is entirely env-driven (see `.env.example`): the same image
runs open for demo and fully hardened in production with no code change.

### Security controls (env-configurable)

| Variable | Prod | Control |
|---|---|---|
| `REQUIRE_AUTH` + `API_TOKENS` | on | Bearer-token gate (AC-3, IA-2) |
| `RATE_LIMIT_ENABLED` | on | DoS protection (SC-5) |
| `AUDIT_LOG_ENABLED` | on | Structured JSON audit log, metadata only (AU-2/AU-3) |
| `ENABLE_HSTS` | on (TLS) | Transit security (SC-8) |
| `CORS_ALLOW_ORIGINS` | UI origin | Boundary protection (SC-7) |

Security headers (CSP, `X-Frame-Options`, `nosniff`, `Referrer-Policy`),
non-root read-only container, and input validation are always on.

## Companion skills

Three installable skills (in `skills/`, also packaged as `.skill` bundles):
`ttb-label-qa` (run the QA loop), `fedramp-zero-trust-check` (compliance gap
analysis), and `portable-cloud-deploy` (generate hardened deploy artifacts).

## Analytics & AI insights (opt-in)

With `ANALYTICS_ENABLED=true`, the tool aggregates **metadata-only** decision
data (verdicts, per-field problem rates, latency, time                                                                                                                                                                                                                            