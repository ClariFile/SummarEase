"""The installed app's entry point (PyInstaller runs this file, not the package).

SummarEase.exe --check REPORT: no window; checks that this copy has what it runs on (its libraries, the picture-OCR
and AI-brief models, Tesseract's data, its worker processes) on an invented picture and PDF, offline, and writes one
line per check to REPORT. For trying an installed copy on another computer."""
import io
import multiprocessing
import os
import sys
import tempfile
import time
from pathlib import Path

WORDS = "Offline check 42"


def wait(job):
    while (res := job.poll()) is None or res[0] not in ("ok", "failed"):
        time.sleep(0.1)
    return res


def check(report):
    from PIL import Image, ImageDraw, ImageFont
    import pymupdf

    from summarease import brief, picture_ocr
    from summarease.reader.ocr import tessdata
    from summarease.worker import Job, call, read, read_image

    lines = []

    def step(name, fn):
        try:
            ok, detail = fn()
        except Exception as e:      # the error's type only
            ok, detail = False, type(e).__name__
        lines.append(f"{'ok    ' if ok else 'FAILED'} {name}: {detail}")

    def picture():
        img = Image.new("RGB", (900, 160), "white")
        ImageDraw.Draw(img).text((30, 45), WORDS, fill="black", font=ImageFont.load_default(size=56))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        status, (res, _) = wait(Job(read_image, buf.getvalue()))
        text = " ".join(u.ocr_text or "" for u in res.record.units) if res.record else ""
        return WORDS.casefold() in " ".join(text.split()).casefold(), f"{res.status}, read {text.strip()!r}"

    def pdf():
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "check.pdf"
            with pymupdf.open() as doc:
                doc.new_page().insert_text((72, 72), WORDS)
                doc.save(path)
            status, (res, _) = wait(Job(read, str(path)))
            return res.status == "ok", res.status

    def model():
        if not brief.installed():
            return False, "not installed (the summary shows as its lines only)"
        status, intact = wait(Job(call, brief.available, time_limit=brief.PREPARE_LIMIT))
        if not intact or status != "ok":
            return False, "failed its integrity check"
        brief.engine()
        return True, "present, intact and loads"

    def window():
        os.environ["QT_QPA_PLATFORM"] = "offscreen"     # built and closed, never shown
        from PySide6.QtWidgets import QApplication

        from summarease.app import MainWindow

        app = QApplication.instance() or QApplication([])
        win = MainWindow()
        win.show()
        app.processEvents()
        icon = not win.windowIcon().isNull()
        win.close()
        return icon, "opens, with its icon" if icon else "opens, without its icon"

    step("window", window)
    step("picture OCR models", lambda: (picture_ocr.available(), "present and intact"))
    step("picture read in a worker", picture)
    step("PDF read in a worker", pdf)
    step("Tesseract data for scanned PDFs", lambda: (tessdata() is not None, tessdata() or "not found"))
    step("AI brief model", model)
    Path(report).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if all(l.startswith("ok") for l in lines) else 1


if __name__ == "__main__":
    multiprocessing.freeze_support()    # the reader's and the AI brief's worker processes start from this exe too
    if len(sys.argv) == 3 and sys.argv[1] == "--check":
        sys.exit(check(sys.argv[2]))
    from summarease.app import main
    sys.exit(main())
