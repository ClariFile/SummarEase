"""The Original pane: the file itself, drawn as page pictures, read-only, so the extracted text and the summary can be
matched against it (owner's decision, 2026-12-06).

PDFs are drawn by PyMuPDF, photos and pasted pictures by Pillow, from the same bytes the text was read from (checked
by hash). Word, PowerPoint and ODT files are turned into a PDF by the installed Microsoft Office (Word or PowerPoint),
from a copy in the system's temporary folder: the original is never opened by Office, and nothing is written next to
it. The copy and its PDF are deleted afterwards; a folder left by a stopped conversion is removed the next time. Each
page goes to the window as it is drawn, with its words and where they are, so a line of the text can be found on the
page (locate). No document text is logged.
"""
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WIDTH = 1200          # pixels a page is drawn across
QUALITY = 82          # JPEG quality of a drawn page
MAX_PAGES = 500       # ponytail: a longer document shows its first 500 pages; page in on demand if that matters
OFFICE = {".docx": "Word", ".odt": "Word", ".pptx": "PowerPoint"}
OFFICE_LIMIT = 150    # seconds for Office to make the pages
TEMP_PREFIX = "summarease-pages-"
STALE = 600           # seconds (well past OFFICE_LIMIT) after which a temporary folder left by a stopped conversion is removed
PHOTOS = (".jpg", ".jpeg", ".png", ".heic", ".heif")

WORD = r"""$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject Word.Application
$d = $null
try {
  $app.Visible = $false; $app.DisplayAlerts = 0; $app.AutomationSecurity = 3
  $d = $app.Documents.Open('{src}', $false, $true, $false, 'x')
  $d.ExportAsFixedFormat('{out}', 17)
} finally {
  if ($d) { try { $d.Close([ref]0) } catch {} }
  if ($app.Documents.Count -eq 0) { try { $app.Quit() } catch {} }
  $app = $null
  {clean}
}
"""
POWERPOINT = r"""$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
$s = $null
try {
  $app.DisplayAlerts = 1; $app.AutomationSecurity = 3
  $s = $app.Presentations.Open('{src}', -1, 0, 0)
  foreach ($slide in $s.Slides) { if ($slide.SlideShowTransition.Hidden) { $slide.SlideShowTransition.Hidden = 0 } }
  $s.SaveAs('{out}', 32)
} finally {
  if ($s) { try { $s.Close() } catch {} }
  if ($app.Presentations.Count -eq 0) { try { $app.Quit() } catch {} }
  $app = $null
  {clean}
}
"""
CLEAN = r"""if (-not (Get-Process -Id {owner} -ErrorAction SilentlyContinue)) {
    foreach ($i in 1..40) {
      Remove-Item -LiteralPath '{tmp}' -Recurse -Force -ErrorAction SilentlyContinue
      if (-not (Test-Path -LiteralPath '{tmp}')) { break }
      Start-Sleep -Milliseconds 250
    }
  }"""
# A stopped job (another file opened, the window closed) can't remove its temporary copy, but its script goes on: with
# the job gone, the script removes the copy itself once Office is done with it.
# Word: read-only, not in the recent files, macros off, alerts off, a dummy password so a protected file fails rather
# than waiting on a dialog. PowerPoint: read-only, no window; hidden slides are shown in memory (the temporary copy is
# never saved) so the pages match the slides. Whatever fails, the document opened here is closed, and Office is
# closed unless it has other documents open (the person's own).


class Unavailable(Exception):
    """A fixed reason the pages can't be shown. Never document text, paths or Office's own messages."""


def render_file(conn, path, sha256):
    """Worker target: ("page", number, width, height, jpeg, words) for each page as it is drawn, then ("ok", pages) or
    ("failed", reason). words: [(x0, y0, x1, y1, word)], as shares of the page's width and height."""
    _run(conn, lambda: _file_pages(Path(path), sha256))


def render_bytes(conn, data):
    """Worker target for a pasted or dropped picture, given as bytes: one page. Nothing is written."""
    _run(conn, lambda: [_picture_page(data)])


def _run(conn, make):
    try:
        n = 0
        for n, page in enumerate(make(), 1):
            conn.send(("page", n, *page))
        conn.send(("ok", n))
    except Unavailable as e:
        conn.send(("failed", str(e)))
    except Exception as e:      # the reason is the error's type only
        conn.send(("failed", f"error while drawing the pages ({type(e).__name__})"))
    conn.close()


def _file_pages(path, sha256):
    ext = path.suffix.lower()
    if ext in OFFICE:
        return _pdf_pages(_office_pdf(path, sha256))
    with open(path, "rb") as f:
        data = f.read()
    if sha256 and hashlib.sha256(data).hexdigest() != sha256:
        raise Unavailable("the file changed after it was read; open it again")
    return [_picture_page(data)] if ext in PHOTOS else _pdf_pages(data)


