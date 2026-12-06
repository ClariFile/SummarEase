"""Camera photos and scans (JPG, PNG, HEIC/HEIF) read through the copied reader, which is left as it is (READER.md).

The photo is read once, read-only, and checked unchanged afterwards (the reader's read_snapshot). In memory it is
turned upright from its EXIF orientation, made grey, shrunk to MAX_SIDE, and evened out (shadows and uneven light
are taken away, so the reader's junk filter sees a page, not a photograph). It then becomes a one-page PDF in
memory, which the reader's own PDF parser reads: the whole picture is a suspected-unread page, so its OCR runs
offline through Tesseract, its text stays marked as OCR, and what couldn't be read is said, as for a scanned PDF.
Nothing is written anywhere. ClassiFile plans the same route in its reader for v1.1; when that comes back at a
tag, this module goes.
"""
import hashlib
import io
from pathlib import Path

import pymupdf
from PIL import Image, ImageChops, ImageFilter, ImageOps
from pillow_heif import register_heif_opener

from .reader import READERS, read_document
from .reader.common import ReadFailure, ReadResult, read_snapshot
from .reader.pdf import _parse
from .readmit import readmit

register_heif_opener()

PHOTOS = (".jpg", ".jpeg", ".png", ".heic", ".heif")
SUPPORTED = (*READERS, *PHOTOS)
MAX_SIDE = 3500      # pixels on the long side: a phone photo of a page at about 300 DPI
DPI = 300            # the PDF page is sized so the reader's OCR renders the picture at its own size
MIN_SIDE = 1200      # smaller pictures (screenshots, crops) are enlarged, up to 3 times: OCR wants letters about
                     # 20 px high. Larger ones are left alone: enlarging a 200 DPI photo made OCR miss lines
BACKGROUND_SIDE = 200  # the background is measured on a copy about this many pixels on its short side
MEDIANS = (5, 9)     # median windows, in pixels of that copy: about 2.5% and 4.5% of the short side. Each pixel's
                     # ink is its smaller distance: a band's edge, which only the larger window misreads, stays white
# ponytail: background by a local median and EXIF rotation only; no perspective correction (a page shot at a steep angle
# reads worse) and no orientation detection for photos that lost their EXIF. Add OpenCV page detection and
# Tesseract OSD if the owner's real photos show they matter. Bold strokes wider than half the median window
# (very large headlines) come out hollow; a larger window fixes them at the cost of shadow detail.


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
    record = _parse(to_pdf(clean(img)))
    record.format = "photo"
    record.metadata = {}    # the made-up PDF's own, not the photo's
    return record


def clean(img):
    """Upright, at most MAX_SIDE, small pictures enlarged, then writing as dark on plain white, whatever its colour.

    The background is measured, not assumed: a median over a small copy (it ignores the writing, which is the
    minority of nearby pixels, whatever its colour) gives each place's paper colour, shadow and light included.
    Each pixel's ink is how far it is from that colour, in the channel that differs most: black, blue, red or
    yellow writing on white or coloured paper, and white writing on a coloured band, all come out dark on white,
    and the desk around the page comes out white, as background."""
    img = ImageOps.exif_transpose(img)
    if "A" in img.getbands() or "transparency" in img.info:     # transparent parts show as white, as on screen
        img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img.convert("RGBA"))
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    if max(img.size) < MIN_SIDE:        # screenshots and small crops: OCR wants letters about 20 px high
        k = min(3.0, MIN_SIDE / max(img.size))
        img = img.resize((round(img.width * k), round(img.height * k)), Image.Resampling.LANCZOS)
    f = max(1, min(img.size) // BACKGROUND_SIDE)
    if min(img.size) // f < max(MEDIANS):
        return ImageOps.autocontrast(img.convert("L"), cutoff=1)
    small = img.reduce(f)
    ink = None
    for size in MEDIANS:
        background = small.filter(ImageFilter.MedianFilter(size)).resize(img.size, Image.Resampling.BILINEAR)
        # The background here and half a pixel of the small copy away on each side: a pixel on a blurred edge
        # between two colours (a band, the page against the desk) matches the colour beyond it, and is not taken
        # for ink. (A whole pixel away read fewer lines on the made-up photos; half a pixel read the most.)
        h = max(1, f // 2)
        for dx, dy in ((0, 0), (h, 0), (-h, 0), (0, h), (0, -h)):
            r, g, b = ImageChops.difference(img, ImageChops.offset(background, dx, dy)).split()
            here = ImageChops.lighter(ImageChops.lighter(r, g), b)
            ink = here if ink is None else ImageChops.darker(ink, here)   # the closest background wins
    return ImageOps.invert(ImageOps.autocontrast(ink, cutoff=(0, 1)))


def to_pdf(img):
    """One page, the picture filling it, as PDF bytes."""
    buf = io.BytesIO()
    img.save(buf, "PNG")
    w, h = (v * 72 / DPI for v in img.size)
    with pymupdf.open() as doc:
        doc.new_page(width=w, height=h).insert_image(pymupdf.Rect(0, 0, w, h), stream=buf.getvalue())
        return doc.tobytes()
