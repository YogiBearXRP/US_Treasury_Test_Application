"""Generate synthetic label images for testing and demos.

Each PNG embeds its printed field values as tEXt metadata (key 'ttb_fields')
so the MockExtractor can run the full pipeline offline. The images are also
real, readable labels, so they work with the Claude extractor too.

Usage: python scripts/generate_test_labels.py [output_dir]
"""
import json
import sys
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from PIL.PngImagePlugin import PngInfo

WARNING_OK = (
    "GOVERNMENT WARNING: (1) According to the Surgeon General, women should "
    "not drink alcoholic beverages during pregnancy because of the risk of "
    "birth defects. (2) Consumption of alcoholic beverages impairs your "
    "ability to drive a car or operate machinery, and may cause health "
    "problems."
)

# A real, decodable UPC-A printed on every sample so the barcode cross-check
# (and the live zxing decode path) can be exercised end-to-end. 012345678905 is
# a valid UPC-A (check digit 5).
SAMPLE_UPC = "012345678905"

# UPC-A 7-module encodings. L = left/odd-parity; R = right = bitwise complement.
_UPC_L = ["0001101", "0011001", "0010011", "0111101", "0100011",
          "0110001", "0101111", "0111011", "0110111", "0001011"]
_UPC_R = ["".join("1" if c == "0" else "0" for c in code) for code in _UPC_L]
WARNING_TITLE_CASE = WARNING_OK.replace("GOVERNMENT WARNING:", "Government Warning:")
WARNING_REWORDED = WARNING_OK.replace("impairs your ability", "may impair your ability")

LABELS = [
    {
        "name": "old_tom_compliant",
        "fields": {
            "brand_name": "OLD TOM DISTILLERY",
            "class_type": "Kentucky Straight Bourbon Whiskey",
            "alcohol_content": "45% Alc./Vol. (90 Proof)",
            "net_contents": "750 mL",
            "government_warning": WARNING_OK,
            "barcode": SAMPLE_UPC,
            "legible": True, "notes": None,
        },
    },
    {
        "name": "old_tom_abv_40",  # mismatch when application says 45%
        "fields": {
            "brand_name": "OLD TOM DISTILLERY",
            "class_type": "Kentucky Straight Bourbon Whiskey",
            "alcohol_content": "40% Alc./Vol. (80 Proof)",
            "net_contents": "750 mL",
            "government_warning": WARNING_OK,
            "barcode": SAMPLE_UPC,
            "legible": True, "notes": None,
        },
    },
    {
        "name": "old_tom_title_case_warning",  # Jenny's real-world catch
        "fields": {
            "brand_name": "OLD TOM DISTILLERY",
            "class_type": "Kentucky Straight Bourbon Whiskey",
            "alcohol_content": "45% Alc./Vol. (90 Proof)",
            "net_contents": "750 mL",
            "government_warning": WARNING_TITLE_CASE,
            "barcode": SAMPLE_UPC,
            "legible": True, "notes": None,
        },
    },
    {
        "name": "old_tom_missing_warning",
        "fields": {
            "brand_name": "OLD TOM DISTILLERY",
            "class_type": "Kentucky Straight Bourbon Whiskey",
            "alcohol_content": "45% Alc./Vol. (90 Proof)",
            "net_contents": "750 mL",
            "government_warning": None,
            "barcode": SAMPLE_UPC,
            "legible": True, "notes": None,
        },
    },
    {
        "name": "old_tom_reworded_warning",
        "fields": {
            "brand_name": "OLD TOM DISTILLERY",
            "class_type": "Kentucky Straight Bourbon Whiskey",
            "alcohol_content": "45% Alc./Vol. (90 Proof)",
            "net_contents": "750 mL",
            "government_warning": WARNING_REWORDED,
            "barcode": SAMPLE_UPC,
            "legible": True, "notes": None,
        },
    },
    {
        "name": "stones_throw_caps",  # Dave's case: caps on label, title case in app
        "fields": {
            "brand_name": "STONE'S THROW",
            "class_type": "Straight Rye Whiskey",
            "alcohol_content": "46.5% Alc./Vol. (93 Proof)",
            "net_contents": "750 mL",
            "government_warning": WARNING_OK,
            "barcode": SAMPLE_UPC,
            "legible": True, "notes": None,
        },
    },
]

