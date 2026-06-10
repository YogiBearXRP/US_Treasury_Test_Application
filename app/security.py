"""Zero Trust security layer: middleware and dependencies.

Implements defense-in-depth controls at the application tier. In a federal
deployment these COMPLEMENT (never replace) the boundary: an agency API
gateway / service mesh performs the PRIMARY identity controls — TLS, SSO/MFA,
and mTLS — and forwards the verified principal to the app. This module:
  - consumes and audits that gateway-verified identity (AC-3/IA-2/AU-3),
  - keeps a bearer-token check as a secondary, defense-in-depth control,
  - emits structured audit records, security headers, and rate limiting.
Mapping to NIST SP 800-53 Rev 5 is noted inline and in COMPLIANCE.md.
"""
import hmac
import json
import logging
import time
import uuid

from fastapi import Header, HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from . import config
from .ratelimit import get_rate_limiter

audit_logger = logging.getLogger("audit")


def principal_from_request(request: Request) -> str:
    """Resolve the authenticated principal.

    When TRUST_FORWARDED_IDENTITY is on (i.e. the app sits behind a gateway that
    has already performed SSO/mTLS), trust the gateway-set identity header. The
    header is only honored in that mode, so a client cannot spoof it when the
    app is exposed without a gateway."""
    if config.TRUST_FORWARDED_IDENTITY:
        who = request.headers.get(config.IDENTITY_HEADER)
        if who:
            return who.strip()
        return "gateway-unidentified"
    return "anonymous"


# --- AU-2/AU-3: structured audit logging -----------------------------------
class AuditLogMiddleware(BaseHTTPMiddleware):
    """Emit one structured JSON audit record per request, with a correlation id
    and the authenticated principal. No request bodies or label content are
    logged (PII minimization, NIST 800-53 AU-3) — only metadata."""

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = request_id
        request.state.principal = principal_from_request(request)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            self._emit(request, request_id, 500, time.perf_counter() - started)
            raise
        response.headers["X-Request-ID"] = request_id
        if config.AUDIT_LOG_ENABLED and request.url.path.startswith("/api"):
            self._emit(request, request_id, response.status_code,
                       time.perf_counter() - started)
        return response

    @staticmethod
    def _emit(request: Request, request_id: str, status: int, elapsed: float) -> None:
        record = {
            "event": "api_request",
            "request_id": request_id,
            "principal": getattr(request.state, "principal", "anonymous"),
            "method": request.method,
            "path": request.url.path,
            "status": status,
            "duration_ms": round(elapsed * 1000, 1),
            "client": request.client.host if request.client else None,
            "user_agent": request.headers.get("user-agent", ""),
            "env": config.DEPLOYMENT_ENV,
        }
        audit_logger.info(json.dumps(record))


# --- SC-8/SC-18: security response headers ---------------------------------
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)
        h = response.headers
        h["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self'; base-uri 'none'; form-action 'self'; "
            "frame-ancestors 'none'"
        )
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "no-referrer"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        if config.ENABLE_HSTS:
            h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains; preload"
        return response


# --- SC-5: rate limiting (pluggable backend: in-memory or shared Redis) -----
class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not config.RATE_LIMIT_ENABLED or not request.url.path.startswith("/api"):
            return await call_next(request)
        client = request.client.host if request.client else "unknown"
        allowed, retry_after = await get_rate_limiter().check(client)
        if not allowed:
            return JSONResponse(
                {"detail": "Rate limit exceeded. Please slow down."},
                status_code=429, headers={"Retry-After": str(retry_after)})
        return await call_next(request)


# --- AC-3/IA-2: bearer-token access control (defense-in-depth) --------------
async def require_token(authorization: str = Header(default="")) -> None:
    """Secondary access control. The PRIMARY control is the gateway (SSO + mTLS);
    this token check is defense-in-depth at the app tier. No-op when REQUIRE_AUTH
    is off (dev/demo). Tokens are compared in constant time."""
    if not config.REQUIRE_AUTH:
        return
    if not config.API_TOKENS:
        raise HTTPException(503, "Authentication is required but no tokens are configured.")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Missing or malformed Authorization header.")
    if not any(hmac.compare_digest(token, t) for t in config.API_TOKENS):
        raise HTTPException(403, "Invalid access token.")
