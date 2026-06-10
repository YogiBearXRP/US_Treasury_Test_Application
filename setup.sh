#!/usr/bin/env bash
# One-command setup for the TTB Label Verifier.
#   ./setup.sh           # create venv, install, generate samples, run tests
# Then:  source .venv/bin/activate && ttb-verifier   (or: uvicorn app.main:app)
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
echo "==> Creating virtual environment (.venv)"
"$PY" -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate

echo "==> Installing the app (editable) + dev extras"
pip install --upgrade pip >/dev/null
pip install -e ".[dev]"

echo "==> Generating sample label images (for offline demo + tests)"
python scripts/generate_test_labels.py test_labels

echo "==> Running the test suite"
pytest -q

cat <<'MSG'

✅ Setup complete.

Run it (offline demo, no API key):
    source .venv/bin/activate
    EXTRACTOR=mock ttb-verifier            # or: EXTRACTOR=mock uvicorn app.main:app --reload
    open http://localhost:8000

Run it with the real model:
    export ANTHROPIC_API_KEY=sk-ant-...
    ttb-verifier
MSG
