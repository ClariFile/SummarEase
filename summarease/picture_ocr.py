"""Text in pictures (camera photos, scans as pictures, pasted or dropped pictures) read by RapidOCR: PaddleOCR's
detector and English recogniser (PP-OCRv5) on ONNX Runtime, offline (record 0.7, C15).

The models are fetched once at setup into MODELS (python -m tools.fetch_ocr_models) and given to RapidOCR by path,
so it never downloads at run time; without them pictures are said to be unread, as when Tesseract is missing.
Lines OCR is unsure of (confidence under MIN_CONFIDENCE) and lines the reader's junk filter drops are counted as
discarded and disclosed. The unit's OCR fields are filled as the reader fills them (reader/ocr.py), so OCR marking,
gap disclosure and readmit.py work unchanged. Scanned PDFs still go through the reader's Tesseract.
"""
import logging
import os
from functools import cache
from pathlib import Path

from .reader.ocr import SWITCH_ENV, usable_ocr_text

log = logging.getLogger(__name__)

MODELS = Path(__file__).resolve().parent.parent / "models" / "ocr"
FILES = {"Det": "PP-OCRv6_det_small.onnx", "Cls": "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
         "Rec": "en_PP-OCRv5_rec_mobile.onnx"}
MIN_CONFIDENCE = 0.5     # RapidOCR's own default cut; lines under it are not shown, and are said to be unread


def available():
    return all((MODELS / name).is_file() for name in FILES.values())


def switched_off():
    return os.environ.get(SWITCH_ENV, "").casefold() == "off"


def params(models=MODELS):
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
