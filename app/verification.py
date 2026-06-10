"""Verification engine: compares application data against label-extracted data.

Design notes (see docs/APPROACH.md):
- Pure functions, no I/O — fully unit-testable without the AI extractor.
- Three-way verdicts plus NOT_CHECKED for optional fields the applicant left
  blank (those must NOT penalize the overall verdict).
- Per Dave Morrison's feedback, a case-only difference ("STONE'S THROW" vs
  "Stone's Throw") is a MATCH with a note, not a mismatch. Genuinely ambiguous
  similarity is NEEDS_REVIEW so a human decides.
- The Government Warning check is intentionally strict (word-for-word,
  "GOVERNMENT WARNING:" must be all-caps) per 27 CFR 16.21 and Jenny Park's
  feedback.
- Every field result carries a CFR citation and a short rule name for
  explainability (federal "explainable decision" expectation).
"""
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Optional

from .barcode import gtin_check_digit_valid, normalize_upc, upc_equivalent
from .models import (
    ApplicationData,
    ExtractedLabel,
    FieldResult,
    OverallVerdict,
    Verdict,
    VerificationResult,
)

# 27 CFR 16.21 — mandatory text, verbatim.
GOVERNMENT_WARNING_TEXT = (
    "GOVERNMENT WARNING: (1) According to the Surgeon General, women should "
    "not drink alcoholic beverages during pregnancy because of the risk of "
    "birth defects. (2) Consumption of alcoholic beverages impairs your "
    "ability to drive a car or operate machinery, and may cause health "
    "problems."
)

# Regulatory basis surfaced per field for the explainability panel / audit record.
CFR_REFERENCES = {
    "brand_name": "27 CFR 5.63 / 7.63 / 4.33 — brand name",
    "class_type": "27 CFR 5.63 / 7.63 / 4.32 — class and type designation",
    "alcohol_content": "27 CFR 5.65 / 7.65 / 4.36 — alcohol content statement",
    "net_contents": "27 CFR 5.70 / 7.70 / 4.37 — net contents",
    # UPC is a trade identifier, not a 27 CFR-mandated label element; we cross-
    # check the scanned barcode against the application UPC as an aid to the agent.
    "barcode": "UPC/GTIN trade identifier — cross-checked against the application (not a 27 CFR mandatory element)",
    "government_warning": "27 CFR 16.21 — health warning statement",
}

FUZZY_REVIEW_THRESHOLD = 0.85  # similarity above this but not equal -> human review
BARE_ABV_IMPLAUSIBLE = 60.0    # a bare number above this is almost certainly proof


# ---------------------------------------------------------------- helpers

def _collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _normalize_quotes(text: str) -> str:
    """Map curly quotes/dashes to ASCII so typography doesn't cause mismatches."""
    text = unicodedata.normalize("NFKC", text)
    return (
        text.replace("‘", "'").replace("’", "'")
        .replace("“", '"').replace("”", '"')
        .replace("–", "-").replace("—", "-")
    )


def _canonical(text: str) -> str:
    text = _normalize_quotes(text).lower()
    text = re.sub(r"[^a-z0-9 ]+", "", text)
    return _collapse_ws(text)


def _similarity(a: str, b: str) -> float:
    return round(SequenceMatcher(None, _canonical(a), _canonical(b)).ratio(), 3)


def _is_bare_number(text: str) -> bool:
    return bool(re.fullmatch(r"\s*\d+(?:\.\d+)?\s*", _normalize_quotes(text or "")))


def parse_abv(text: str) -> Optional[float]:
    """Pull an ABV percentage out of free text like '45% Alc./Vol. (90 Proof)'."""
    if not text:
        return None
    t = _normalize_quotes(text)
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", t)
    if m:
        return float(m.group(1))
    m = re.search(r"(?:alc(?:ohol)?\.?(?:/|\s+by\s+)?vol\.?|abv)\D*?(\d+(?:\.\d+)?)", t, re.I)
    if m:
        return float(m.group(1))
    m = re.search(r"(\d+(?:\.\d+)?)\s*proof", t, re.I)
    if m:
        return float(m.group(1)) / 2.0
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*", t)
    if m:
        return float(m.group(1))
    return None


