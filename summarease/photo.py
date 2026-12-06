"""Camera photos and scans (JPG, PNG, HEIC/HEIF) read through the copied reader, which is left as it is (READER.md).

The photo is read once, read-only, and checked unchanged afterwards (the reader's read_snapshot). In memory it is
turned upright from its EXIF orientation, made grey, shrunk to MAX_SIDE, and evened out (shadows and uneven light
are taken away, so the reader's junk filter sees a page, not a photograph). It then becomes a one-page PDF in
memory, which the reader's own PDF parser reads: the whole picture is a suspected-unread page, so its OCR runs
offline through Tesseract, its text stays marked as OCR, and what couldn't be read is said, as for a scanned PDF.
Nothing is written anywhere. ClassiFile plans the same route in its reader for v1.1; when that comes back at a
tag, this module goes.
"""
import io
from pathlib import Path

import pymupdf
from PIL import Image, ImageChops, ImageFilter, ImageOps
from pillow_heif import register_heif_opener

from .reader import READERS, read_document
from .reader.common import ReadFailure, read_snapshot
from .reader.pdf import _parse

register_heif_opener()

PHOTOS = (".jpg", ".jpeg", ".png", ".heic", ".heif")
SUPPORTED = (*READERS, *PHOTOS)
MAX_SIDE = 3500      # pixels on the long side: a phone photo of a page at about 300 DPI
DPI = 300            # the PDF page is sized so the reader's OCR renders the picture at its own size
REDUCE = 8           # the paper is estimated on a copy this many times smaller
# ponytail: global shadow removal and EXIF rotation only; no perspective correction (a page shot at a steep angle
# reads worse) and no orientation detection for photos that lost their EXIF. Add OpenCV page detection and
# Tesseract OSD if the owner's real photos show they matter.


def is_photo(path):
    return Path(path).suffix.lower() in PHOTOS


def read_file(path):
    """A ReadResult for any supported file: a photo through read_photo, a document through the reader."""
    return read_photo(path) if is_photo(path) else read_document(path)


def read_photo(path):
    return read_snapshot(path, _record, "photo")


def _record(data):
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:       # damaged, truncated, too large (decompression-bomb guard) or not a picture
        raise ReadFailure("unreadable picture") from None
    record = _parse(to_pdf(clean(img)))
    record.format = "photo"
    record.metadata = {}    # the made-up PDF's own, not the photo's
    return record


def clean(img):
    """Upright, grey, at most MAX_SIDE, dark text on even white paper."""
    img = ImageOps.exif_transpose(img)
    if "A" in img.getbands() or "transparency" in img.info:     # transparent parts show as white, as on screen
        img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img.convert("RGBA"))
    img = img.convert("L")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    if img.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0)) < 110:
        img = ImageOps.invert(img)      # light writing on a dark board or slide
    if min(img.size) >= REDUCE * 8:
        # The paper without the writing: the lightest nearby value on a small copy, smoothed, at full size. Taking
        # the picture from it leaves the writing on flat white whatever the light or shadow was.
        small = img.reduce(REDUCE).filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(3))
        paper = small.resize(img.size, Image.Resampling.BILINEAR)
        img = ImageChops.invert(ImageChops.subtract(paper, img))
    return ImageOps.autocontrast(img, cutoff=1)


def to_pdf(img):
    """One page, the picture filling it, as PDF bytes."""
    buf = io.BytesIO()
    img.save(buf, "PNG")
    w, h = (v * 72 / DPI for v in img.size)
    with pymupdf.open() as doc:
        doc.new_page(width=w, height=h).insert_image(pymupdf.Rect(0, 0, w, h), stream=buf.getvalue())
        return doc.tobytes()
