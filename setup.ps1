# One-command setup for the TTB Label Verifier (Windows PowerShell).
#   ./setup.ps1
# Then:  .\.venv\Scripts\Activate.ps1 ; $env:EXTRACTOR="mock" ; ttb-verifier
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "==> Creating virtual environment (.venv)"
python -m venv .venv
& .\.venv\Scripts\Activate.ps1

Write-Host "==> Installing the app (editable) + dev extras"
python -m pip install --upgrade pip | Out-Null
pip install -e ".[dev]"

Write-Host "==> Generating sample label images"
python scripts/generate_test_labels.py test_labels

Write-Host "==> Running the test suite"
pytest -q

Write-Host ""
Write-Host "Setup complete." -ForegroundColor Green
Write-Host 'Offline demo:  $env:EXTRACTOR="mock"; ttb-verifier   then open http://localhost:8000'
Write-Host 'Real model:    $env:ANTHROPIC_API_KEY="sk-ant-..."; ttb-verifier'
