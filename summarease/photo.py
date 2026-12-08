"""Camera photos and scans (JPG, PNG, HEIC/HEIF), and pasted or dropped pictures, read offline (record C3, C15).

The photo is read once, read-only, and checked unchanged afterwards (the reader's read_snapshot). In memory it is
turned upright from its EXIF orientation, its transparent parts made white, and shrunk to MAX_SIDE. The copied
reader (left as it is, PROJECT.md: The reader) turns it into a record, as a one-page PDF made in memory with its own OCR held
off; picture_ocr.py then reads the text with RapidOCR and fills the unit's OCR fields as the reader would, so the
text stays marked as OCR and what couldn't be read is said, as for a scanned PDF. Nothing is written anywhere.
"""
import hashlib
import io
import os
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

from . import picture_ocr
from .reader import READERS, read_document
from .reader.common import ReadFailure, ReadResult, read_snapshot
from .reader.ocr import SWITCH_ENV
from .reader.pdf import _parse
from .readmit import readmit

register_heif_opener()

PHOTOS = (".jpg", ".jpeg", ".png", ".heic", ".heif")
SUPPORTED = (*READERS, *PHOTOS)
MAX_SIDE = 3500      # pixels on the long side: a phone photo of a page at about 300 DPI
PAGE_SIDE = 256      # the made-up page holds a small copy: the reader only needs to see a page that is all picture
# ponytail: EXIF rotation only; no perspective correction (a page shot at a steep angle reads worse). RapidOCR's
# direction classifier turns upside-down lines; add page detection if the owner's real photos show it matters.


def is_photo(path):
    return Path(path).suffix.lower() in PHOTOS


def read_file(path):
    """A ReadResult for any supported file: a photo through read_photo, a document through the reader; plainly
    textual OCR lines the reader's junk filter dropped are put back (readmit.py)."""
    res = read_photo(path) if is_photo(path) else read_document(path)
    readmit(res.record)
    return res


def read_photo(path):
    return read_snapshot(path, _record, "photo")


def read_bytes(data):
    """A picture handed over as bytes (pasted or dropped from another program): read as read_photo reads a file,
    in memory only. Nothing is written anywhere, and the bytes are not kept (record C9)."""
    sha = hashlib.sha256(data).hexdigest()
    if not data:
        return ReadResult("failed", "empty picture", sha, 0)
    try:
        return ReadResult("ok", None, sha, len(data), readmit(_record(data)))
    except ReadFailure as e:
        return ReadResult("failed", str(e), sha, len(data))
    except Exception as e:
        return ReadResult("failed", f"error while reading photo ({type(e).__name__})", sha, len(data))


def _record(data):
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:       # damaged, truncated, too large (decompression-bomb guard) or not a picture
        raise ReadFailure("unreadable picture") from None
    img = prepare(img)
    page = img.copy()
    page.thumbnail((PAGE_SIDE, PAGE_SIDE))
    switch = os.environ.get(SWITCH_ENV)
    os.environ[SWITCH_ENV] = "off"           # the reader's own OCR (Tesseract) is held off: the picture is read below
    try:
        record = _parse(to_pdf(page))
    finally:
        if switch is None:
            os.environ.pop(SWITCH_ENV)
        else:
            os.environ[SWITCH_ENV] = switch
    picture_ocr.read(record.units[0], img)
    record.ocr = picture_ocr.settings()
    record.format = "photo"
    record.metadata = {}    # the made-up PDF's own, not the photo's
    return record


def prepare(img):
    """Upright, transparent parts white, RGB, at most MAX_SIDE on the long side."""
    img = ImageOps.exif_transpose(img)
    if "A" in img.getbands() or "transparency" in img.info:     # transparent parts show as white, as on screen
        img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img.convert("RGBA"))
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    return img


def to_pdf(img):
    """One page, the picture filling it, as PDF bytes."""
    buf = io.BytesIO()
    img.save(buf, "PNG")
    with pymupdf.open() as doc:
        doc.new_page(width=img.width, height=img.height).insert_image(pymupdf.Rect(0, 0, img.width, img.height),
                                                                      stream=buf.getvalue())
        return doc.tobytes()