def _pdf_pages(data):
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise Unavailable("it is protected by a password")
        for page in doc.pages(0, min(len(doc), MAX_PAGES)):
            r = page.rect
            zoom = min(4.0, WIDTH / r.width)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            words = []
            for x0, y0, x1, y1, text, *_ in page.get_text("words"):
                q = pymupdf.Rect(x0, y0, x1, y1) * page.rotation_matrix
                words.append((round(q.x0 / r.width, 4), round(q.y0 / r.height, 4), round(q.x1 / r.width, 4),
                              round(q.y1 / r.height, 4), text))
            yield pix.width, pix.height, pix.tobytes("jpg", jpg_quality=QUALITY), words


def _picture_page(data):
    """A photo or picture, upright as it was read (photo.prepare), so OCR's positions on it match."""
    from PIL import Image

    from .photo import prepare

    img = prepare(Image.open(io.BytesIO(data)))
    if img.width > WIDTH:
        img = img.resize((WIDTH, round(img.height * WIDTH / img.width)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=QUALITY)
    return img.width, img.height, buf.getvalue(), []


# -- Office -------------------------------------------------------------------------------------------------------
def office_installed(app):
    """Word or PowerPoint can be started by automation on this computer."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, f"{app}.Application\\CLSID"))
        return True
    except OSError:
        return False


def _office_pdf(path, sha256):
    app = OFFICE[path.suffix.lower()]
    if not office_installed(app):
        raise Unavailable(f"Word, PowerPoint and ODT files are drawn by Microsoft {app}, which isn't installed")
    clear_stale()
    tmp = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX))
    try:
        src = tmp / f"document{path.suffix.lower()}"
        shutil.copyfile(path, src)       # the original is only read; Office opens this copy
        if sha256 and _sha256(src) != sha256:
            raise Unavailable("the file changed after it was read; open it again")
        out = tmp / "document.pdf"
        script = (WORD if app == "Word" else POWERPOINT).replace("{clean}", CLEAN)
        for name, value in (("{owner}", os.getpid()), ("{tmp}", _ps(tmp)), ("{src}", _ps(src)), ("{out}", _ps(out))):
            script = script.replace(name, str(value))
        image = "WINWORD.EXE" if app == "Word" else "POWERPNT.EXE"
        before = _pids(image)
        try:
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                            script], capture_output=True, timeout=OFFICE_LIMIT,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            for pid in _pids(image) - before:     # only an Office this conversion started, never the person's own
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            raise Unavailable(f"Microsoft {app} took too long to draw the pages") from None
        if not out.is_file():           # Office's own message is not passed on: it may name the file
            raise Unavailable(f"Microsoft {app} couldn't draw the pages")
        return out.read_bytes()
    finally:
        for _ in range(40):         # Office can hold the copy for a moment after it quits: try for up to 10 s
            shutil.rmtree(tmp, ignore_errors=True)
            if not tmp.exists():
                break
            time.sleep(0.25)


def _ps(path):
    return str(path).replace("'", "''")      # inside a PowerShell single-quoted string


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _pids(image):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {image}", "/FO", "CSV", "/NH"], capture_output=True,
                         text=True, creationflags=flags).stdout
    return {int(m[1]) for m in re.finditer(r'^"[^"]+","(\d+)"', out, re.M)}


def clear_stale():
    """Remove temporary folders nothing uses any more (a computer that stopped mid-way, say): at start and before a
    conversion."""
    now = time.time()
    for d in Path(tempfile.gettempdir()).glob(f"{TEMP_PREFIX}*"):
        try:
            if now - d.stat().st_mtime > STALE:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


# -- finding text on the pages ------------------------------------------------------------------------------------
def key(text):
    """Letters and digits only, in lower case: line breaks, hyphenation, spacing and punctuation don't matter."""
    return re.sub(r"[\W_]+", "", text.casefold())


def index(words):
    """A page's words as one key string, with the word each character comes from."""
    parts, owner = [], []
    for i, w in enumerate(words):
        k = key(w[4])
        parts.append(k)
        owner += [i] * len(k)
    return "".join(parts), owner


def locate(pages, text, near=None):
    """(page, [word indexes]) where text is on the original, on the page nearest `near` that has it; for a long line
    not found whole (it runs onto the next page), its start. None if it isn't found. pages: {number: index(words)}."""
    want = key(text)
    if len(want) < 4:
        return None
    order = sorted(pages, key=lambda p: (abs(p - near) if near else 0, p))
    for probe in dict.fromkeys((want, want[:80], want[:40], want[:20])):
        for p in order:
            s, owner = pages[p]
            at = s.find(probe)
            if at >= 0:
                return p, sorted(set(owner[at:at + len(probe)]))
    return None
