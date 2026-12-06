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
    assert found(unit.ocr_text) >= 0.9                    # upright, shadow and all: almost every word
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before == res.sha256
    assert sorted(p.name for p in tmp_path.iterdir()) == [name]  # nothing written next to it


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

def test_the_picture_is_uprighted_whitened_and_bounded_not_enlarged():
    rgba = Image.new("RGBA", (5000, 300), (0, 0, 0, 0))                   # transparent: white, as on screen
    out = photo.prepare(rgba)
    assert out.mode == "RGB" and max(out.size) == photo.MAX_SIDE and out.getextrema()[0][0] == 255
    exif = Image.Exif()
    exif[0x0112] = 6
    buf = io.BytesIO()
    Image.new("RGB", (400, 200), "white").save(buf, "JPEG", exif=exif)
    assert photo.prepare(Image.open(buf)).size == (200, 400)


@pytest.fixture(autouse=True)
def _fresh_ocr_cache():
    """available() caches whether the models are present and intact; clear it around each test, so one test's
    monkeypatched MODELS never leaks into the next."""
    from summarease import picture_ocr

    cached = picture_ocr.available          # the real cached function, even if a test monkeypatches the attribute
    cached.cache_clear()
    yield
    cached.cache_clear()


class FakeEngine:
    """What RapidOCR returns: boxes (four corners each), texts and confidences."""
    def __init__(self, lines):
        self.lines = lines

    def __call__(self, img):
        from types import SimpleNamespace

        boxes = [[[10, y], [300, y], [300, y + 20], [10, y + 20]] for y in range(10, 10 + 30 * len(self.lines), 30)]
        return SimpleNamespace(boxes=boxes or None, txts=tuple(t for t, _ in self.lines) or None,
                               scores=tuple(c for _, c in self.lines) or None)


def read_with(monkeypatch, lines):
    from summarease import picture_ocr

    monkeypatch.delenv("CLASSIFILE_OCR", raising=False)
    monkeypatch.setattr(picture_ocr, "available", lambda: True)
    monkeypatch.setattr(picture_ocr, "engine", lambda: FakeEngine(lines))
    return photo.read_bytes(png(Image.new("RGB", (400, 300), "white"))).record


def png(img):
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_unsure_and_junk_lines_are_left_out_and_counted_as_unread(monkeypatch):
    rec = read_with(monkeypatch, [("Seeds arrive next week", 0.97), ("Bring gloves", 0.31), ("ee oe ae", 0.9),
                                  ("Contact: plots@example.org", 0.95)])
    u = rec.units[0]
    assert u.ocr_status == "done" and rec.ocr["engine"].startswith("rapidocr")
    assert u.ocr_text.splitlines() == ["Seeds arrive next week", "Contact: plots@example.org"]   # email: readmit
    assert u.ocr_discarded_chars == len("Bringgloves") + len("eeoeae")
    assert [b.kind for b in from_record(rec)][:3] == ["label", "note", "ocr"]


def test_a_picture_without_text_is_said_to_have_none(monkeypatch):
    u = read_with(monkeypatch, []).units[0]
    assert (u.ocr_status, u.ocr_text, u.ocr_pictures) == ("no_text", None, [{"picture": 0, "outcome": "no_text"}])


def test_without_the_models_pictures_are_said_to_be_unread(monkeypatch):
    from summarease import picture_ocr

    monkeypatch.delenv("CLASSIFILE_OCR", raising=False)
    monkeypatch.setattr(picture_ocr, "MODELS", picture_ocr.MODELS / "missing")
    rec = photo.read_bytes(png(Image.new("RGB", (400, 300), "white"))).record
    assert rec.units[0].ocr_status == "unavailable" and not rec.ocr["available"]
    assert from_record(rec)[0].kind == "gaps"


def test_an_engine_failure_is_said_and_names_no_text(monkeypatch, caplog):
    import logging

    from summarease import picture_ocr

    def broken(img):
        raise RuntimeError("secret words from the page")

    monkeypatch.delenv("CLASSIFILE_OCR", raising=False)
    monkeypatch.setattr(picture_ocr, "available", lambda: True)
    monkeypatch.setattr(picture_ocr, "engine", lambda: broken)
    with caplog.at_level(logging.DEBUG, logger="summarease"):
        u = photo.read_bytes(png(Image.new("RGB", (400, 300), "white"))).record.units[0]
    assert u.ocr_status == "failed" and u.ocr_pictures[0]["outcome"] == "engine_failed"
    assert "secret words from the page" not in caplog.text and "RuntimeError" in caplog.text   # type only


def test_no_ocr_text_reaches_the_logs(monkeypatch, caplog):
    """What the picture said must never be in a log line (record rule 8), read or failed."""
    import logging

    lines = [("Confidential invented sentence alpha", 0.95), ("Faint invented phrase beta", 0.2)]
    with caplog.at_level(logging.DEBUG, logger="summarease"):
        read_with(monkeypatch, lines)
    for word in ("Confidential", "alpha", "Faint", "beta"):
        assert word not in caplog.text


@pytest.mark.ocr
def test_the_models_are_verified_and_a_tampered_model_is_refused(monkeypatch, tmp_path):
    import shutil

    from summarease import picture_ocr

    assert picture_ocr.available()                       # the models fetched at setup are present and intact
    shutil.copytree(picture_ocr.MODELS, tmp_path / "ocr")
    rec = tmp_path / "ocr" / picture_ocr.FILES["Rec"]
    data = bytearray(rec.read_bytes())
    data[1000] ^= 0xFF                                    # one byte changed: the recogniser no longer matches
    rec.write_bytes(bytes(data))
    monkeypatch.setattr(picture_ocr, "MODELS", tmp_path / "ocr")
    monkeypatch.delenv("CLASSIFILE_OCR", raising=False)
    picture_ocr.available.cache_clear()                  # MODELS just changed
    assert not picture_ocr.available()                   # refused, not run
    u = photo.read_bytes(png(Image.new("RGB", (400, 300), "white"))).record.units[0]
    assert u.ocr_status == "unavailable"


@pytest.mark.ocr
def test_ocr_reads_with_the_network_unreachable(monkeypatch):
    """The models are given by path and verified; reading never touches the network (record C2)."""
    import socket

    from PIL import ImageDraw

    def no_network(*a, **k):
        raise AssertionError("OCR tried to use the network")

    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.delenv("CLASSIFILE_OCR", raising=False)
    img = Image.new("RGB", (520, 140), "white")
    ImageDraw.Draw(img).text((20, 45), "Offline invented words", fill="black", font_size=44)
    text = photo.read_bytes(png(img)).record.units[0].ocr_text or ""
    assert "invented" in text.lower()


def test_the_readers_own_ocr_switch_is_left_as_it_was(monkeypatch, tmp_path):
    import os

    monkeypatch.delenv("CLASSIFILE_OCR", raising=False)
    photo.read_file(camera_photo(tmp_path / "p.jpg"))
    assert "CLASSIFILE_OCR" not in os.environ