W, H = 1000, 1400
CREAM, INK, GOLD = (245, 238, 220), (40, 30, 20), (140, 110, 50)


def _font(size: int, bold: bool = False):
    candidates = (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", "DejaVuSerif-Bold.ttf"]
        if bold else
        ["/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "DejaVuSerif.ttf"]
    )
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _upc_modules(digits: str) -> str:
    """Build the full module bitstring for a 12-digit UPC-A: guards + L/R digits."""
    left, right = digits[:6], digits[6:]
    bits = "101"                                   # start guard
    bits += "".join(_UPC_L[int(c)] for c in left)
    bits += "01010"                                # center guard
    bits += "".join(_UPC_R[int(c)] for c in right)
    bits += "101"                                  # end guard
    return bits


def draw_barcode(d: "ImageDraw.ImageDraw", digits: str, cx: int, top: int,
                 module: int = 3, height: int = 90) -> None:
    """Draw a real, scannable UPC-A barcode centered at x=cx, top edge at `top`,
    on a white quiet-zone background so a decoder can read it."""
    bits = _upc_modules(digits)
    bar_w = len(bits) * module
    quiet = 9 * module
    x0 = cx - bar_w // 2
    # White background incl. left/right quiet zones (required for decoding).
    d.rectangle([x0 - quiet, top - 8, x0 + bar_w + quiet, top + height + 26], fill=(255, 255, 255))
    for i, bit in enumerate(bits):
        if bit == "1":
            x = x0 + i * module
            d.rectangle([x, top, x + module - 1, top + height], fill=(0, 0, 0))
    # Human-readable digits beneath, as on real packaging.
    font = _font(20)
    text = " ".join([digits[0], digits[1:6], digits[6:11], digits[11]])
    tw = d.textlength(text, font=font)
    d.text((cx - tw / 2, top + height + 4), text, font=font, fill=(0, 0, 0))


def draw_label(fields: dict) -> Image.Image:
    img = Image.new("RGB", (W, H), CREAM)
    d = ImageDraw.Draw(img)
    d.rectangle([30, 30, W - 30, H - 30], outline=GOLD, width=6)
    d.rectangle([44, 44, W - 44, H - 44], outline=GOLD, width=2)

    def center(text, y, size, bold=False, fill=INK, max_width=W - 140):
        font = _font(size, bold)
        for line in textwrap.wrap(text, width=max(10, int(max_width / (size * 0.55)))):
            tw = d.textlength(line, font=font)
            d.text(((W - tw) / 2, y), line, font=font, fill=fill)
            y += int(size * 1.25)
        return y

    y = 120
    y = center(fields["brand_name"], y, 64, bold=True) + 30
    d.line([200, y, W - 200, y], fill=GOLD, width=3); y += 40
    if fields.get("class_type"):
        y = center(fields["class_type"], y, 40) + 50
    y += 220  # decorative space
    if fields.get("alcohol_content"):
        y = center(fields["alcohol_content"], y, 36, bold=True) + 16
    if fields.get("net_contents"):
        y = center(fields["net_contents"], y, 36, bold=True) + 30

    if fields.get("barcode"):
        draw_barcode(d, fields["barcode"], W // 2, y)
        y += 150

    warning = fields.get("government_warning")
    if warning:
        font = _font(22, bold=True)
        wy = H - 330
        d.line([80, wy - 20, W - 80, wy - 20], fill=INK, width=2)
        for line in textwrap.wrap(warning, width=78):
            d.text((80, wy), line, font=font, fill=INK)
            wy += 30
    return img


def main(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for spec in LABELS:
        img = draw_label(spec["fields"])
        meta = PngInfo()
        meta.add_text("ttb_fields", json.dumps(spec["fields"]))
        path = out_dir / f"{spec['name']}.png"
        img.save(path, pnginfo=meta)
        print(f"wrote {path}")


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent.parent / "test_labels"
    main(target)