def parse_proof(text: str) -> Optional[float]:
    if not text:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*proof", _normalize_quotes(text), re.I)
    return float(m.group(1)) if m else None


_UNIT_TO_ML = {  # keys must be lowercase (lookup is on lowercased text)
    "ml": 1.0, "milliliter": 1.0, "milliliters": 1.0, "millilitre": 1.0, "millilitres": 1.0,
    "cl": 10.0, "centiliter": 10.0,
    "l": 1000.0, "liter": 1000.0, "liters": 1000.0, "litre": 1000.0, "litres": 1000.0,
    "oz": 29.5735, "ounce": 29.5735, "ounces": 29.5735, "floz": 29.5735,
}


def parse_net_contents_ml(text: str) -> Optional[float]:
    if not text:
        return None
    t = _normalize_quotes(text).lower().replace("fl.", "fl").replace("fl ", "fl")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(floz|ml|cl|l|oz|liters?|litres?|milliliters?|millilitres?|ounces?)\b", t)
    if not m:
        return None
    value, unit = float(m.group(1)), m.group(2)
    factor = _UNIT_TO_ML.get(unit)
    return value * factor if factor else None


def _fr(field, **kw):
    """FieldResult helper that auto-attaches the CFR reference."""
    kw.setdefault("cfr_reference", CFR_REFERENCES.get(field))
    return FieldResult(field=field, **kw)


# ---------------------------------------------------------------- field checks

def compare_text_field(field: str, app_value: Optional[str],
                       label_value: Optional[str], optional: bool = False) -> FieldResult:
    """Generic text comparison used for brand name and class/type.

    `optional=True` means: if the applicant left this blank, it is NOT_CHECKED
    (neutral) rather than a review trigger.
    """
    if not app_value or not app_value.strip():
        if optional:
            return _fr(field, label_value=label_value, application_value=app_value,
                       verdict=Verdict.NOT_CHECKED, rule="optional field not provided",
                       detail="Not provided in the application — not checked.")
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.NEEDS_REVIEW, rule="missing application value",
                   detail="No value provided in the application for this field.")
    if not label_value or not label_value.strip():
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.MISSING, rule="not found on label",
                   detail="Could not find this field on the label.")

    app_n, lab_n = _collapse_ws(_normalize_quotes(app_value)), _collapse_ws(_normalize_quotes(label_value))
    sim = _similarity(app_n, lab_n)
    if app_n == lab_n:
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.MATCH, rule="exact match", similarity=sim, detail="Exact match.")
    if app_n.lower() == lab_n.lower():
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.MATCH, rule="case-insensitive match", similarity=sim,
                   detail="Match — capitalization differs, which is acceptable for this field.")
    if _canonical(app_n) == _canonical(lab_n):
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.MATCH, rule="punctuation-insensitive match", similarity=sim,
                   detail="Match — only punctuation/spacing differs.")
    if sim >= FUZZY_REVIEW_THRESHOLD:
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.NEEDS_REVIEW, rule="high similarity, not identical", similarity=sim,
                   detail=f"Very similar ({sim:.0%}) but not identical — agent judgment needed.")
    return _fr(field, label_value=label_value, application_value=app_value,
               verdict=Verdict.MISMATCH, rule="text differs", similarity=sim,
               detail="Label text does not match the application.")


