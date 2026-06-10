"""Unit tests for the verification engine (no I/O, no API)."""
import pytest

from app.models import ApplicationData, ExtractedLabel, OverallVerdict, Verdict
from app.verification import (
    GOVERNMENT_WARNING_TEXT,
    check_government_warning,
    compare_alcohol_content,
    compare_net_contents,
    compare_text_field,
    parse_abv,
    parse_net_contents_ml,
    verify,
)


# ---------------- parsing ----------------

@pytest.mark.parametrize("text,expected", [
    ("45% Alc./Vol. (90 Proof)", 45.0),
    ("45 % ABV", 45.0),
    ("Alc. 13.5% by Vol.", 13.5),
    ("90 Proof", 45.0),
    ("45", 45.0),
    ("ABV: 6.2", 6.2),
    ("no numbers here", None),
    ("", None),
])
def test_parse_abv(text, expected):
    assert parse_abv(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("750 mL", 750.0),
    ("750ML", 750.0),
    ("0.75 L", 750.0),
    ("1 Liter", 1000.0),
    ("12 FL OZ", pytest.approx(354.88, abs=0.1)),
    ("75 cl", 750.0),
    ("gibberish", None),
])
def test_parse_net_contents(text, expected):
    result = parse_net_contents_ml(text)
    if expected is None:
        assert result is None
    else:
        assert result == expected


# ---------------- brand name (Dave's nuance) ----------------

def test_brand_exact_match():
    r = compare_text_field("brand_name", "OLD TOM DISTILLERY", "OLD TOM DISTILLERY")
    assert r.verdict == Verdict.MATCH


def test_brand_case_only_difference_is_match_with_note():
    # "STONE'S THROW" vs "Stone's Throw" — obviously the same thing.
    r = compare_text_field("brand_name", "Stone's Throw", "STONE'S THROW")
    assert r.verdict == Verdict.MATCH
    assert "capitalization" in r.detail.lower()


def test_brand_curly_apostrophe_is_match():
    r = compare_text_field("brand_name", "Stone's Throw", "Stone’s Throw")
    assert r.verdict == Verdict.MATCH


def test_brand_near_miss_needs_review():
    r = compare_text_field("brand_name", "OLD TOM DISTILLERY", "OLD TOM DISTILLERS")
    assert r.verdict == Verdict.NEEDS_REVIEW


def test_brand_clear_mismatch():
    r = compare_text_field("brand_name", "OLD TOM DISTILLERY", "RIVERBEND BREWING")
    assert r.verdict == Verdict.MISMATCH


def test_brand_missing_from_label():
    r = compare_text_field("brand_name", "OLD TOM DISTILLERY", None)
    assert r.verdict == Verdict.MISSING


# ---------------- alcohol content ----------------

def test_abv_match_different_formats():
    r = compare_alcohol_content("45", "45% Alc./Vol. (90 Proof)")
    assert r.verdict == Verdict.MATCH


def test_abv_mismatch():
    r = compare_alcohol_content("45% Alc./Vol.", "40% Alc./Vol. (80 Proof)")
    assert r.verdict == Verdict.MISMATCH
    assert "45" in r.detail and "40" in r.detail


def test_abv_inconsistent_proof_flags_review():
    r = compare_alcohol_content("45%", "45% Alc./Vol. (80 Proof)")
    assert r.verdict == Verdict.NEEDS_REVIEW
    assert "proof" in r.detail.lower()


def test_abv_unparseable_needs_review():
    r = compare_alcohol_content("forty-five percent", "45%")
    assert r.verdict == Verdict.NEEDS_REVIEW


# ---------------- net contents ----------------

def test_net_contents_unit_conversion_match():
    r = compare_net_contents("0.75 L", "750 mL")
    assert r.verdict == Verdict.MATCH


def test_net_contents_mismatch():
    r = compare_net_contents("750 mL", "1 L")
    assert r.verdict == Verdict.MISMATCH


# ---------------- government warning (Jenny's strictness) ----------------

def test_warning_exact_is_match():
    r, issues = check_government_warning(GOVERNMENT_WARNING_TEXT)
    assert r.verdict == Verdict.MATCH
    assert issues == []


