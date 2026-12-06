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
    assert photo.clean(Image.open(buf)).size == (600, 1200)       # upright, and small: enlarged 3 times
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


def coloured_photo(path):
    """Invented lines in colour, one white on a red band, on a cream page photographed with a shadow and a desk."""
    doc = pymupdf.open()
    p = doc.new_page(width=420, height=330)
    p.draw_rect(p.rect, color=None, fill=(1, .95, .7))
    lines = [("Bring your own gloves", (1, .85, 0), None), ("Seeds arrive next week", (1, .6, .1), None),
             ("Members get free compost", (1, 1, 1), (.85, .1, .1)), ("Contact: plots@example.org", (0, 0, 0), None)]
    for i, (t, colour, band) in enumerate(lines):
        y = 60 + 60 * i
        if band:
            p.draw_rect(pymupdf.Rect(20, y - 26, 400, y + 10), color=None, fill=band)
        p.insert_text((30, y), t, fontsize=18, color=colour)
    img = Image.open(io.BytesIO(p.get_pixmap(dpi=300).tobytes("png"))).convert("RGB")
    img = img.rotate(1.5, expand=True, fillcolor=(90, 80, 70))
    w, h = img.size
    light = Image.linear_gradient("L").resize((w, h)).rotate(90).point(lambda v: 90 + v * 165 // 255)
    img = Image.composite(img, Image.new("RGB", (w, h), (40, 35, 30)), light).filter(ImageFilter.GaussianBlur(1.0))
    img.save(path, "JPEG", quality=85)
    return path, [t for t, _, _ in lines]


@pytest.mark.ocr
def test_coloured_writing_bands_and_an_email_are_all_read(tmp_path):
    path, lines = coloured_photo(tmp_path / "c.jpg")
    text = " ".join(photo.read_file(path).record.units[0].ocr_text.split())
    assert [t for t in lines[:3] if t not in text] == []         # yellow, orange, and white on a red band
    assert "Contact:" in text and "@example.org" in text           # the email line, kept (OCR may misread a letter)


def test_the_cleaning_leaves_coloured_writing_dark_on_white():
    img = Image.new("RGB", (1800, 1200), (255, 242, 180))                    # cream paper, not enlarged
    for x0, colour in ((200, (255, 215, 0)), (800, (230, 30, 30))):          # yellow and red strokes
        Image.Image.paste(img, colour, (x0, 560, x0 + 400, 576))
    Image.Image.paste(img, (200, 20, 20), (0, 900, 1800, 1040))               # a red band
    Image.Image.paste(img, (255, 255, 255), (600, 962, 1200, 978))            # white writing on it
    out = photo.clean(img)
    assert out.size == img.size
    assert out.getpixel((400, 568)) < 80 and out.getpixel((1000, 568)) < 80  # both strokes dark
    assert out.getpixel((100, 200)) > 200 and out.getpixel((100, 940)) > 200 # paper and band both white
    assert out.getpixel((900, 970)) < 80                                      # white writing comes out dark
    assert out.crop((0, 890, 1800, 910)).getextrema()[0] > 150                # no outline along the band's edge


def headline_photo(path, font):
    """An invented headline in a very heavy font, white on a dark gradient, with a small line under it."""
    from PIL import ImageDraw, ImageFont

    img = Image.linear_gradient("L").rotate(90).resize((1600, 700))
    img = Image.merge("RGB", [img.point(lambda v, a=a, b=b: a + (b - a) * v // 255) for a, b in ((10, 60), (20, 10),
                                                                                                    (60, 90))])
    d = ImageDraw.Draw(img)
    d.text((80, 120), "240Hz GAMING", font=ImageFont.truetype(font, 150), fill="white")
    d.text((90, 420), "Fast panel with quick response", font=ImageFont.truetype("arial.ttf", 56), fill="white")
    img.save(path, "PNG")
    return path


@pytest.mark.ocr
def test_a_heavy_headline_is_read_and_the_small_line_too(tmp_path):
    font = "C:/Windows/Fonts/impact.ttf"
    if not os.path.isfile(font):
        pytest.skip("needs Windows' Impact font")
    text = " ".join(photo.read_file(headline_photo(tmp_path / "h.png", font)).record.units[0].ocr_text.split())
    assert "240Hz GAMING" in text and "Fast panel with quick response" in text


def unit(*lines):
    """A unit as the reader leaves it: one picture, lines (text, top, kept) a tenth of the page high."""
    from types import SimpleNamespace

    ls = [{"text": t, "bbox": [0.05, y, 0.9, y + 0.1], "kept": k} for t, y, k in lines]
    return SimpleNamespace(ocr_layout=[{"picture": 0, "region": None, "blocks": [{"bbox": None, "lines": ls}]}],
                           ocr_text="\n".join(t for t, _, k in lines if k), ocr_status="done",
                           ocr_pictures=[{"picture": 0, "outcome": "read"}])


def test_the_readings_merge_line_by_line():
    u = unit(("eShay MATIN Fas GANING", 0.1, True), ("Fast panel with quick response", 0.5, True))
    photo.merge(u, unit(("240Hz GAMING", 0.11, True), ("Fast panel wth", 0.5, True), ("Order today", 0.8, True)))
    assert u.ocr_text.splitlines() == ["240Hz GAMING", "Fast panel with quick response", "Order today"]
    same = unit(("Fast panel with quick response", 0.5, True))
    photo.merge(same, unit(("Fast panel with quick response", 0.5, True)))
    assert same.ocr_text == "Fast panel with quick response"          # read twice, shown once
    empty = unit(("ooe ee", 0.3, False))
    empty.ocr_text, empty.ocr_status, empty.ocr_pictures = None, "no_text", [{"picture": 0, "outcome": "no_text"}]
    photo.merge(empty, unit(("240Hz GAMING", 0.3, True)))
    assert (empty.ocr_text, empty.ocr_status, empty.ocr_pictures[0]["outcome"]) == ("240Hz GAMING", "done", "read")


def test_the_score_prefers_real_words():
    assert photo.score("240Hz GAMING") > photo.score("eShay MATIN Fas GANING") > photo.score("�� <o�o<�")


def test_a_reading_that_is_mostly_junk_may_improve_lines_but_not_add_its_own():
    u = unit(("eShay MATIN Fas", 0.1, True), ("Show more", 0.5, True))
    junky = unit(("240Hz ULTRA FAST", 0.11, True), ("Seton", 0.3, True), ("ee oe ae", 0.6, False),
                 ("iia rae ar op taal ree ea yee", 0.7, False), ("eet te woe", 0.8, False))
    photo.merge(u, junky)
    assert u.ocr_text.splitlines() == ["240Hz ULTRA FAST", "Show more"]        # improved; "Seton" not added
