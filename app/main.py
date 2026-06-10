"""FastAPI application: single-label and batch verification endpoints.

Security middleware (audit logging, security headers, rate limiting) and an
optional bearer-token gate are layered on per the Zero Trust posture
described in COMPLIANCE.md. All security behavior is env-configurable so the
same image runs open in demo and hardened in production.
"""
import asyncio
import json
from contextlib import asynccontextmanager
import logging
import time
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from . import config
from .barcode import decode_barcode
from .extraction import ExtractionError, get_extractor
from .models import ApplicationData, BatchItemResult, VerificationResult
from . import analytics
from . import records
from . import ledger
from .security import (
    AuditLogMiddleware,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
    require_token,
)
from .verification import verify

logging.basicConfig(level=logging.INFO,
                    format='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":%(message)s}')
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if config.DEMO_SEED:
        analytics.seed_demo()
    yield


app = FastAPI(title="TTB Label Verifier", version="1.2.0",
              description="AI-assisted alcohol label compliance verification (prototype).",
              lifespan=lifespan)

# Middleware order matters: headers outermost, then rate limit, then audit.
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(AuditLogMiddleware)
if config.CORS_ALLOW_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ALLOW_ORIGINS,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

STATIC_DIR = Path(__file__).parent / "static"


@app.get("/api/health")
async def health() -> dict:
    """Liveness/readiness probe (CA-7 continuous monitoring). Unauthenticated
    by design so orchestrators can probe it; reveals no sensitive data."""
    return {
        "status": "ok",
        "version": app.version,
        "env": config.DEPLOYMENT_ENV,
        "extractor": config.EXTRACTOR,
        "model": config.CLAUDE_MODEL,
        "auth_required": config.REQUIRE_AUTH,
    }


def _validate_upload(upload: UploadFile, data: bytes) -> None:
    if not data:
        raise HTTPException(400, f"'{upload.filename}' is empty.")
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(400,
            f"'{upload.filename}' is larger than "
            f"{config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB. Please upload a smaller image.")
    if upload.content_type and upload.content_type not in config.ALLOWED_CONTENT_TYPES:
        raise HTTPException(400,
            f"'{upload.filename}' is a {upload.content_type} file. "
            f"Please upload a JPEG, PNG, WebP, or GIF image.")


async def _verify_one(application: ApplicationData, image_bytes: bytes,
                      media_type: str) -> VerificationResult:
    started = time.perf_counter()
    extractor = get_extractor()
    extracted = await extractor.extract(image_bytes, media_type)
    # Decode the label's barcode only when the agent gave a UPC to check against,
    # and only if the extractor didn't already supply one (the mock reads it from
    # embedded metadata). Keeps the dedicated decoder off the hot path otherwise.
    if application.upc and application.upc.strip() and not extracted.barcode:
        extracted.barcode = decode_barcode(image_bytes)
    result = verify(application, extracted)
    result.processing_seconds = round(time.perf_counter() - started, 2)
    analytics.store.record(result)
    payload = {
        "overall": result.overall,
        "legible": result.legible,
        "processing_seconds": result.processing_seconds,
        "fields": [f.model_dump() for f in result.fields],
    }
    rstore = records.get_store()
    if rstore.enabled():
        result.record_id = rstore.save(payload)
    lstore = ledger.get_ledger()
    if lstore.enabled():
        result.record_hash = ledger.canonical_hash(payload)
        key = result.record_id or result.record_hash
        result.ledger_anchor = lstore.anchor(
            key, result.record_hash,
            {"model_id": config.CLAUDE_MODEL, "app_version": app.version,
             "overall": result.overall.value})
    return result


@app.post("/api/verify", response_model=VerificationResult,
          dependencies=[Depends(require_token)])
async def verify_label(
    image: UploadFile = File(...),
    brand_name: str = Form(...),
    class_type: Optional[str] = Form(None),
    alcohol_content: Optional[str] = Form(None),
    net_contents: Optional[str] = Form(None),
    upc: Optional[str] = Form(None),
):
    data = await image.read()
    _validate_upload(image, data)
    application = ApplicationData(
        brand_name=brand_name, class_type=class_type,
        alcohol_content=alcohol_content, net_contents=net_contents, upc=upc)
    try:
        return await _verify_one(application, data, image.content_type or "image/jpeg")
    except ExtractionError as exc:
        raise HTTPException(422, str(exc))


