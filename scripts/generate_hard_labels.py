"""Generate photo-realistic, *imperfect* label images to exercise the REAL vision
path the way agents actually see labels (Jenny's "angled, glare, bad lighting").

Takes the clean generated labels and applies: perspective warp, a glare highlight,
slight rotation, blur, and sensor noise. The original ground-truth metadata is
preserved so these still work with the mock extractor too — but their purpose is
the live test: run scripts/live_vision_check.py against this folder with a real
ANTHROPIC_API_KEY to confirm Claude reads distorted bottle photos correctly.

Usage: python scripts/generate_hard_labels.py [source_dir] [out_dir]
"""
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter
from PIL.PngImagePlugin import PngInfo


def _perspective_coeffs(src, dst):
    # Solve the 8 coefficients mapping dst -> src for Image.transform(PERSPECTIVE).
    import numpy as np
    A = []
    for (sx, sy), (dx, dy) in zip(src, dst):
        A.append([dx, dy, 1, 0, 0, 0, -sx * dx, -sx * dy])
        A.append([0, 0, 0, dx, dy, 1, -sy * dx, -sy * dy])
    A = np.array(A, dtype=float)
    b = np.array([c for p in src for c in p], dtype=float)
    return np.linalg.solve(A, b)


def warp(img: Image.Image, rng: random.Random) -> Image.Image:
    w, h = img.size
    j = lambda m: rng.uniform(-m, m)  # noqa: E731
    dst = [(0, 0), (w, 0), (w, h), (0, h)]
    src = [(j(w * 0.06), j(h * 0.06)), (w - j(w * 0.06), j(h * 0.06)),
           (w - j(w * 0.06), h - j(h * 0.06)), (j(w * 0.06), h - j(h * 0.06))]
    try:
        coeffs = _perspective_coeffs(src, dst)
        img = img.transform((w, h), Image.PERSPECTIVE, coeffs, Image.BICUBIC,
                            fillcolor=(20, 18, 16))
    except Exception:
        pass  # numpy missing -> skip warp, still apply the other effects
    return img.rotate(j(4), expand=False, fillcolor=(20, 18, 16))


def add_glare(img: Image.Image, rng: random.Random) -> Image.Image:
    w, h = img.size
    glare = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(glare)
    cx, cy = rng.uniform(0.2, 0.8) * w, rng.uniform(0.15, 0.5) * h
    rad = rng.uniform(0.18, 0.32) * w
    for i in range(int(rad), 0, -2):
        d.ellipse([cx - i, cy - i * 0.6, cx + i, cy + i * 0.6],
                  fill=int(150 * (1 - i / rad)))
    glare = glare.filter(ImageFilter.GaussianBlur(rad / 4))
    white = Image.new("RGB", (w, h), (255, 255, 255))
    return Image.composite(white, img, glare)


def degrade(path: Path, out_dir: Path, rng: random.Random) -> None:
    img = Image.open(path)
    meta_txt = img.info.get("ttb_fields")
    img = img.convert("RGB")
    img = warp(img, rng)
    img = add_glare(img, rng)
    img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 1.1)))
    # sensor noise
    px = img.load()
    w, h = img.size
    for _ in range(int(w * h * 0.02)):
        x, y = rng.randrange(w), rng.randrange(h)
        n = rng.randint(-28, 28)
        r, g, b = px[x, y]
        px[x, y] = (max(0, min(255, r + n)), max(0, min(255, g + n)), max(0, min(255, b + n)))
    out_dir.mkdir(parents=True, exist_ok=True)
    info = PngInfo()
    if meta_txt:
        info.add_text("ttb_fields", meta_txt)
    out = out_dir / f"hard_{path.stem}.png"
    img.save(out, pnginfo=info)
    print(f"wrote {out}")


def main() -> None:
    root = Path(__file__).parent.parent
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "app" / "static" / "samples"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else root / "test_labels_hard"
    rng = random.Random(7)
    imgs = sorted(src.glob("*.png"))
    if not imgs:
        print(f"No PNGs in {src}. Run generate_test_labels.py first."); return
    for p in imgs:
        degrade(p, out, rng)
    print(f"\nDone. Test the REAL vision path with:\n"
          f"  ANTHROPIC_API_KEY=sk-... EXTRACTOR=claude python scripts/live_vision_check.py {out}")


if __name__ == "__main__":
    main()