def compare_alcohol_content(app_value: Optional[str],
                            label_value: Optional[str]) -> FieldResult:
    field = "alcohol_content"
    if not app_value:
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.NOT_CHECKED, rule="optional field not provided",
                   detail="Not provided in the application — not checked.")
    if not label_value:
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.MISSING, rule="not found on label",
                   detail="Could not find alcohol content on the label.")

    app_abv, lab_abv = parse_abv(app_value), parse_abv(label_value)
    if app_abv is None or lab_abv is None:
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.NEEDS_REVIEW, rule="unparseable",
                   detail="Could not parse a percentage from one of the values — please check manually.")

    if (_is_bare_number(app_value) and app_abv > BARE_ABV_IMPLAUSIBLE
            and abs(app_abv / 2 - lab_abv) < 0.5):
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.NEEDS_REVIEW, rule="possible proof/ABV confusion",
                   detail=f"Application value '{app_value}' looks like proof, not ABV. "
                          f"As proof it equals {app_abv / 2:g}% ABV, which matches the label "
                          f"({lab_abv:g}%). Please confirm the units.")

    notes = []
    lab_proof = parse_proof(label_value)
    if lab_proof is not None and abs(lab_proof - lab_abv * 2) > 0.01:
        notes.append(f"Label proof ({lab_proof:g}) is inconsistent with its ABV "
                     f"({lab_abv:g}% should be {lab_abv * 2:g} proof).")

    if abs(app_abv - lab_abv) < 0.001:
        detail = f"Alcohol content matches ({lab_abv:g}% ABV)."
        if notes:
            return _fr(field, label_value=label_value, application_value=app_value,
                       verdict=Verdict.NEEDS_REVIEW, rule="ABV matches but proof inconsistent",
                       detail=detail + " " + " ".join(notes))
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.MATCH, rule="ABV equal", detail=detail)
    return _fr(field, label_value=label_value, application_value=app_value,
               verdict=Verdict.MISMATCH, rule="ABV differs",
               detail=f"Application says {app_abv:g}% ABV but the label shows {lab_abv:g}% ABV."
                      + (" " + " ".join(notes) if notes else ""))


def compare_net_contents(app_value: Optional[str],
                         label_value: Optional[str]) -> FieldResult:
    field = "net_contents"
    if not app_value:
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.NOT_CHECKED, rule="optional field not provided",
                   detail="Not provided in the application — not checked.")
    if not label_value:
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.MISSING, rule="not found on label",
                   detail="Could not find net contents on the label.")
    app_ml, lab_ml = parse_net_contents_ml(app_value), parse_net_contents_ml(label_value)
    if app_ml is None or lab_ml is None:
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.NEEDS_REVIEW, rule="unparseable",
                   detail="Could not parse a volume from one of the values — please check manually.")
    if abs(app_ml - lab_ml) < 0.5:  # tolerance for oz->mL rounding
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.MATCH, rule="volume equal",
                   detail=f"Net contents match ({lab_ml:g} mL equivalent).")
    return _fr(field, label_value=label_value, application_value=app_value,
               verdict=Verdict.MISMATCH, rule="volume differs",
               detail=f"Application is {app_ml:g} mL equivalent but the label shows {lab_ml:g} mL.")


def compare_barcode(app_value: Optional[str],
                    label_value: Optional[str]) -> FieldResult:
    """Cross-check the UPC the applicant entered against the barcode decoded
    from the label image. Tolerates formatting (spaces, leading zero / EAN-13
    framing) and notes an invalid check digit without blocking the comparison."""
    field = "barcode"
    if not app_value or not app_value.strip():
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.NOT_CHECKED, rule="optional field not provided",
                   detail="No UPC provided in the application — not checked.")

    app_n = normalize_upc(app_value)
    lab_n = normalize_upc(label_value)

    if not app_n:
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.NEEDS_REVIEW, rule="unparseable UPC",
                   detail="The application UPC has no digits to compare — please check it.")
    if not lab_n:
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.MISSING, rule="no barcode on label",
                   detail="Could not read a barcode on the label to compare against the UPC.")

    check_note = ("" if gtin_check_digit_valid(app_n)
                  else " Note: the entered UPC's check digit is invalid — confirm it was typed correctly.")

    if upc_equivalent(app_n, lab_n):
        return _fr(field, label_value=label_value, application_value=app_value,
                   verdict=Verdict.NEEDS_REVIEW if check_note else Verdict.MATCH,
                   rule="UPC matches" if not check_note else "UPC matches but check digit invalid",
                   detail=f"Barcode matches the application UPC ({lab_n})." + check_note)
    return _fr(field, label_value=label_value, application_value=app_value,
               verdict=Verdict.MISMATCH, rule="UPC differs",
               detail=f"Application UPC is {app_n} but the label barcode scans as {lab_n}." + check_note)