@app.post("/api/verify-batch", dependencies=[Depends(require_token)])
async def verify_batch(
    images: list[UploadFile] = File(...),
    applications: str = Form(...),  # JSON: {filename: {brand_name, class_type, ...}}
):
    if len(images) > config.MAX_BATCH_SIZE:
        raise HTTPException(400,
            f"Batch is limited to {config.MAX_BATCH_SIZE} labels at a time "
            f"(you sent {len(images)}).")
    try:
        app_map = json.loads(applications)
        assert isinstance(app_map, dict)
    except (json.JSONDecodeError, AssertionError):
        raise HTTPException(400, "'applications' must be a JSON object keyed by filename.")

    semaphore = asyncio.Semaphore(config.BATCH_CONCURRENCY)

    async def process(upload: UploadFile) -> BatchItemResult:
        name = upload.filename or "unnamed"
        try:
            raw = app_map.get(name)
            if raw is None:
                return BatchItemResult(filename=name, ok=False,
                    error="No application data was provided for this file.")
            application = ApplicationData(**raw)
            if (upload.content_type and
                    upload.content_type not in config.ALLOWED_CONTENT_TYPES):
                return BatchItemResult(filename=name, ok=False,
                    error=f"Unsupported file type ({upload.content_type}). "
                          "Use JPEG, PNG, WebP, or GIF.")
            # Read and process under the semaphore so memory use is bounded
            # to BATCH_CONCURRENCY files at a time, not the whole batch.
            async with semaphore:
                data = await upload.read()
                if not data:
                    return BatchItemResult(filename=name, ok=False, error="File is empty.")
                if len(data) > config.MAX_UPLOAD_BYTES:
                    return BatchItemResult(filename=name, ok=False,
                        error=f"File exceeds {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")
                result = await _verify_one(application, data,
                                           upload.content_type or "image/jpeg")
            return BatchItemResult(filename=name, ok=True, result=result)
        except ValidationError as exc:
            return BatchItemResult(filename=name, ok=False,
                error=f"Application data is invalid: {exc.errors()[0].get('msg', 'bad value')}")
        except ExtractionError as exc:
            return BatchItemResult(filename=name, ok=False, error=str(exc))
        except Exception:
            logger.exception("Unexpected error processing %s", name)
            return BatchItemResult(filename=name, ok=False,
                error="Unexpected error while processing this label.")

    results = await asyncio.gather(*(process(u) for u in images))
    return JSONResponse([r.model_dump() for r in results])


@app.get("/api/analytics/summary", dependencies=[Depends(require_token)])
async def analytics_summary() -> dict:
    """Aggregate, metadata-only verification metrics (AU-3 safe). 404 when
    analytics is disabled so the surface doesn't exist unless turned on."""
    if not config.ANALYTICS_ENABLED:
        raise HTTPException(404, "Analytics is not enabled on this deployment.")
    return analytics.store.summary()


@app.get("/api/analytics/insight", dependencies=[Depends(require_token)])
async def analytics_insight() -> dict:
    """AI-generated, plain-language leadership briefing over the aggregate
    metrics. Falls back to a deterministic summary offline / without a key."""
    if not config.ANALYTICS_ENABLED:
        raise HTTPException(404, "Analytics is not enabled on this deployment.")
    summary = analytics.store.summary()
    insight = await analytics.generate_ai_insight(summary)
    return {"summary": summary, "insight": insight}


@app.get("/api/ledger/integrity", dependencies=[Depends(require_token)])
async def ledger_integrity() -> dict:
    """Verify the whole ledger chain — proves no past entry was altered.
    Declared before the parameterized route so 'integrity' is not captured as an id."""
    lstore = ledger.get_ledger()
    if not lstore.enabled():
        raise HTTPException(404, "Ledger anchoring is not enabled on this deployment.")
    intact, count = lstore.verify_chain()
    return {"intact": intact, "entries": count}


@app.get("/api/ledger/{record_id}", dependencies=[Depends(require_token)])
async def ledger_entry(record_id: str) -> dict:
    """Return the tamper-evident ledger anchor for a determination. 404 unless
    ledger anchoring is enabled and an entry exists. Contains only a hash."""
    lstore = ledger.get_ledger()
    if not lstore.enabled():
        raise HTTPException(404, "Ledger anchoring is not enabled on this deployment.")
    entry = lstore.get(record_id)
    if not entry:
        raise HTTPException(404, "No ledger anchor for that id.")
    return entry


