"""Setup only (needs the internet once): fetch the picture-OCR models into models/ocr.

RapidOCR downloads each model from its own model list and checks its SHA-256; the app then gives RapidOCR these
files by path, verifies the same SHA-256 again at load, and never downloads (summarease/picture_ocr.py, record 0.7).
Run: python -m tools.fetch_ocr_models
"""
import sys

from PIL import Image, ImageDraw

from summarease.picture_ocr import FILES, MODELS, _ok, available, params


def main():
    from rapidocr import RapidOCR

    if not available():
        MODELS.mkdir(parents=True, exist_ok=True)
        engine = RapidOCR(params={**params(), "Global.model_root_dir": str(MODELS)})
        img = Image.new("RGB", (400, 120), "white")
        ImageDraw.Draw(img).text((20, 40), "Setup check", fill="black", font_size=36)
        engine(img)             # the recogniser is loaded, and fetched, at the first text it reads
    available.cache_clear()     # the files just changed
    bad = [name for name in FILES.values() if not _ok(name)]
    print("missing or corrupt: " + ", ".join(bad) if bad else "OCR models ready and verified in models/ocr")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
