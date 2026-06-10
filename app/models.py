"""Pydantic models shared by the API and verification engine."""
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Verdict(str, Enum):
    MATCH = "match"
    MISMATCH = "mismatch"
    NEEDS_REVIEW = "needs_review"
    MISSING = "missing"
    NOT_CHECKED = "not_checked"   # optional field not provided in the application


class OverallVerdict(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    NEEDS_REVIEW = "needs_review"


class ApplicationData(BaseModel):
    """What the applicant typed into the (simulated) COLA form."""
    brand_name: str = Field(..., min_length=1)
    class_type: Optional[str] = None
    alcohol_content: Optional[str] = None  # e.g. "45% Alc./Vol." or "45"
    net_contents: Optional[str] = None     # e.g. "750 mL"
    upc: Optional[str] = None              # UPC/EAN barcode digits, e.g. "012345678905"


class ExtractedLabel(BaseModel):
    """What the AI read off the label image."""
    brand_name: Optional[str] = None
    class_type: Optional[str] = None
    alcohol_content: Optional[str] = None
    net_contents: Optional[str] = None
    government_warning: Optional[str] = None
    barcode: Optional[str] = None          # decoded UPC/EAN from the label image
    legible: bool = True
    notes: Optional[str] = None


class FieldResult(BaseModel):
    field: str
    label_value: Optional[str] = None
    application_value: Optional[str] = None
    verdict: Verdict
    detail: str = ""
    # Explainability (NIST AI governance / federal "explainable decision" expectation):
    cfr_reference: Optional[str] = None   # the regulation backing this check
    rule: Optional[str] = None            # which rule fired (human-readable)
    similarity: Optional[float] = None    # 0..1 for text comparisons, when applicable


class VerificationResult(BaseModel):
    overall: OverallVerdict
    fields: list[FieldResult]
    warning_issues: list[str] = []
    processing_seconds: float = 0.0
    extraction_notes: Optional[str] = None
    legible: bool = True                  # surfaced for the explainability panel
    record_id: Optional[str] = None       # set when determination persistence is enabled
    record_hash: Optional[str] = None      # SHA-256 of the determination (when ledger anchoring on)
    ledger_anchor: Optional[str] = None    # ledger entry hash proving tamper-evident anchoring


class BatchItemResult(BaseModel):
    filename: str
    ok: bool
    error: Optional[str] = None
    result: Optional[VerificationResult] = None