@app.get("/api/records/{record_id}/verify", dependencies=[Depends(require_token)])
async def verify_record(record_id: str) -> dict:
    """Prove a retained determination is unaltered: re-hash the stored record and
    compare it to its ledger anchor. Requires BOTH records persistence and ledger
    anchoring to be enabled."""
    rstore = records.get_store()
    lstore = ledger.get_ledger()
    if not rstore.enabled() or not lstore.enabled():
        raise HTTPException(404, "Record verification requires both persistence and ledger anchoring.")
    rec = rstore.get(record_id)
    if not rec:
        raise HTTPException(404, "Record not found.")
    payload = {k: v for k, v in rec.items() if not k.startswith("_")}
    recomputed = ledger.canonical_hash(payload)
    entry = lstore.get(record_id)
    chain_ok, _ = lstore.verify_chain()
    verified = bool(entry) and entry["record_hash"] == recomputed and chain_ok
    return {
        "record_id": record_id,
        "verified": verified,
        "recomputed_hash": recomputed,
        "anchored_hash": entry["record_hash"] if entry else None,
        "chain_intact": chain_ok,
    }


@app.get("/api/records/{record_id}", dependencies=[Depends(require_token)])
async def get_record(record_id: str) -> dict:
    """Retrieve a retained determination record by id. 404 unless persistence is
    enabled (RECORDS_BACKEND=sqlite) AND the id exists. Auth-gated (AC-3)."""
    store = records.get_store()
    if not store.enabled():
        raise HTTPException(404, "Determination persistence is not enabled on this deployment.")
    rec = store.get(record_id)
    if not rec:
        raise HTTPException(404, "Record not found (it may have passed its retention period).")
    return rec


@app.post("/api/scan-barcode", dependencies=[Depends(require_token)])
async def scan_barcode(image: UploadFile = File(...)) -> dict:
    """Decode a UPC/EAN barcode from an uploaded frame. Used by the browser
    'Scan' control as a fallback when the native BarcodeDetector API isn't
    available, so an agent can capture the product barcode with a camera.
    Returns {barcode: <digits> | null}; never raises on a missing barcode."""
    data = await image.read()
    _validate_upload(image, data)
    return {"barcode": decode_barcode(data)}


# Demo sample labels bundled with the app so reviewers can test instantly.
SAMPLE_LABELS = [
    {"filename": "old_tom_compliant.png", "title": "Compliant + UPC match (should PASS)",
     "application": {"brand_name": "OLD TOM DISTILLERY",
                     "class_type": "Kentucky Straight Bourbon Whiskey",
                     "alcohol_content": "45% Alc./Vol.", "net_contents": "750 mL",
                     "upc": "012345678905"}},
    {"filename": "old_tom_compliant.png", "title": "UPC mismatch (should FAIL)",
     "application": {"brand_name": "OLD TOM DISTILLERY",
                     "class_type": "Kentucky Straight Bourbon Whiskey",
                     "alcohol_content": "45% Alc./Vol.", "net_contents": "750 mL",
                     "upc": "012345678999"}},
    {"filename": "old_tom_abv_40.png", "title": "ABV mismatch (should FAIL)",
     "application": {"brand_name": "OLD TOM DISTILLERY",
                     "class_type": "Kentucky Straight Bourbon Whiskey",
                     "alcohol_content": "45% Alc./Vol.", "net_contents": "750 mL"}},
    {"filename": "old_tom_title_case_warning.png", "title": "Warning not all-caps (should FAIL)",
     "application": {"brand_name": "OLD TOM DISTILLERY",
                     "class_type": "Kentucky Straight Bourbon Whiskey",
                     "alcohol_content": "45% Alc./Vol.", "net_contents": "750 mL"}},
    {"filename": "stones_throw_caps.png", "title": "Case-only brand difference (should PASS)",
     "application": {"brand_name": "Stone's Throw", "class_type": "Straight Rye Whiskey",
                     "alcohol_content": "46.5% Alc./Vol.", "net_contents": "750 mL"}},
]


@app.get("/api/samples")
async def samples() -> list:
    """List bundled demo labels (image URL + prefilled application) so the UI
    can offer one-click 'Try a sample' testing on the deployed URL."""
    return [{**s, "image_url": f"/static/samples/{s['filename']}"} for s in SAMPLE_LABELS]


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
