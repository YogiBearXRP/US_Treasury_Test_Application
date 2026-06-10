"""Application configuration, read from environment variables.

All security-relevant behavior is configurable so the same image can run
in dev (open, demo mode) and in a hardened federal environment (auth
required, strict CORS, audit logging) with no code changes — only env vars.
This supports the "secure by configuration" expectation of a Zero Trust
deployment (OMB M-22-09).
"""
import os


def _bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


# --- Anthropic API ---------------------------------------------------------
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
# Haiku by default: fastest vision-capable model, keeps us under the
# 5-second budget that killed the previous vendor pilot.
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-haiku-4-5-20251001")

# Extractor backend: "claude" (real) or "mock" (deterministic, for tests/demo)
EXTRACTOR = os.environ.get("EXTRACTOR", "claude")

# --- Image constraints -----------------------------------------------------
MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", 10 * 1024 * 1024))  # 10 MB
MAX_IMAGE_DIMENSION = int(os.environ.get("MAX_IMAGE_DIMENSION", 1568))  # px, downscale above this
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}

# --- Batch limits ----------------------------------------------------------
MAX_BATCH_SIZE = int(os.environ.get("MAX_BATCH_SIZE", 50))
BATCH_CONCURRENCY = int(os.environ.get("BATCH_CONCURRENCY", 5))

# Per-request extraction timeout (seconds)
EXTRACTION_TIMEOUT = float(os.environ.get("EXTRACTION_TIMEOUT", 20.0))

# --- Zero Trust / federal security controls --------------------------------
# Access control (NIST 800-53 AC-3, IA-2). When REQUIRE_AUTH is on, every
# /api/* call (except health) must present a valid bearer token. In a real
# deployment this sits behind an agency IdP / API gateway doing mTLS + SSO;
# this token check is defense-in-depth at the app tier.
REQUIRE_AUTH = _bool("REQUIRE_AUTH", False)
# Comma-separated list of accepted bearer tokens (rotate via secrets store).
API_TOKENS = {t.strip() for t in os.environ.get("API_TOKENS", "").split(",") if t.strip()}

# CORS allow-list (SC-7 boundary protection). Empty = same-origin only.
CORS_ALLOW_ORIGINS = [o.strip() for o in os.environ.get("CORS_ALLOW_ORIGINS", "").split(",") if o.strip()]

# Rate limiting (SC-5 denial-of-service protection). Requests per window/IP.
RATE_LIMIT_REQUESTS = int(os.environ.get("RATE_LIMIT_REQUESTS", 60))
RATE_LIMIT_WINDOW_SECONDS = int(os.environ.get("RATE_LIMIT_WINDOW_SECONDS", 60))
RATE_LIMIT_ENABLED = _bool("RATE_LIMIT_ENABLED", True)

# Structured JSON audit logging (AU-2, AU-3). On in production.
AUDIT_LOG_ENABLED = _bool("AUDIT_LOG_ENABLED", True)

# Send HSTS header (SC-8). Enable only when served over TLS.
ENABLE_HSTS = _bool("ENABLE_HSTS", False)

# Informational banner shown to operators / scanners.
DEPLOYMENT_ENV = os.environ.get("DEPLOYMENT_ENV", "development")

# Analytics (opt-in). Records ONLY decision metadata, never PII (see analytics.py).
ANALYTICS_ENABLED = _bool("ANALYTICS_ENABLED", False)

# Demo seed: when ANALYTICS_ENABLED, pre-populate the analytics store with a few
# synthetic outcomes at startup so the Insights tab renders on a fresh demo URL.
DEMO_SEED = _bool("DEMO_SEED", False)

# --- Rate-limit backend (SC-5) ---------------------------------------------
# When set, rate limiting uses a shared Redis store so limits hold across
# replicas. Empty = per-process in-memory limiter. e.g. redis://redis:6379/0
REDIS_URL = os.environ.get("REDIS_URL", "")

# --- Gateway-enforced identity (AC-3/IA-2) ---------------------------------
# In production the app sits behind a gateway doing SSO + mTLS, which forwards
# the verified principal in a header. Only trust it when explicitly enabled.
TRUST_FORWARDED_IDENTITY = _bool("TRUST_FORWARDED_IDENTITY", False)
IDENTITY_HEADER = os.environ.get("IDENTITY_HEADER", "X-Forwarded-User")

# --- Bedrock (FedRAMP-authorized in-boundary inference) --------------------
# EXTRACTOR=bedrock routes vision calls to Claude via AWS Bedrock instead of
# the commercial API, keeping inference inside the authorization boundary.
BEDROCK_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "anthropic.claude-3-5-haiku-20241022-v1:0")
AWS_REGION = os.environ.get("AWS_REGION", "us-gov-west-1")

# --- Determination records (opt-in persistence) ----------------------------
# Default "none" keeps the system PII-free. "sqlite" persists determination
# records for retrieval/audit; requires the governance steps in RETENTION.md.
RECORDS_BACKEND = os.environ.get("RECORDS_BACKEND", "none")
RECORDS_DB_PATH = os.environ.get("RECORDS_DB_PATH", "/tmp/ttb_records.sqlite3")
RECORDS_RETENTION_DAYS = int(os.environ.get("RECORDS_RETENTION_DAYS", 90))

# --- Ledger anchoring (tamper-evident determination provenance) ------------
# Anchors a SHA-256 hash of each determination (never PII) to an append-only
# ledger. "none" disabled (default); "local" = SQLite linked hash chain.
# Production: AWS QLDB verifiable ledger or Hyperledger Fabric — see docs/BLOCKCHAIN.md.
LEDGER_BACKEND = os.environ.get("LEDGER_BACKEND", "none")
LEDGER_DB_PATH = os.environ.get("LEDGER_DB_PATH", "/tmp/ttb_ledger.sqlite3")