def check_government_warning(label_warning: Optional[str]) -> tuple[FieldResult, list[str]]:
    """Strict check of the mandatory health warning (27 CFR 16.21)."""
    field = "government_warning"
    issues: list[str] = []

    if not label_warning or not label_warning.strip():
        issues.append("The mandatory Government Warning statement was not found on the label.")
        return (_fr(field, label_value=None, application_value=GOVERNMENT_WARNING_TEXT,
                    verdict=Verdict.MISSING, rule="warning not found",
                    detail="Government Warning statement not found. "
                           "It is mandatory on all alcohol beverage labels."),
                issues)

    found = _collapse_ws(_normalize_quotes(label_warning))
    required = _collapse_ws(GOVERNMENT_WARNING_TEXT)

    if found == required:
        return (_fr(field, label_value=label_warning, application_value=GOVERNMENT_WARNING_TEXT,
                    verdict=Verdict.MATCH, rule="exact warning match",
                    detail="Government Warning is present and exactly correct."),
                issues)

    prefix_match = re.match(r"^(government warning)\s*:?", found, re.I)
    if prefix_match:
        actual_prefix = prefix_match.group(1)
        if actual_prefix != "GOVERNMENT WARNING":
            issues.append(f"'GOVERNMENT WARNING:' must be in all capital letters "
                          f"(label shows '{actual_prefix}:').")
    else:
        issues.append("The statement does not begin with 'GOVERNMENT WARNING:'.")

    if found.lower() != required.lower():
        issues.append("The warning text does not match the required wording word-for-word.")
        f_words, r_words = found.lower().split(), required.lower().split()
        for i, (fw, rw) in enumerate(zip(f_words, r_words)):
            if fw != rw:
                issues.append(f"First difference at word {i + 1}: label says '{fw}', "
                              f"required text says '{rw}'.")
                break
        else:
            if len(f_words) != len(r_words):
                issues.append("The warning is missing words or has extra words "
                              f"(label has {len(f_words)} words, required text has {len(r_words)}).")

    rule = "prefix not all-caps" if (prefix_match and issues and "capital" in issues[0]) else "warning text deviates"
    return (_fr(field, label_value=label_warning, application_value=GOVERNMENT_WARNING_TEXT,
                verdict=Verdict.MISMATCH, rule=rule,
                detail=" ".join(issues) or "Warning text deviates from the required statement."),
            issues)


# ---------------------------------------------------------------- entry point

def verify(application: ApplicationData, extracted: ExtractedLabel) -> VerificationResult:
    fields = [
        compare_text_field("brand_name", application.brand_name, extracted.brand_name),
        compare_text_field("class_type", application.class_type, extracted.class_type, optional=True),
        compare_alcohol_content(application.alcohol_content, extracted.alcohol_content),
        compare_net_contents(application.net_contents, extracted.net_contents),
    ]
    # Barcode is an opt-in cross-check: only surfaced when the agent entered a UPC
    # to verify against, so it never adds noise to a labels-only check.
    if application.upc and application.upc.strip():
        fields.append(compare_barcode(application.upc, extracted.barcode))
    warning_result, warning_issues = check_government_warning(extracted.government_warning)
    fields.append(warning_result)

    verdicts = {f.verdict for f in fields}
    if Verdict.MISMATCH in verdicts or warning_result.verdict in (Verdict.MISMATCH, Verdict.MISSING):
        overall = OverallVerdict.FAIL
    elif Verdict.MISSING in verdicts or Verdict.NEEDS_REVIEW in verdicts or not extracted.legible:
        overall = OverallVerdict.NEEDS_REVIEW
    else:
        # NOT_CHECKED and MATCH only -> clean pass.
        overall = OverallVerdict.PASS

    return VerificationResult(overall=overall, fields=fields,
                              warning_issues=warning_issues,
                              extraction_notes=extracted.notes,
                              legible=extracted.legible)
