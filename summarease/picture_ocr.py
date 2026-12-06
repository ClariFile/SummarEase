"""Text in pictures (camera photos, scans as pictures, pasted or dropped pictures) read by RapidOCR: PaddleOCR's
detector and English recogniser (PP-OCRv5) on ONNX Runtime, offline (record 0.7, C15).

The models are fetched once at setup into MODELS (python -m tools.fetch_ocr_models) and given to RapidOCR by path,
so it never downloads at run time; without them pictures are said to be unread, as when Tesseract is missing. Each
model's bytes are checked against a known SHA-256 (DIGESTS) before use: a tampered or swapped-in model is refused,
not run, and pictures are then said to be unread. (The models are public, Apache-2.0; the check is for integrity,
not secrecy.) Lines OCR is unsure of (confidence under MIN_CONFIDENCE) and lines the reader's junk filter drops are
counted as discarded and disclosed. The unit's OCR fields are filled as the reader fills them (reader/ocr.py), so
OCR marking, gap disclosure and readmit.py work unchanged. Scanned PDFs still go through the reader's Tesseract.
"""
import hashlib
import logging
import os
from functools import cache
from pathlib import Path

from .reader.ocr import SWITCH_ENV, usable_ocr_text

log = logging.getLogger(__name__)

MODELS = Path(__file__).resolve().parent.parent / "models" / "ocr"
FILES = {"Det": "PP-OCRv6_det_small.onnx", "Cls": "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
         "Rec": "en_PP-OCRv5_rec_mobile.onnx"}
# SHA-256 of the models RapidOCR 3.10.0 fetches for PP-OCRv5 English; RapidOCR verifies them on download, these
# verify them again at load. Update together with the pinned versions and FILES.
DIGESTS = {
    "PP-OCRv6_det_small.onnx":
        "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    "ch_ppocr_mobile_v2.0_cls_mobile.onnx":
        "e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c",
    "en_PP-OCRv5_rec_mobile.onnx":
        "c3461add59bb4323ecba96a492ab75e06dda42467c9e3d0c18db5d1d21924be8",
}
MIN_CONFIDENCE = 0.5     # RapidOCR's own default cut; lines under it are not shown, and are said to be unread


def _ok(name):
    """A model file is present and its bytes match the known SHA-256."""
    path = MODELS / name
    if not path.is_file():
        return False
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    if h.hexdigest() == DIGESTS[name]:
        return True
    log.warning("OCR model failed its integrity check and will not be used: %s", name)   # name only, no secrets
    return False


@cache
def available():
    """Every model is present and intact. Cached: the files do not change during a run (clear it after a fetch)."""
    return all(_ok(name) for name in FILES.values())


def switched_off():
    return os.environ.get(SWITCH_ENV, "").casefold() == "off"


def params():
    from rapidocr import LangRec, ModelType, OCRVersion

    return {"Rec.lang_type": LangRec.EN, "Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.model_type": ModelType.MOBILE,
            "Global.text_score": 0.0, "Global.log_level": "error"}   # every line back: the cut is made here


@cache
def engine():
    from rapidocr import RapidOCR

    return RapidOCR(params={**params(), **{f"{k}.model_path": str(MODELS / name) for k, name in FILES.items()}})


def settings():
    """The record's OCR engine settings (DocumentRecord.ocr)."""
    from importlib.metadata import version

    return {"engine": f"rapidocr {version('rapidocr')} (PP-OCRv5 English)", "language": "en",
            "available": available() and not switched_off(), "min_confidence": MIN_CONFIDENCE}


def read(u, img):
    """Fill unit u's OCR fields from img, an upright RGB picture that is the whole unit."""
    if switched_off() or not available():
        u.ocr_status = "disabled" if switched_off() else "unavailable"
        return
    try:
        res = engine()(img)
    except Exception as e:      # the reason is the error's type only: no text, no path
        log.info("picture OCR failed: %s", type(e).__name__)
        u.ocr_status, u.ocr_pictures = "failed", [{"picture": 0, "outcome": "engine_failed"}]
        return
    w, h = img.size
    lines = []
    for box, text, score in zip(res.boxes if res.boxes is not None else (), res.txts or (), res.scores or ()):
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        lines.append({"text": " ".join(text.split()), "confidence": round(float(score), 3),
                      "bbox": [round(min(xs) / w, 4), round(min(ys) / h, 4), round(max(xs) / w, 4),
                               round(max(ys) / h, 4)],
                      "size": round((max(ys) - min(ys)) / h, 4)})
    lines = [l for l in lines if l["text"]]
    kept = set(usable_ocr_text("\n".join(l["text"] for l in lines if l["confidence"] >= MIN_CONFIDENCE))
               .splitlines())
    for l in lines:
        l["kept"] = l["confidence"] >= MIN_CONFIDENCE and l["text"] in kept
    text = "\n".join(l["text"] for l in lines if l["kept"])
    raw = "\n".join(l["text"] for l in lines)
    u.ocr_text, u.ocr_raw_text = text or None, raw or None
    u.ocr_discarded_chars = len("".join(raw.split())) - len("".join(text.split()))
    u.ocr_layout = [{"picture": 0, "region": None, "blocks": [{"bbox": None, "lines": lines}]}]
    u.ocr_pictures = [{"picture": 0, "outcome": "read" if text else "no_text"}]
    u.ocr_status = "done" if text else "no_text"
