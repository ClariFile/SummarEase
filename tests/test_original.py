"""The Original pane's pages (original.py): drawn from the same bytes the text was read from, read-only, nothing
written next to the file; Word files through the installed Office from a temporary copy that is removed; and a line
of the extracted text found on its page despite line breaks and hyphenation."""
import hashlib
import io
import tempfile

import pytest
from PIL import Image

from office_fixtures import make_pptx
from summarease import original
from summarease.export import docx_bytes
from summarease.original import index, locate, render_bytes, render_file
from summarease.reader import read_document
from summarease.worker import Job
from test_app import wait
from tools.sample_docs import make_text_pdf


class Conn:
    def __init__(self):
        self.sent = []

    def send(self, msg):
        self.sent.append(msg)

    def close(self):
        pass


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def drawn(target, *args):
    conn = Conn()
    target(conn, *args)
    return conn.sent


def test_a_pdf_is_drawn_page_by_page_with_its_words_and_left_unchanged(tmp_path):
    pdf = make_text_pdf(tmp_path / "t.pdf", pages=3)
    before, files = sha(pdf), set(tmp_path.iterdir())
    sent = drawn(render_file, str(pdf), before)
    pages = [m for m in sent if m[0] == "page"]
    assert [m[1] for m in pages] == [1, 2, 3] and sent[-1] == ("ok", 3)
    _, _, w, h, jpeg, words = pages[0]
    assert jpeg[:2] == b"\xff\xd8" and w == original.WIDTH and h > w                    # a portrait page, as JPEG
    assert words and all(0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1 for x0, y0, x1, y1, _ in words)
    assert sha(pdf) == before and set(tmp_path.iterdir()) == files                     # read only; nothing beside it


def test_a_file_changed_since_it_was_read_is_not_drawn(tmp_path):
    pdf = make_text_pdf(tmp_path / "t.pdf", pages=1)
    sent = drawn(render_file, str(pdf), "0" * 64)
    assert sent == [("failed", "the file changed after it was read; open it again")]


def test_a_pasted_picture_is_one_page_and_nothing_is_written(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    buf = io.BytesIO()
    Image.new("RGB", (2400, 1200), "white").save(buf, "PNG")
    sent = drawn(render_bytes, buf.getvalue())
    assert [m[0] for m in sent] == ["page", "ok"] and sent[0][2:4] == (original.WIDTH, original.WIDTH // 2)
    assert not list(tmp_path.iterdir())


def test_a_line_is_found_on_its_page_despite_line_breaks_and_hyphenation():
    words = [(0.1, 0.1, 0.2, 0.12, "The"), (0.21, 0.1, 0.4, 0.12, "commit-"), (0.1, 0.14, 0.2, 0.16, "tee"),
             (0.21, 0.14, 0.4, 0.16, "recommends."), (0.1, 0.5, 0.3, 0.52, "Elsewhere")]
    pages = {1: index([(0, 0, 0.1, 0.1, "Other")]), 2: index(words), 3: index(words)}
    assert locate(pages, "The committee recommends.") == (2, [0, 1, 2, 3])
    assert locate(pages, "The committee recommends.", near=3) == (3, [0, 1, 2, 3])   # the page of its unit first
    assert locate(pages, "Nowhere in this document") is None


def test_a_long_line_running_onto_the_next_page_is_found_by_its_start():
    words = [(0, 0.9, 0.1, 0.92, w) for w in "A sentence that starts at the foot of a page".split()]
    pages = {4: index(words)}
    hit = locate(pages, "A sentence that starts at the foot of a page and goes on over the next page for a while.")
    assert hit and hit[0] == 4


@pytest.mark.office
def test_a_word_file_is_drawn_by_office_from_a_temporary_copy_that_is_removed(tmp_path, tmp_path_factory, monkeypatch):
    if not original.office_installed("Word"):
        pytest.skip("Microsoft Word isn't installed")
    doc = tmp_path / "invented.docx"
    doc.write_bytes(docx_bytes([("title", "Invented field notes"), ("body", "The river rose two metres overnight.")]))
    before, files = sha(doc), set(tmp_path.iterdir())
    temp = tmp_path_factory.mktemp("temp")            # its own: another run's copies are not this test's
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    sent = drawn(render_file, str(doc), before)
    assert sent[-1] == ("ok", 1), sent[-1]
    words = " ".join(w[4] for w in sent[0][5])
    assert "river" in words and "overnight" in words                                  # Word's own layout, with text
    assert read_document(doc).status == "ok" and sha(doc) == before and set(tmp_path.iterdir()) == files
    assert not list(temp.iterdir())                                                   # the copy is gone


@pytest.mark.office
@pytest.mark.parametrize("app", ["Word", "PowerPoint"])
def test_a_stopped_drawing_leaves_no_copy_of_the_document_behind(app, tmp_path, tmp_path_factory, monkeypatch):
    """Another file opened, or the window closed, while Office draws: the temporary copy still goes."""
    if not original.office_installed(app):
        pytest.skip(f"Microsoft {app} isn't installed")
    if app == "Word":
        doc = tmp_path / "invented.docx"
        doc.write_bytes(docx_bytes([("title", "Invented field notes"), ("body", "The river rose overnight.")]))
    else:
        doc = tmp_path / "invented.pptx"
        make_pptx(doc)
    temp = tmp_path_factory.mktemp("temp")
    for name in ("TMP", "TEMP"):
        monkeypatch.setenv(name, str(temp))                         # the worker's temporary folder
    before = original._pids("powershell.exe")
    job = Job(render_file, str(doc), sha(doc))
    wait(lambda: original._pids("powershell.exe") - before)         # Office's script has started
    job.cancel()
    assert list(temp.glob(f"{original.TEMP_PREFIX}*"))              # stopped in the middle, the copy still there
    wait(lambda: not list(temp.glob(f"{original.TEMP_PREFIX}*")))
