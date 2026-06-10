"""One-command harness to PROVE the real Claude vision path on actual images.

The automated test suite uses the deterministic mock extractor (no key, no
network). This script exercises the REAL model so you can confirm it reads
imperfect, real-world label photos before submitting/deploying.

Usage:
  ANTHROPIC_API_KEY=sk-ant-... EXTRACTOR=claude \
      python scripts/live_vision_check.py [image_dir]

For each image it prints what Claude extracted. If the image carries embedded
ground-truth metadata (the generated samples do), it also prints a field-by-field
accuracy check so you get an objective read on real-world performance.
"""
import asyncio
import io
import json
import os
import sys
from pathlib import Path

# Ensure the app package is importable when run from the repo root.
sys.path.insert(0, str(Path(__file__).parent.parent))

from PIL import Image  # noqa: E402

from app import config  # noqa: E402
from app.extraction import get_extractor, ExtractionError  # noqa: E402


def _ground_truth(path: Path):
    try:
        return json.loads(Image.open(path).info.get("ttb_fields") or "null")
    except Exception:
        return None


async def run(image_dir: Path) -> int:
    if config.EXTRACTOR == "mock":
        print("⚠  EXTRACTOR=mock — this would NOT test the real model. "
              "Set EXTRACTOR=claude (or bedrock) and provide credentials.")
        return 2
    if config.EXTRACTOR == "claude" and not config.ANTHROPIC_API_KEY:
        print("✗  ANTHROPIC_API_KEY is not set. Export it and retry.")
        return 2

    extractor = get_extractor()
    images = sorted(p for p in image_dir.iterdir() if p.suffix.lower() in
                    (".png", ".jpg", ".jpeg", ".webp"))
    if not images:
        print(f"No images found in {image_dir}")
        return 2

    fields = ["brand_name", "class_type", "alcohol_content", "net_contents", "government_warning"]
    total_checked = total_correct = 0
    print(f"Testing {len(images)} image(s) with EXTRACTOR={config.EXTRACTOR}, "
          f"model={config.CLAUDE_MODEL}\n")
    for path in images:
        data = path.read_bytes()
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        try:
            import time
            t0 = time.perf_counter()
            extracted = await extractor.extract(data, mime)
            secs = round(time.perf_counter() - t0, 2)
        except ExtractionError as exc:
            print(f"✗ {path.name}: extraction error — {exc}")
            continue
        print(f"● {path.name}  ({secs}s, legible={extracted.legible})")
        print(f"    brand={extracted.brand_name!r}  abv={extracted.alcohol_content!r}  "
              f"net={extracted.net_contents!r}")
        gt = _ground_truth(path)
        if gt:
            for f in fields:
                exp, got = (gt.get(f) or ""), (getattr(extracted, f) or "")
                # case/space-insensitive comparison for a quick accuracy read
                ok = "".join(exp.split()).lower() == "".join(got.split()).lower()
                total_checked += 1; total_correct += int(ok)
                if not ok:
                    print(f"      ✗ {f}: expected {exp[:40]!r} got {got[:40]!r}")
        if extracted.notes:
            print(f"    notes: {extracted.notes}")
    if total_checked:
        pct = round(100 * total_correct / total_checked)
        print(f"\nField accuracy vs embedded ground truth: {total_correct}/{total_checked} ({pct}%)")
    return 0


if __name__ == "__main__":
    d = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent.parent / "test_labels_hard"
    raise SystemExit(asyncio.run(run(d)))
