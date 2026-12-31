"""The window: it opens offline; shows a document's words as the reader gave them; leaves the original unchanged;
stores nothing pasted; logs no document text or file name; lays out the Original, the extracted text and the
Summary side by side or as tabs;
and runs the summary only when asked, keeping the last one until the next is ready."""
import hashlib
import logging
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QFont, QFontMetrics, QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from office_fixtures import make_docx, make_pptx  # noqa: E402
from summarease import tokens  # noqa: E402
from summarease.app import EMPTY_SOURCE, EMPTY_SUMMARY, ICON, SUMMARIZING, MainWindow, style_sheet  # noqa: E402
from summarease.readable import doc_words, words  # noqa: E402
from summarease.reader import read_document  # noqa: E402
from summarease.summarize import LEVEL_HINTS  # noqa: E402
from test_readable import reader_words  # noqa: E402
from tools.sample_docs import make_text_pdf  # noqa: E402

LIMIT = 120   # seconds; only stops a hung test


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication([])
    w = MainWindow()
    w.brief_on = False      # app tests use the fast extractive path; the AI brief has its own tests (test_brief.py)
    w.motion = False        # app tests check where things end up; the motion has its own tests below
    w.show_text = True      # the Extracted text card, which most tests read; off by default (its own test)
    w._layout_panes(force=True)
    w._show_style()         # no brief, so no Casual/Exam switch, whatever is installed here
    w.show()
    app.processEvents()
    yield w
    w.close()


def wait(cond):
    end = time.monotonic() + LIMIT
    while not cond() and time.monotonic() < end:
        QTest.qWait(50)                                                 # events run while waiting
    assert cond(), "the worker gave no result"


def read_in(w, path):
    w.open_file(path)
    wait(lambda: w.read_job is None)


def summarize_in(w, level):
    wait(lambda: w.sum_job is None)                                     # the first summary, made on opening
    w.level.setCurrentIndex(w.level.findData(level))
    w.start_summary()
    wait(lambda: w.sum_job is None)


def test_the_window_opens_offline_and_empty(window):
    assert window.isVisible() and window.windowTitle() == "SummarEase"
    assert ICON.is_file() and not window.windowIcon().isNull()
    assert EMPTY_SOURCE in window.source_view.toPlainText()
    assert EMPTY_SUMMARY in window.summary_view.toPlainText()
    assert not window.copy_button.isEnabled() and not window.notice.isVisible()


@pytest.mark.parametrize("make, name", [(make_docx, "a.docx"), (make_pptx, "a.pptx")])
def test_opening_shows_the_readers_words_and_leaves_the_original_unchanged(window, tmp_path, caplog, capfd, make,
                                                                          name):
    caplog.set_level(logging.DEBUG)
    path = make(tmp_path / name)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    read_in(window, path)
    summarize_in(window, "comprehensive")
    assert doc_words(window.blocks) == reader_words(read_document(path).record)
    assert window.doc_label.full == name and window.summary.lines
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == [name]          # nothing written next to it
    logged = caplog.text + "".join(capfd.readouterr())
    assert "read " in caplog.text and "summary comprehensive" in caplog.text
    for secret in ("Handbook", "Firewalls", "normalization", "Packet", name, str(tmp_path)):
        assert secret not in logged                                     # no text and no name in the logs


