"""Barcode decoding and UPC/GTIN helpers.

The label can carry a UPC/EAN barcode; an agent enters the expected UPC from
the application and we cross-check it against what is actually printed. Decoding
uses zxing-cpp, imported lazily so it is a SOFT dependency: if the wheel isn't
installed (e.g. the offline mock/demo path) decoding simply returns None and the
barcode check degrades to "couldn't read it" rather than crashing.

The real vision model is deliberately NOT asked to read barcodes — OCR of the
bars is unreliable; a dedicated 1-D decoder is the right tool. So barcode reading
lives here, separate from app/extraction.py.
"""
import io
import logging
import re
from typing import Optional

logger = logging.getLogger(__name__)


def decode_barcode(image_bytes: bytes) -> Optional[str]:
    """Decode the first 1-D product barcode (UPC-A / EAN-13 / UPC-E / EAN-8)
    found in the image. Returns the digit string, or None if none is found or
    the decoder isn't available."""
    try:
        import zxingcpp  # soft dependency — see module docstring
    except ImportError:
        logger.info("zxing-cpp not installed; barcode decoding unavailable.")
        return None
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
        results = zxingcpp.read_barcodes(img)
    except Exception:
        logger.exception("Barcode decode failed")
        return None
    for r in results:
        text = (getattr(r, "text", "") or "").strip()
        if text:
            return text
    return None


def normalize_upc(value: Optional[str]) -> str:
    """Strip everything but digits so '0 12345 67890 5', '012345678905' and a
    scanner's raw output all compare equal."""
    if not value:
        return ""
    return re.sub(r"\D", "", value)


def gtin_check_digit_valid(digits: str) -> bool:
    """Validate the GTIN/UPC check digit (mod-10) for UPC-A(12), EAN-13(13),
    EAN-8(8) or GTIN-14(14). Other lengths return False (can't be validated)."""
    if len(digits) not in (8, 12, 13, 14) or not digits.isdigit():
        return False
    body, check = digits[:-1], int(digits[-1])
    # Weights alternate 3,1,3,1… reading right-to-left across the body.
    total = 0
    for i, ch in enumerate(reversed(body)):
        total += int(ch) * (3 if i % 2 == 0 else 1)
    return (10 - (total % 10)) % 10 == check


def upc_equivalent(a: str, b: str) -> bool:
    """True if two normalized barcodes identify the same product, tolerating a
    UPC-A(12) written as EAN-13(13) with a leading zero (the canonical GTIN
    relationship), and ignoring an absent vs present leading zero generally."""
    if a == b:
        return bool(a)
    return bool(a) and bool(b) and a.lstrip("0") == b.lstrip("0")
