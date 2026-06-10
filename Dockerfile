# Hardened multi-stage build for federal deployment.
# - Pinned slim base, no build toolchain in the final image (attack-surface ↓)
# - Runs as a non-root, non-privileged user (NIST 800-53 AC-6, CM-7)
# - No secrets baked in; all config via environment / mounted secrets
FROM python:3.14-slim AS build
WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

FROM python:3.14-slim AS runtime
# Fonts so the sample-label generator renders (dev convenience; harmless in prod).
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin appuser
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY --chown=appuser:appuser . .
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEPLOYMENT_ENV=production \
    AUDIT_LOG_ENABLED=true \
    ENABLE_HSTS=true \
    PORT=8000
USER 10001
EXPOSE 8000
# Liveness for orchestrators that honor HEALTHCHECK
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,os,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/api/health'%os.environ.get('PORT','8000')).status==200 else 1)"
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
