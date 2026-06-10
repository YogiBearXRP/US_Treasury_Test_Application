"""Tests for the UPC/barcode cross-check: pure comparison logic, the
verify() integration (field appears only when a UPC is supplied), and the
zxing decode round-trip against a generated label."""
import pytest

from app.barcode import (
    gtin_check_digit_valid,
    normalize_upc,
    upc_equivalent,
)
from app.models import ApplicationData, ExtractedLabel
from app.verification import (
    GOVERNMENT_WARNING_TEXT,
    compare_barcode,
    verify,
)
from app.models import OverallVerdict, Verdict


# ---------------- helpers ----------------

@pytest.mark.parametrize("raw,expected", [
    ("0 12345 67890 5", "012345678905"),
    ("012345678905", "012345678905"),
    ("UPC: 0-12345-67890-5", "012345678905"),
    (None, ""),
    ("", ""),
])
def test_normalize_upc(raw, expected):
    assert normalize_upc(raw) == expected


@pytest.mark.parametrize("digits,valid", [
    ("012345678905", True),    # valid UPC-A
    ("0012345678905", True),   # same as EAN-13 with leading zero
    ("012345678900", False),   # wrong check digit
    ("12345", False),          # wrong length
    ("abcdefghijkl", False),   # non-numeric
])
def test_gtin_check_digit(digits, valid):
    assert gtin_check_digit_valid(digits) is valid


def test_upc_equivalent_tolerates_leading_zero():
    assert upc_equivalent("012345678905", "0012345678905")  # UPC-A vs EAN-13 framing
    assert not upc_equivalent("012345678905", "012345678999")
    assert not upc_equivalent("", "012345678905")


# ---------------- compare_barcode ----------------

def test_barcode_match():
    r = compare_barcode("012345678905", "012345678905")
    assert r.verdict == Verdict.MATCH


def test_barcode_match_across_formatting_and_ean13():
    r = compare_barcode("0 12345 67890 5", "0012345678905")
    assert r.verdict == Verdict.MATCH


def test_barcode_mismatch():
    r = compare_barcode("012345678905", "012345678999")
    assert r.verdict == Verdict.MISMATCH
    assert "012345678905" in r.detail and "012345678999" in r.detail


def test_barcode_missing_from_label():
    r = compare_barcode("012345678905", None)
    assert r.verdict == Verdict.MISSING


def test_barcode_not_checked_when_no_upc_entered():
    r = compare_barcode(None, "012345678905")
    assert r.verdict == Verdict.NOT_CHECKED


def test_barcode_invalid_check_digit_routes_to_review_even_when_equal():
    # Both sides agree but the entered UPC's check digit is wrong -> flag for a human.
    r = compare_barcode("012345678900", "012345678900")
    assert r.verdict == Verdict.NEEDS_REVIEW
    assert "check digit" in r.detail.lower()


# ---------------- verify() integration ----------------

def _app(**kw):
    base = dict(brand_name="OLD TOM DISTILLERY",
                class_type="Kentucky Straight Bourbon Whiskey",
                alcohol_content="45% Alc./Vol.", net_contents="750 mL")
    base.update(kw)
    return ApplicationData(**base)


def _label(**kw):
    base = dict(brand_name="OLD TOM DISTILLERY",
                class_type="Kentucky Straight Bourbon Whiskey",
                alcohol_content="45% Alc./Vol. (90 Proof)", net_contents="750 mL",
                government_warning=GOVERNMENT_WARNING_TEXT, legible=True)
    base.update(kw)
    return ExtractedLabel(**base)


def test_barcode_field_absent_when_no_upc():
    result = verify(_app(), _label(barcode="012345678905"))
    assert all(f.field != "barcode" for f in result.fields)


def test_barcode_field_present_and_matches_when_upc_supplied():
    result = verify(_app(upc="012345678905"), _label(barcode="012345678905"))
    bc = next(f for f in result.fields if f.field == "barcode")
    assert bc.verdict == Verdict.MATCH
    assert result.overall == OverallVerdict.PASS


def test_barcode_mismatch_fails_overall():
    result = verify(_app(upc="012345678905"), _label(barcode="012345678999"))
    assert result.overall == OverallVerdict.FAIL


def test_barcode_unreadable_needs_review():
    result = verify(_app(upc="012345678905"), _label(barcode=None))
    bc = next(f for f in result.fields if f.field == "barcode")
    assert bc.verdict == Verdict.MISSING
    assert result.overall == OverallVerdict.NEEDS_REVIEW


# ---------------- decode round-trip (needs zxing-cpp) ----------------

def test_decode_generated_label_barcode():
    pytest.importorskip("zxingcpp")
    import subprocess, sys
    from pathlib import Path
    from app.barcode import decode_barcode

    root = Path(__file__).parent.parent
    img = root / "test_labels" / "old_tom_compliant.png"
    if not img.exists():
        subprocess.run([sys.executable, str(root / "scripts" / "generate_test_labels.py"),
                        str(root / "test_labels")], check=True)
    decoded = decode_barcode(img.read_bytes())
    assert decoded is not None
    assert upc_equivalent(normalize_upc(decoded), "012345678905")