def test_warning_extra_whitespace_still_match():
    sloppy = GOVERNMENT_WARNING_TEXT.replace(". (2)", ".  (2)")
    r, _ = check_government_warning(sloppy)
    assert r.verdict == Verdict.MATCH


def test_warning_title_case_prefix_rejected():
    bad = GOVERNMENT_WARNING_TEXT.replace("GOVERNMENT WARNING:", "Government Warning:")
    r, issues = check_government_warning(bad)
    assert r.verdict == Verdict.MISMATCH
    assert any("capital" in i.lower() for i in issues)


def test_warning_reworded_rejected_with_pointer():
    bad = GOVERNMENT_WARNING_TEXT.replace("impairs your ability", "may impair your ability")
    r, issues = check_government_warning(bad)
    assert r.verdict == Verdict.MISMATCH
    assert any("word" in i.lower() for i in issues)


def test_warning_missing():
    r, issues = check_government_warning(None)
    assert r.verdict == Verdict.MISSING
    assert issues


# ---------------- overall verdict ----------------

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


def test_overall_pass():
    assert verify(_app(), _label()).overall == OverallVerdict.PASS


def test_overall_fail_on_abv_mismatch():
    assert verify(_app(), _label(alcohol_content="40%")).overall == OverallVerdict.FAIL


def test_overall_fail_on_missing_warning():
    assert verify(_app(), _label(government_warning=None)).overall == OverallVerdict.FAIL


def test_overall_needs_review_on_near_miss_brand():
    r = verify(_app(), _label(brand_name="OLD TOM DISTILLERS"))
    assert r.overall == OverallVerdict.NEEDS_REVIEW


def test_overall_needs_review_when_illegible():
    r = verify(_app(), _label(legible=False))
    assert r.overall == OverallVerdict.NEEDS_REVIEW



# ---------------- v1.3 correctness fixes ----------------

def test_optional_class_type_absent_is_not_checked_and_passes():
    # Applicant left class/type blank — must NOT downgrade a clean label.
    app = ApplicationData(brand_name="OLD TOM DISTILLERY", class_type=None,
                          alcohol_content="45% Alc./Vol.", net_contents="750 mL")
    lab = ExtractedLabel(brand_name="OLD TOM DISTILLERY",
                         class_type="Kentucky Straight Bourbon Whiskey",
                         alcohol_content="45% Alc./Vol. (90 Proof)", net_contents="750 mL",
                         government_warning=GOVERNMENT_WARNING_TEXT, legible=True)
    result = verify(app, lab)
    ct = next(f for f in result.fields if f.field == "class_type")
    assert ct.verdict == Verdict.NOT_CHECKED
    assert result.overall == OverallVerdict.PASS


def test_bare_proof_value_routes_to_review_not_mismatch():
    # Application typed "90" (proof) while the label is 45% ABV / 90 proof.
    r = compare_alcohol_content("90", "45% Alc./Vol. (90 Proof)")
    assert r.verdict == Verdict.NEEDS_REVIEW
    assert "proof" in r.detail.lower()


def test_bare_normal_abv_still_matches():
    r = compare_alcohol_content("45", "45% Alc./Vol. (90 Proof)")
    assert r.verdict == Verdict.MATCH


def test_warning_allcaps_rule_independent_of_body():
    # Body is verbatim-correct; ONLY the prefix casing is wrong -> still MISMATCH.
    bad = GOVERNMENT_WARNING_TEXT.replace("GOVERNMENT WARNING:", "Government Warning:")
    r, issues = check_government_warning(bad)
    assert r.verdict == Verdict.MISMATCH
    assert any("capital" in i.lower() for i in issues)


def test_field_results_carry_cfr_reference():
    app = ApplicationData(brand_name="OLD TOM DISTILLERY", alcohol_content="45%", net_contents="750 mL")
    lab = ExtractedLabel(brand_name="OLD TOM DISTILLERY", alcohol_content="45% Alc./Vol. (90 Proof)",
                         net_contents="750 mL", government_warning=GOVERNMENT_WARNING_TEXT)
    result = verify(app, lab)
    for f in result.fields:
        assert f.cfr_reference and "CFR" in f.cfr_reference
