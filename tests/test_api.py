"""API integration tests — run the full pipeline with the mock extractor
against generated test label images. No network, no API key."""
import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).parent.parent
LABEL_DIR = ROOT / "test_labels"


@pytest.fixture(scope="session", autouse=True)
def use_mock_extractor():
    import app.config as config
    config.EXTRACTOR = "mock"


@pytest.fixture(scope="session", autouse=True)
def test_labels():
    if not (LABEL_DIR / "old_tom_compliant.png").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_test_labels.py"),
                        str(LABEL_DIR)], check=True)
    return LABEL_DIR


@pytest.fixture()
def client():
    from app.main import app
    return TestClient(app)


OLD_TOM_FORM = {
    "brand_name": "OLD TOM DISTILLERY",
    "class_type": "Kentucky Straight Bourbon Whiskey",
    "alcohol_content": "45% Alc./Vol.",
    "net_contents": "750 mL",
}


def _post_single(client, image_name, form):
    with open(LABEL_DIR / image_name, "rb") as fh:
        return client.post("/api/verify", data=form,
                           files={"image": (image_name, fh, "image/png")})


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_compliant_label_passes(client):
    resp = _post_single(client, "old_tom_compliant.png", OLD_TOM_FORM)
    assert resp.status_code == 200
    body = resp.json()
    assert body["overall"] == "pass"
    assert all(f["verdict"] == "match" for f in body["fields"])


def test_abv_mismatch_fails(client):
    resp = _post_single(client, "old_tom_abv_40.png", OLD_TOM_FORM)
    body = resp.json()
    assert body["overall"] == "fail"
    abv = next(f for f in body["fields"] if f["field"] == "alcohol_content")
    assert abv["verdict"] == "mismatch"


def test_title_case_warning_fails(client):
    resp = _post_single(client, "old_tom_title_case_warning.png", OLD_TOM_FORM)
    body = resp.json()
    assert body["overall"] == "fail"
    assert any("capital" in i.lower() for i in body["warning_issues"])


def test_missing_warning_fails(client):
    resp = _post_single(client, "old_tom_missing_warning.png", OLD_TOM_FORM)
    body = resp.json()
    assert body["overall"] == "fail"
    warning = next(f for f in body["fields"] if f["field"] == "government_warning")
    assert warning["verdict"] == "missing"


def test_stones_throw_case_difference_passes(client):
    form = {"brand_name": "Stone's Throw", "class_type": "Straight Rye Whiskey",
            "alcohol_content": "46.5%", "net_contents": "750 mL"}
    resp = _post_single(client, "stones_throw_caps.png", form)
    body = resp.json()
    brand = next(f for f in body["fields"] if f["field"] == "brand_name")
    assert brand["verdict"] == "match"
    assert body["overall"] == "pass"


def test_missing_brand_name_is_422(client):
    form = dict(OLD_TOM_FORM)
    del form["brand_name"]
    resp = _post_single(client, "old_tom_compliant.png", form)
    assert resp.status_code == 422


def test_non_image_rejected_by_content_type(client):
    resp = client.post("/api/verify", data=OLD_TOM_FORM,
                       files={"image": ("notes.txt", b"not an image", "text/plain")})
    assert resp.status_code == 400
    assert "image" in resp.json()["detail"].lower()


def test_corrupt_image_rejected_cleanly(client):
    # Right content-type, but bytes are not a real image -> PIL fails -> 422.
    resp = client.post("/api/verify", data=OLD_TOM_FORM,
                       files={"image": ("fake.png", b"not really a png", "image/png")})
    assert resp.status_code == 422
    assert "image" in resp.json()["detail"].lower()


def test_empty_file_rejected(client):
    resp = client.post("/api/verify", data=OLD_TOM_FORM,
                       files={"image": ("empty.png", b"", "image/png")})
    assert resp.status_code == 400


def test_batch_mixed_results(client):
    files = []
    for name in ("old_tom_compliant.png", "old_tom_abv_40.png"):
        files.append(("images", (name, open(LABEL_DIR / name, "rb"), "image/png")))
    applications = {
        "old_tom_compliant.png": OLD_TOM_FORM,
        "old_tom_abv_40.png": OLD_TOM_FORM,
    }
    try:
        resp = client.post("/api/verify-batch", data={"applications": json.dumps(applications)},
                           files=files)
    finally:
        for _, (_, fh, _) in files:
            fh.close()
    assert resp.status_code == 200
    body = resp.json()
    by_name = {item["filename"]: item for item in body}
    assert by_name["old_tom_compliant.png"]["result"]["overall"] == "pass"
    assert by_name["old_tom_abv_40.png"]["result"]["overall"] == "fail"


def test_batch_missing_application_data_reports_per_file_error(client):
    with open(LABEL_DIR / "old_tom_compliant.png", "rb") as fh:
        resp = client.post("/api/verify-batch", data={"applications": "{}"},
                           files=[("images", ("old_tom_compliant.png", fh, "image/png"))])
    assert resp.status_code == 200
    item = resp.json()[0]
    assert item["ok"] is False
    assert "application data" in item["error"].lower()


def test_batch_bad_json_rejected(client):
    with open(LABEL_DIR / "old_tom_compliant.png", "rb") as fh:
        resp = client.post("/api/verify-batch", data={"applications": "not json"},
                           files=[("images", ("x.png", fh, "image/png"))])
    assert resp.status_code == 400


def test_frontend_served(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Label Verifier" in resp.text


def test_samples_endpoint_lists_bundled_labels(client):
    resp = client.get("/api/samples")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) >= 3
    first = body[0]
    assert first["image_url"].startswith("/static/samples/")
    assert "brand_name" in first["application"]


def test_field_results_include_cfr_reference(client):
    resp = _post_single(client, "old_tom_compliant.png", OLD_TOM_FORM)
    body = resp.json()
    assert all(f.get("cfr_reference") for f in body["fields"])
    assert body.get("legible") is True


# ---------------- barcode / UPC cross-check ----------------

def test_no_barcode_field_without_upc(client):
    resp = _post_single(client, "old_tom_compliant.png", OLD_TOM_FORM)
    body = resp.json()
    assert all(f["field"] != "barcode" for f in body["fields"])


def test_matching_upc_passes_with_barcode_match(client):
    form = dict(OLD_TOM_FORM, upc="012345678905")  # embedded in the generated label
    resp = _post_single(client, "old_tom_compliant.png", form)
    body = resp.json()
    bc = next(f for f in body["fields"] if f["field"] == "barcode")
    assert bc["verdict"] == "match"
    assert body["overall"] == "pass"


def test_mismatching_upc_fails(client):
    form = dict(OLD_TOM_FORM, upc="012345678999")
    resp = _post_single(client, "old_tom_compliant.png", form)
    body = resp.json()
    bc = next(f for f in body["fields"] if f["field"] == "barcode")
    assert bc["verdict"] == "mismatch"
    assert body["overall"] == "fail"


def test_scan_barcode_endpoint_decodes_label(client):
    pytest.importorskip("zxingcpp")
    with open(LABEL_DIR / "old_tom_compliant.png", "rb") as fh:
        resp = client.post("/api/scan-barcode",
                           files={"image": ("old_tom_compliant.png", fh, "image/png")})
    assert resp.status_code == 200
    digits = (resp.json().get("barcode") or "").lstrip("0")
    assert digits == "12345678905"
