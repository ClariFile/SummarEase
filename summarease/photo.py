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
from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat
from pillow_heif import register_heif_opener

from .reader import READERS, read_document
from .reader.common import ReadFailure, ReadResult, read_snapshot
from .reader.pdf import _parse
from .reader.ocr import _EDGE_PUNCT, _wordlike
from .readmit import readmit, structured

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
THIN = 280            # the grey reading thins strokes by about 1/THIN of the short side on each side
ADD_SHARE = 0.5      # a further reading adds lines of its own only if at least this share of what it read was kept
READ_AGAIN = ("done", "partial", "no_text")   # OCR ran: worth a second reading of the plain picture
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
    img = prepare(img)
    record = readmit(_parse(to_pdf(ink(img))))
    if record.units[0].ocr_status in READ_AGAIN:
        g = grey(img)
        for again in (g, thin(g)):
            merge(record.units[0], readmit(_parse(to_pdf(again))).units[0])
    record.format = "photo"
    record.metadata = {}    # the made-up PDF's own, not the photo's
    return record


def clean(img):
    return ink(prepare(img))


def prepare(img):
    """Upright, transparent parts white, RGB, at most MAX_SIDE, small pictures enlarged."""
    img = ImageOps.exif_transpose(img)
    if "A" in img.getbands() or "transparency" in img.info:     # transparent parts show as white, as on screen
        img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img.convert("RGBA"))
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    if max(img.size) < MIN_SIDE:        # screenshots and small crops: OCR wants letters about 20 px high
        k = min(3.0, MIN_SIDE / max(img.size))
        img = img.resize((round(img.width * k), round(img.height * k)), Image.Resampling.LANCZOS)
    return img


def grey(img):
    """The second reading: the prepared picture in grey, stretched, dark text on light. It reads what ink() loses:
    letters with strokes wider than the median window (big bold headlines), which ink() leaves hollow."""
    g = ImageOps.autocontrast(img.convert("L"), cutoff=1)
    return ImageOps.invert(g) if ImageStat.Stat(g).median[0] < 128 else g


def thin(g):
    """The third reading: grey()'s picture with its strokes thinned, which parts very heavy letters that touch (OCR
    took "240Hz GAMING" in Impact for a picture until they were parted). It erases small text, which ink() reads;
    less heavy headlines read better unthinned, in grey(), so both are read."""
    return g.filter(ImageFilter.MaxFilter(2 * (min(g.size) // THIN) + 1))


def ink(img):
    """Writing as dark on plain white, whatever its colour, from a prepared picture.

    The background is measured, not assumed: a median over a small copy (it ignores the writing, which is the
    minority of nearby pixels, whatever its colour) gives each place's paper colour, shadow and light included.
    Each pixel's ink is how far it is from that colour, in the channel that differs most: black, blue, red or
    yellow writing on white or coloured paper, and white writing on a coloured band, all come out dark on white,
    and the desk around the page comes out white, as background."""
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


def score(line):
    """How much of a line reads as text: the characters of its word-like tokens (the reader's test, or a number,
    email, web address or code) less those of the others. "240Hz GAMING" scores 11, "eShay MATIN Fas GANING" 9."""
    return sum(len(t.strip(_EDGE_PUNCT)) * (1 if _wordlike(t) or structured(t) else -1) for t in line.split())


def _overlap(a, b):
    """Two lines in the same place: they share at least half the smaller one's height, and some width."""
    if not a or not b:
        return False
    tall = min(a[3] - a[1], b[3] - b[1])
    return min(a[3], b[3]) - max(a[1], b[1]) > tall / 2 and min(a[2], b[2]) > max(a[0], b[0])


def merge(u, other):
    """Put into u (the ink reading) the kept lines of other (a further reading) that read better: one that scores
    above the kept lines it overlaps (which then go), or one where u kept nothing if other read mostly text
    (ADD_SHARE: a reading that is mostly junk on this picture may improve u's lines, never add its own). u's order
    is kept; a line taken from other goes before the first of u's lines that starts below it."""
    lines = [l for pic in u.ocr_layout or () for b in pic["blocks"] for l in b["lines"]]
    theirs = [l for pic in other.ocr_layout or () for b in pic["blocks"] for l in b["lines"]]
    size = sum(len("".join(l["text"].split())) for l in theirs)
    may_add = size and sum(len("".join(l["text"].split())) for l in theirs if l.get("kept")) / size >= ADD_SHARE
    added = 0
    for t in (l for l in theirs if l.get("kept")):
        rivals = [l for l in lines if l.get("kept") and _overlap(l["bbox"], t["bbox"])]
        if (not rivals and not may_add) or any(_overlap(l["bbox"], t["bbox"]) and " ".join(l["text"].split()) == " ".join(t["text"].split())
               for l in lines) or score(t["text"]) <= sum(score(l["text"]) for l in rivals):
            continue
        for l in rivals:
            l["kept"] = False
        below = next((i for i, l in enumerate(lines) if l["bbox"] and l["bbox"][1] > t["bbox"][1]), len(lines))
        lines.insert(below, dict(t))
        added += 1
    if not added:
        return
    region = u.ocr_layout[0]["region"] if u.ocr_layout else None
    u.ocr_layout = [{"picture": 0, "region": region, "blocks": [{"bbox": None, "lines": lines}]}]
    u.ocr_text = "\n".join(" ".join(l["text"].split()) for l in lines if l.get("kept")) or None
    if u.ocr_text and u.ocr_status == "no_text":
        u.ocr_status = "done"
        u.ocr_pictures = [dict(o, outcome="read") if o.get("outcome") == "no_text" else o for o in u.ocr_pictures or ()]


def to_pdf(img):
    """One page, the picture filling it, as PDF bytes."""
    buf = io.BytesIO()
    img.save(buf, "PNG")
    w, h = (v * 72 / DPI for v in img.size)
    with pymupdf.open() as doc:
        doc.new_page(width=w, height=h).insert_image(pymupdf.Rect(0, 0, w, h), stream=buf.getvalue())
        return doc.tobytes()
