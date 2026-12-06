"""Camera photos and scans (JPG, PNG, HEIC): read offline through the copied reader's PDF path and its OCR, left
unchanged, their text marked as OCR, and gaps said. The photos are made here from invented text, with what a phone
adds: a shadow across the page, blur, noise, a slight tilt, JPEG compression and a sideways EXIF orientation."""
import hashlib
import io
import os
import random

import pymupdf
import pytest
from PIL import Image, ImageFilter

from summarease import checks, photo
from summarease.readable import from_record
from summarease.summarize import LEVELS, source_from_record, summarize

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TEXT = ["Invented field notes for the test", "The river level rose during the night",
        "Volunteers moved the equipment uphill", "Pumps were checked again at noon"]


def page(width=420, height=300):
    doc = pymupdf.open()
    p = doc.new_page(width=width, height=height)
    for i, t in enumerate(TEXT):
        p.insert_text((30, 60 + 50 * i), t, fontsize=18)
    return Image.open(io.BytesIO(p.get_pixmap(dpi=300).tobytes("png"))).convert("RGB")


def camera_photo(path, fmt="JPEG"):
    img = page().rotate(2.5, expand=True, fillcolor=(90, 80, 70))
    w, h = img.size
    light = Image.linear_gradient("L").resize((w, h)).rotate(90).point(lambda v: 90 + v * 165 // 255)
    img = Image.composite(img, Image.new("RGB", (w, h), (40, 35, 30)), light).filter(ImageFilter.GaussianBlur(1.2))
    px, rnd = img.load(), random.Random(1)
    for _ in range(w * h // 20):
        x, y = rnd.randrange(w), rnd.randrange(h)
        px[x, y] = (max(0, min(255, px[x, y][0] + rnd.randint(-25, 25))),) * 3
    exif = Image.Exif()
    if fmt == "JPEG":   # stored sideways, as a phone held upright stores it. HEIF keeps its rotation in the file
        exif[0x0112] = 6  # itself (pillow-heif applies it on reading), and pillow-heif cannot write one: upright
        img = img.rotate(90, expand=True)
    img.save(path, fmt, quality=80, exif=exif)
    return path


def found(text):
    return sum(w in (text or "") for w in " ".join(TEXT).split()) / len(" ".join(TEXT).split())


@pytest.mark.ocr
@pytest.mark.parametrize("name, fmt", [("p.jpg", "JPEG"), ("p.heic", "HEIF")])
def test_a_camera_photo_is_read_by_ocr_and_left_unchanged(tmp_path, name, fmt):
    path = camera_photo(tmp_path / name, fmt)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    res = photo.read_file(path)
    assert res.status == "ok", res.reason
    unit = res.record.units[0]
    assert res.record.format == "photo" and unit.ocr_status == "done" and not unit.text.strip()
    assert found(unit.ocr_text) >= 0.9                    # upright, shadow taken away: almost every word
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before == res.sha256
    assert sorted(p.name for p in tmp_path.iterdir()) == [name]  # nothing written next to it


@pytest.mark.ocr
def test_the_cleaning_is_what_reads_the_shadowed_words(tmp_path):
    from PIL import ImageOps

    from summarease.reader.pdf import _parse

    path = camera_photo(tmp_path / "p.jpg")
    raw = _parse(photo.to_pdf(ImageOps.exif_transpose(Image.open(path)).convert("L"))).units[0].ocr_text
    assert found(photo.read_photo(path).record.units[0].ocr_text) > found(raw)


@pytest.mark.ocr
def test_a_photo_summary_is_marked_ocr_at_every_level(tmp_path):
    rec = photo.read_file(camera_photo(tmp_path / "p.jpg")).record
    blocks = from_record(rec)
    assert [b.kind for b in blocks][:3] == ["label", "note", "ocr"]          # shown under the OCR caption
    src = source_from_record(rec, blocks)
    sums = {lvl: summarize(src, lvl) for lvl in LEVELS}
    for s in sums.values():
        assert s.lines and all(l.kind == "ocr" for l in s.lines)
        assert not checks.within_budget(s, blocks) and not checks.gaps_disclosed(s, blocks, rec)
    assert not checks.nested(sums)


def test_with_ocr_off_the_photo_is_said_to_be_unread(tmp_path):
    rec = photo.read_file(camera_photo(tmp_path / "p.jpg")).record
    assert rec.units[0].ocr_status == "disabled"
    blocks = from_record(rec)
    assert blocks[0].kind == "gaps" and any(b.kind == "gap" for b in blocks)


@pytest.mark.parametrize("data", [b"not a picture", b"\xff\xd8\xff\xe0 truncated jpeg"])
def test_an_unreadable_picture_fails_with_a_plain_reason(tmp_path, data):
    path = tmp_path / "bad.jpg"
    path.write_bytes(data)
    res = photo.read_file(path)
    assert (res.status, res.reason) == ("failed", "unreadable picture")


def test_the_cleaning_uprights_whitens_and_bounds_the_picture():
    rgba = Image.new("RGBA", (5000, 300), (0, 0, 0, 0))                   # transparent: white, as on screen
    out = photo.clean(rgba)
    assert out.mode == "L" and max(out.size) == photo.MAX_SIDE and out.getextrema()[0] > 200
    exif = Image.Exif()
    exif[0x0112] = 6
    buf = io.BytesIO()
    Image.new("RGB", (400, 200), "white").save(buf, "JPEG", exif=exif)
    assert photo.clean(Image.open(buf)).size == (200, 400)
    dark = Image.new("L", (400, 400), 20)                                 # a blackboard comes out light
    assert photo.clean(dark).getpixel((200, 200)) > 200


def test_the_app_opens_a_photo(tmp_path):
    from test_app import read_in, summarize_in

    from PySide6.QtWidgets import QApplication

    from summarease.app import MainWindow

    app = QApplication.instance() or QApplication([])
    w = MainWindow()
    try:
        read_in(w, camera_photo(tmp_path / "p.jpg"))
        assert w.source and "Page 1" in w.source_view.toPlainText()
        summarize_in(w, "key")
        assert w.summary is not None
    finally:
        w.close()
        app.processEvents()