def test_pasted_text_is_shown_summarized_and_never_stored(window, tmp_path, monkeypatch, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    for var in ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME", "TEMP", "TMP"):
        monkeypatch.setenv(var, str(tmp_path / var))
    monkeypatch.chdir(tmp_path)
    secret = "Invented pasted sentence about quokka migration routes. It has a second sentence too."
    QApplication.clipboard().setText(secret)
    window.paste_button.click()
    assert words(window.source_view.toPlainText()) == words(secret)
    assert "not stored" in window.doc_label.full
    summarize_in(window, "key")
    assert "quokka" in window.summary_view.toPlainText()
    assert list(tmp_path.rglob("*")) == []                              # no file, no folder, anywhere
    assert "quokka" not in caplog.text + "".join(capfd.readouterr())


def test_a_document_is_summarized_at_once_then_a_new_level_waits_for_summarize(window, tmp_path):
    window.level.setCurrentIndex(window.level.findData("key"))
    window.open_file(make_text_pdf(tmp_path / "t.pdf", pages=3))
    wait(lambda: window.source is not None)
    assert window.summary_state == "working" and SUMMARIZING in window.summary_view.toPlainText()   # on opening
    wait(lambda: window.sum_job is None)
    shown = window.summary_view.toPlainText()
    assert window.summary.level == "key" and window.summary_status.full.endswith(f"of {window.summary.total} words")
    assert window.summarize_button.text() == "Re-summarize"             # this is what is shown
    window.level.setCurrentIndex(window.level.findData("detailed"))     # choosing is not starting
    assert window.sum_job is None and window.summary_view.toPlainText() == shown
    assert window.hint.text() == LEVEL_HINTS["detailed"] and window.summarize_button.text() == "Summarize"
    window.summarize_button.click()
    assert window.summary_state == "working" and window.summary_view.toPlainText() == shown   # last one stays
    assert window.summary_status.full == SUMMARIZING and not window.summarize_button.isEnabled()
    wait(lambda: window.sum_job is None)
    assert window.summary.level == "detailed" and window.summary_view.toPlainText() != shown
    assert window.summarize_button.text() == "Re-summarize" and not window.notice.isVisible()


def test_a_failed_summary_says_why_and_keeps_the_last_one(window, tmp_path, monkeypatch):
    read_in(window, make_text_pdf(tmp_path / "t.pdf", pages=2))
    summarize_in(window, "key")
    shown = window.summary_view.toPlainText()
    window._summary_done(("failed", "it took longer than the time limit"), 1.0)
    assert window.summary_view.toPlainText() == shown
    assert window.notice.text() == ("Couldn't summarize: it took longer than the time limit. "
                                    "The last summary is still shown.")
    assert window.notice.property("state") == "error"


def test_without_the_extracted_text_there_are_two_cards_and_links_go_to_the_original(window, tmp_path):
    window.show_text = False
    window.resize(2000, 800)
    window._layout_panes(force=True)
    QApplication.processEvents()
    assert window.original_pane.isVisible() and window.summary_pane.isVisible() and not window.source_pane.isVisible()
    window.paste_text("Invented first sentence about rivers. A second invented sentence about bridges.")
    wait(lambda: window.sum_job is None)
    line = window.summary.lines[-1]
    window.follow(QUrl(f"#l{line.id}"), "summary")
    assert window.editor.textCursor().selectedText() == line.text      # found where it was typed
    window.resize(700, 700)
    QApplication.processEvents()
    assert [window.tabs.tabText(i) for i in range(window.tabs.count())] == ["Original", "Summary"]


def test_a_link_in_the_summary_scrolls_the_source_there(window, tmp_path):
    window.resize(1400, 700)
    read_in(window, make_text_pdf(tmp_path / "t.pdf", pages=12))
    summarize_in(window, "detailed")
    last = window.summary.lines[-1]
    assert last.unit > 3
    bar = window.source_view.verticalScrollBar()
    assert bar.value() == 0
    window.follow(QUrl(f"#l{last.id}"), "summary")
    assert bar.value() > 0
    window.resize(700, 700)                                             # narrow: tabs
    QApplication.processEvents()
    window.tabs.setCurrentWidget(window.summary_pane)
    window.follow(QUrl("#u1"), "summary")
    assert window.tabs.currentWidget() is window.source_pane


def test_wide_windows_show_three_cards_narrow_windows_use_tabs(window, tmp_path):
    window.resize(2000, 800)      # offscreen fonts are larger than on screen
    QApplication.processEvents()
    assert window.stack.currentWidget() is window.splitter and window.original_pane.isVisible()
    original, source, summary, figures = window.splitter.sizes()
    assert summary > original > source > 0 and figures == 0             # Summary widest; Figures only when asked
    heads = [p.title.mapTo(window, p.title.rect().topLeft()).y() for p in
             (window.original_pane, window.source_pane, window.summary_pane)]
    assert len(set(heads)) == 1                                         # the three titles line up
    window.resize(800, 800)
    QApplication.processEvents()
    assert window.stack.currentWidget() is window.tabs
    assert [window.tabs.tabText(i) for i in range(window.tabs.count())] == ["Original", "Extracted text", "Summary"]
    window.paste_text("Invented words, pasted.")                        # text: still three, the Original on Text
    assert window.tabs.count() == 3 and window.input_switch.currentData() == "text"
    window.resize(2000, 800)
    QApplication.processEvents()
    assert window.tabs.count() == 0 and window.original_pane.isVisible()


def test_the_original_is_drawn_and_a_summary_line_is_marked_on_its_page(window, tmp_path):
    window.resize(1400, 700)
    pdf = make_text_pdf(tmp_path / "t.pdf", pages=4)
    before = hashlib.sha256(pdf.read_bytes()).hexdigest()
    read_in(window, pdf)
    wait(lambda: window.page_job is None)
    assert sorted(window.pages) == [1, 2, 3, 4] and window.original_status.full.startswith("4 pages")
    assert window.unit_pos == {n: (n, 0.0) for n in (1, 2, 3, 4)}       # a PDF's units are its pages
    summarize_in(window, "detailed")
    last = window.summary.lines[-1]
    window.follow(QUrl(f"#l{last.id}"), "summary")
    page, boxes = window.original_view.hit
    assert page == last.unit and boxes                                  # its words, marked on its own page
    assert hashlib.sha256(pdf.read_bytes()).hexdigest() == before and sorted(tmp_path.iterdir()) == [pdf]


def test_text_lines_stop_at_a_reading_width_while_the_pane_fills_the_window(window, tmp_path):
    """The column is READING_CHARS characters of ordinary text in the reading font. (The test platform draws every
    character equally wide, so the pixel width is checked in the screenshots, drawn with Windows' fonts.)"""
    read_in(window, make_text_pdf(tmp_path / "t.pdf", pages=1))
    view = window.source_view
    font = QFont(tokens.FONT)
    font.setPixelSize(tokens.TEXT_READING)
    sample = "the quick brown fox jumps over the lazy dog "
    assert abs(view.column / (QFontMetrics(font).horizontalAdvance(sample) / len(sample)) - tokens.READING_CHARS) < 1
    view.column = 300                                                   # a pane wider than its text column
    for width in (1600, 2400):
        window.resize(width, 900)
        QApplication.processEvents()
        fmt = view.document().rootFrame().frameFormat()
        assert fmt.leftMargin() == tokens.PAD                           # in line with the controls above
        assert view.viewport().width() - fmt.leftMargin() - fmt.rightMargin() == view.column
        assert view.width() > view.column + 2 * tokens.PAD              # the pane fills, the lines do not


def test_a_long_document_name_is_shortened_in_the_header(window):
    window.resize(900, 700)
    name = "A very long invented document name " * 6 + ".pdf"
    window.doc_label.set_full(name)
    QApplication.processEvents()
    assert "…" in window.doc_label.text() and window.doc_label.toolTip() == name


def test_copy_and_export_the_shown_summary(window, tmp_path):
    read_in(window, make_text_pdf(tmp_path / "t.pdf", pages=2))
    summarize_in(window, "key")
    window.copy_button.click()
    copied = QApplication.clipboard().text()
    assert copied.startswith("Key points summary") and all(l.text in copied for l in window.summary.lines)
    out = tmp_path / "out"
    out.mkdir()
    (out / "Summary.docx").write_bytes(b"keep me")
    window.export_to(out / "Summary.docx")
    assert window.export_job and not window.export_button.isEnabled() and window.cancel_button.isVisible()
    wait(lambda: window.export_job is None)
    assert sorted(p.name for p in out.iterdir()) == ["Summary (2).docx", "Summary.docx"]
    assert (out / "Summary.docx").read_bytes() == b"keep me"
    assert "a number was added" in window.notice.text() and not window.cancel_button.isVisible()


def test_the_tab_order_follows_the_screen(window):
    window.resize(2000, 800)                                            # side by side
    QApplication.processEvents()
    window.paste_text("Invented words.")
    window.find_field.setText("words")
    order, w = [], window.open_button
    w.setFocus()
    wait(lambda: window.sum_job is None)
    for _ in range(21):
        order.append(w)
        w = w.nextInFocusChain()
        while not (w.focusPolicy() & 0x1) or not w.isVisibleTo(window) or not w.isEnabled():  # Tab skips these
            w = w.nextInFocusChain()
    assert order[:20] == [window.open_button, window.figures_button, window.settings_button, window.help_button,
                          window.input_switch,
                          window.editor, window.paste_button, window.text_copy, window.text_clear,
                          window.source_copy, window.source_export, window.find_field, window.find_prev,
                          window.find_after, window.source_view, window.copy_button, window.export_button,
                          window.level, window.summarize_button, window.summary_view]


def test_switching_the_theme_rebuilds_the_look_in_place_and_keeps_the_scroll_position(window):
    window.resize(3 * tokens.CARD_ROOM, 500)
    window.paste_text("\n\n".join(f"Paragraph number {i} of invented text." for i in range(200)))
    QApplication.processEvents()
    bar = window.source_view.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    at, view = bar.value(), window.source_view
    for name in ("dark", "light"):
        window.apply_theme(name)
        assert window.styleSheet() == style_sheet(tokens.THEMES[name])
        assert QApplication.palette().window().color().name().upper() == tokens.THEMES[name]["window"]
        assert window.source_view is view and bar.value() == at > 0


def test_an_unknown_format_and_an_unreadable_file_are_said_plainly(window, tmp_path):
    other = tmp_path / "notes.txt"
    other.write_text("x", encoding="utf-8")
    window.open_file(other)
    assert window.read_job is None and "PDF, PPTX, DOCX, ODT, JPG, PNG and HEIC" in window.source_status.full
    bad = tmp_path / "broken.pdf"
    bad.write_bytes(b"%PDF-1.4 not really a pdf")
    read_in(window, bad)
    assert window.source_status.full == "Couldn't open broken.pdf: corrupt or unreadable PDF."


# -- M3 and the audit's UX proposals the owner took on 2026-10-20 (UX1, UX4; H7) -------------------------------------
def test_a_summary_link_selects_that_line_in_the_source_and_back_returns(window, tmp_path):
    window.resize(1400, 700)
    window.paste_text("Repeated invented sentence here.\n\nOther words first. Repeated invented sentence here. More.")
    summarize_in(window, "comprehensive")
    second = next(l for l in window.summary.lines if l.unit == 2 and l.text.startswith("Other"))
    window.follow(QUrl(f"#l{second.id}"), "summary")
    cursor = window.source_view.textCursor()
    assert cursor.selectedText() == second.text and window.back_button.isVisible()
    first = window.summary.lines[0]
    window.follow(QUrl(f"#l{first.id}"), "summary")
    assert window.source_view.textCursor().selectionStart() < cursor.selectionStart()   # its own occurrence
    window.back_button.click()
    assert not window.back_button.isVisible() and window.summary_view.hasFocus()


def test_find_in_the_source_goes_round_and_says_when_there_is_no_match(window):
    window.paste_text("Alpha invented word.\n\nBeta invented word.")
    window.find_field.setText("invented")
    assert window.find_next()
    first = window.source_view.textCursor().selectionStart()
    assert window.find_next() and window.source_view.textCursor().selectionStart() > first
    assert window.find_next() and window.source_view.textCursor().selectionStart() == first   # wrapped
    window.find_field.setText("absent quokka")
    assert not window.find_next() and window.source_status.full == "No match in the source."


def test_text_zoom_scales_both_panes_and_the_reading_column(window):
    window.paste_text("Invented words to zoom.")
    column = window.source_view.column
    window.set_zoom(1)
    window.set_zoom(1)
    assert window.source_view.zoom == window.summary_view.zoom == 1.2
    assert window.source_view.column == round(window.source_view.base_column * 1.2) > column
    window.set_zoom(0)
    assert window.source_view.zoom == 1.0 and window.source_view.column == column


def test_the_readable_text_can_be_copied_and_exported(window, tmp_path):
    read_in(window, make_docx(tmp_path / "a.docx"))
    window.source_copy.click()
    copied = QApplication.clipboard().text()
    assert copied.startswith("Readable text") and all(w in copied.split() for w in doc_words(window.blocks))
    out = tmp_path / "out"
    out.mkdir()
    window.export_to(out / "Text.pdf", "source")
    wait(lambda: window.export_job is None)
    assert [p.name for p in out.iterdir()] == ["Text.pdf"] and "Exported as Text.pdf" in window.source_status.full


def test_cancel_stops_the_work_and_keeps_what_is_shown(window, tmp_path):
    read_in(window, make_text_pdf(tmp_path / "t.pdf", pages=2))
    summarize_in(window, "key")
    shown = window.summary_view.toPlainText()
    window.start_summary()
    assert window.cancel_button.isVisible()
    window.cancel_button.click()
    assert window.sum_job is None and window.summary_state == "idle" and not window.cancel_button.isVisible()
    assert window.summary_view.toPlainText() == shown and "last summary is still shown" in window.notice.text()
    out = tmp_path / "out"
    out.mkdir()
    window.export_to(out / "S.pdf")
    window.cancel_work()
    assert list(out.iterdir()) == [] and "Nothing was saved" in window.notice.text()


def test_a_failed_export_says_so_and_saves_nothing(window, tmp_path):
    window.paste_text("Invented words for a failing export.")
    summarize_in(window, "key")
    window.exporting = (tmp_path / "S.pdf", "summary")
    window._export_done(("failed", "ExportError"))
    assert window.notice.text() == "Couldn't export: the new file did not pass its check. Nothing was saved."
    assert list(tmp_path.iterdir()) == []


def test_help_works_offline_and_says_what_is_kept(window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(box.text()))
    window.help_button.click()
    assert "no network" in shown[0] and "Pasted text is kept in memory only" in shown[0] and "AGPL" in shown[0]
    assert "http" not in shown[0]


def test_an_empty_summary_says_why(window):
    window.paste_text(" ".join(["word"] * 199) + " end.")
    summarize_in(window, "brief")
    assert "No whole line fits this level" in window.summary_view.toPlainText()
    assert window.notice.text() == "Brief: no lines. The summary says why."


def test_a_summary_of_the_last_document_never_lands_on_the_next(window, tmp_path):
    """Stale results (second ClassiFile handoff): A's summary is working when B arrives; A's answer is never shown,
    Copy and Export stay off until B's own summary, and the same path with new bytes is read anew."""
    a = make_text_pdf(tmp_path / "a.pdf", pages=2)
    read_in(window, a)
    job = window.sum_job                                                # A's summary, started at once
    assert job is not None
    window.paste_text("A pasted note about something else entirely.\n\nIt has two paragraphs.")
    assert window.sum_job is not job and window.summary is None         # A's stopped; B's own started
    assert not window.copy_button.isEnabled() and not window.export_button.isEnabled()
    summarize_in(window, "brief")
    assert window.summary is not None and "pasted note" in window.summary_view.toPlainText().casefold()
    read_in(window, a)                                                  # back to A: read again, no old summary
    assert window.summary is None
    first = window.blocks
    make_text_pdf(tmp_path / "a.pdf", pages=3)                         # the same name, other bytes
    read_in(window, tmp_path / "a.pdf")
    assert window.blocks != first                                       # read anew, never reused by its path


def test_the_ai_brief_flows_in_at_a_steady_pace_and_lands_whole(window):
    from summarease.app import BRIEF_MARK
    window.paste_text("The survey found remote staff happier. The committee recommends two office days a week.")
    summarize_in(window, "key")
    document = window.summary_view.document()
    window.brief_rid = 5                                                 # as if the engine were writing it
    window._engine_event(("chunk", 5, "  Remote staff are happ"))        # word pieces, as the model makes them
    window._engine_event(("chunk", 5, "ier.\n\nTwo office days are proposed."))
    QTest.qWait(80)
    assert 0 < window.brief_shown < len(window.summary.brief_text)      # paced, not dumped at once
    assert window.summary_view.document() is document                    # added in place
    window._engine_event(("done", 5))
    wait(lambda: window.brief_shown == len(window.summary.brief_text) and not window.reveal_timer.isActive())
    text = window.summary_view.toPlainText()
    assert "Remote staff are happier.\nTwo office days are proposed." in text and BRIEF_MARK not in text


def test_typed_text_is_summarized_and_switching_back_restores_the_open_file(window, tmp_path):
    window.resize(2000, 800)
    pdf = make_text_pdf(tmp_path / "t.pdf", pages=2)
    read_in(window, pdf)
    wait(lambda: window.page_job is None)
    assert window.input_switch.currentData() == "document" and window.source_kind == "file"
    window.input_switch.setCurrentIndex(window.input_switch.findData("text"))     # the person turns to Text
    assert window.source is None and window.summary is None                      # nothing typed: nothing to do
    window.editor.setPlainText("The invented river rose two metres. The bridge was closed for a day.")
    wait(lambda: window.summary is not None)                                       # summarized after the pause
    assert window.name == "Pasted text (not stored)" and "river rose" in window.summary_view.toPlainText()
    window.input_switch.setCurrentIndex(window.input_switch.findData("document"))
    assert window.name == "t.pdf" and window.page_job is None and sorted(window.pages) == [1, 2]   # not read again
    window.input_switch.setCurrentIndex(window.input_switch.findData("text"))
    assert window.name == "Pasted text (not stored)" and "river rose" in window.source_view.toPlainText()


def test_the_text_sides_paste_copy_and_clear(window):
    QGuiApplication.clipboard().setText("Invented words from the clipboard.")
    window.paste_button.click()
    assert window.input_switch.currentData() == "text" and window.source_kind == "text"
    assert window.editor.toPlainText() == "Invented words from the clipboard." and window.text_count.text() == "5 words"
    QGuiApplication.clipboard().setText("")
    window.text_copy.click()
    assert QGuiApplication.clipboard().text() == "Invented words from the clipboard."
    window.text_clear.click()
    assert window.editor.toPlainText() == "" and window.source is None and window.summary is None


def test_the_level_picker_answers_the_keyboard(window):
    window.level.setFocus()
    QTest.keyClick(window.level, Qt.Key_Home)
    assert window.chosen_level() == "brief"
    QTest.keyClick(window.level, Qt.Key_Right)
    assert window.chosen_level() == "key" and window.hint.text() == LEVEL_HINTS["key"]
    QTest.keyClick(window.level, Qt.Key_End)
    assert window.chosen_level() == "comprehensive"


def test_with_motion_on_the_highlight_slides_the_view_glides_and_the_mark_fades_in(window, tmp_path):
    window.motion = True
    window.resize(2000, 800)
    level = window.level
    start = QRectF(level.pill)
    level.setCurrentIndex(level.findData("comprehensive"))
    assert level.slide.state() == level.slide.State.Running and level.pill == start   # it moves, not jumps
    wait(lambda: level.slide.state() == level.slide.State.Stopped)
    assert level.pill == level._rects()[level.currentIndex()]                         # and lands on the choice
    window.paste_text("\n\n".join(f"Invented paragraph {i} about rivers and bridges." for i in range(300)))
    bar = window.source_view.verticalScrollBar()
    from summarease.app import glide
    glide(bar, bar.maximum(), True)
    assert bar.value() < bar.maximum()                                                # on its way
    wait(lambda: bar.value() == bar.maximum())
    read_in(window, make_text_pdf(tmp_path / "t.pdf", pages=1))
    wait(lambda: window.page_job is None)
    page = window.original_view
    page.mark(1, [(0.1, 0.1, 0.5, 0.12)])
    assert page.mark_alpha < page.MARK_ALPHA                                          # fading in
    wait(lambda: page.mark_alpha == page.MARK_ALPHA)


def test_the_ai_box_copies_the_brief_headed_as_ai_and_switches_style(window, monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings
    from summarease import brief as brief_module
    window.settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)     # never the person's own settings
    window.paste_text("The invented committee met. It recommends two office days a week.")
    wait(lambda: window.sum_job is None)
    window.summary.brief_text = "Two office days a week are recommended."
    window.brief_style = "casual"
    window.style_switch.setCurrentIndex(window.style_switch.findData("casual"))
    window.render_summary()
    window.follow(QUrl("#copy-brief"), "summary")
    copied = QGuiApplication.clipboard().text()
    assert copied.startswith("AI brief (Casual, Key points), written by AI") and copied.endswith("are recommended.")
    assert window.brief_copied and "Copied" in window.summary_view.toPlainText()
    asked = []
    monkeypatch.setattr(brief_module, "installed", lambda: True)
    monkeypatch.setattr(window.engine, "prepare", lambda *a: None)
    monkeypatch.setattr(window.engine, "exam", lambda sections: asked.append(sections) or 7)
    window.brief_on, window.brief_lines, window.brief_written = True, None, "casual"
    window._show_style()
    window.refresh_summary_controls()
    assert not window.style_switch.isHidden() and window.summarize_button.text() == "Re-summarize"
    window.style_switch.setCurrentIndex(window.style_switch.findData("exam"))       # chosen, not yet written
    assert asked == [] and window.settings.value("brief_style") == "exam"
    assert window.summarize_button.text() == "Summarize"
    assert window.chosen_level() == "detailed" and window.level.muted == {0, 1, 3}  # Exam: Detailed only
    QTest.mouseClick(window.level, Qt.LeftButton, pos=window.level._rects()[0].center().toPoint())
    assert window.chosen_level() == "detailed"                                     # a muted level can't be chosen
    window.style_switch.setCurrentIndex(window.style_switch.findData("casual"))
    assert window.chosen_level() == "key" and not window.level.muted               # the level before comes back
    window.style_switch.setCurrentIndex(window.style_switch.findData("exam"))
    window.summarize_button.click()
    wait(lambda: window.sum_job is None)
    points = [p for _, ps in asked[0] for p in ps]                                 # every point, whatever the level
    assert points == ["The invented committee met.", "It recommends two office days a week."]
    assert window.brief_written == "exam" and window.summarize_button.text() == "Re-summarize"
    window.brief_rid = None
    window.summary.brief_text = "\n".join(points)
    window.brief_shown = len(window.summary.brief_text)
    window.render_summary()
    assert "AI EXAM NOTES" in window.summary_view.toPlainText()
    window.follow(QUrl("#copy-brief"), "summary")
    assert QGuiApplication.clipboard().text().startswith("Exam notes: every point of the document, shortened by AI")


def test_events_after_qt_deleted_the_extracted_text_are_harmless():
    """At exit Qt can deliver events to the window after its views are gone: no "already deleted" error."""
    import shiboken6
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QWidget

    app = QApplication.instance() or QApplication([])
    w = MainWindow()
    other = QWidget()
    shiboken6.delete(w.source_view)
    assert w.eventFilter(other, QEvent(QEvent.Hide)) is False
    w.engine.close()
    app.processEvents()
