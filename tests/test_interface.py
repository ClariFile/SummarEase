"""Settings, paste of a picture or a copied file, the drop overlay and the visible find buttons. Pictures are made
here; nothing pasted or dropped is written anywhere."""
import os

import pytest
from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QGuiApplication, QImage
from PySide6.QtWidgets import QApplication

from test_app import wait, window  # noqa: F401  (the fixture)
from summarease import app as app_module
from summarease.app import PASTED_PICTURE, MainWindow, SettingsDialog, describe_drop
from summarease.reader import ocr


def picture():
    img = QImage(300, 200, QImage.Format_RGB32)
    img.fill(QColor("white"))
    return img


def mime(urls=(), text=None, image=None):
    m = QMimeData()
    if urls:
        m.setUrls([QUrl.fromLocalFile(str(u)) for u in urls])
    if text is not None:
        m.setText(text)
    if image is not None:
        m.setImageData(image)
    return m


def test_a_pasted_picture_is_read_in_memory_and_not_stored(window, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    QGuiApplication.clipboard().setImage(picture())
    window.paste_button.click()
    assert window.read_job is not None and window.reading == PASTED_PICTURE
    wait(lambda: window.read_job is None)
    assert window.name == PASTED_PICTURE and window.doc_label.full == PASTED_PICTURE
    assert window.source.unit == "page"                      # read as a one-page photo; OCR off here: said unread
    assert list(tmp_path.iterdir()) == []                    # nothing written


def test_paste_prefers_copied_text_to_its_picture_and_opens_a_copied_file(window, tmp_path):
    window.take(mime(text="Invented pasted words.", image=picture()))
    assert window.read_job is None and window.name == "Pasted text (not stored)"
    doc = tmp_path / "copied.pdf"
    doc.write_bytes(b"%PDF-1.4")
    window.take(mime(urls=[doc]))
    assert window.reading == "copied.pdf"
    window.cancel_work()


def test_the_clipboard_with_nothing_usable_says_so(window):
    window.take(QMimeData())
    assert "no text or picture" in window.source_status.full


@pytest.mark.parametrize("m, ok, words", [
    (lambda p: mime(urls=[p / "a.pdf"]), True, "Drop to open"),
    (lambda p: mime(urls=[p / "a.jpg", p / "b.png"]), True, "first of 2"),
    (lambda p: mime(urls=[p / "a.exe"]), False, "can't open"),
    (lambda p: mime(text="some words"), True, "text"),
    (lambda p: mime(image=picture()), True, "picture"),
    (lambda p: QMimeData(), False, "Nothing"),
])
def test_the_overlay_says_what_a_drop_will_do(tmp_path, m, ok, words):
    QApplication.instance() or QApplication([])
    can, title, detail = describe_drop(m(tmp_path))
    assert can == ok and words in f"{title} {detail}"


def test_dragging_over_the_window_shows_the_overlay_and_a_drop_opens_it(window, tmp_path):
    window.motion = False                                     # Reduce motion: no fade, shown and hidden at once
    m = mime(text="Invented dropped words.")
    window.dragEnterEvent(QDragEnterEvent(QPoint(10, 10), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier))
    assert window.overlay.isVisible() and window.overlay.geometry() == window.centralWidget().rect()
    window.overlay.dropEvent(QDropEvent(QPoint(10, 10), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier))
    assert not window.overlay.isVisible() and window.name == "Pasted text (not stored)"


def test_an_unsupported_drop_is_refused_and_opens_nothing(window, tmp_path):
    window.motion = False
    m = mime(urls=[tmp_path / "tool.exe"])
    window.dragEnterEvent(QDragEnterEvent(QPoint(10, 10), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier))
    assert not window.overlay.ok and "can't open" in window.overlay.title
    window.overlay.dropEvent(QDropEvent(QPoint(10, 10), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier))
    assert window.read_job is None and window.source is None


def test_settings_change_the_theme_text_size_and_ocr_and_are_kept(window, monkeypatch):
    monkeypatch.setenv(ocr.SWITCH_ENV, "off")
    box = SettingsDialog(window)
    box.theme.setCurrentIndex(box.theme.findData("dark"))
    assert window.theme == "dark"
    box.larger.click()
    assert window.source_view.zoom == window.summary_view.zoom > 1 and box.size.text() != "100%"
    if box.ocr.isEnabled():                                   # Tesseract installed
        box.ocr.setChecked(False)
        assert os.environ[ocr.SWITCH_ENV] == "off"
        box.ocr.setChecked(True)
        assert os.environ.get(ocr.SWITCH_ENV) is None
        box.ocr.setChecked(False)
    box.close()
    again = MainWindow()                                      # a new start reads what was kept
    try:
        assert again.theme == "dark" and again.source_view.zoom == window.source_view.zoom
        assert again.ocr_on is False
        keys = set(again.settings.allKeys())
        assert keys <= {"theme", "zoom", "ocr"}               # preferences only: nothing about documents
    finally:
        again.close()


def test_the_find_buttons_show_and_step_through_matches(window):
    assert not window.find_after.isEnabled()
    window.paste_text("Alpha invented word.\n\nBeta invented word.")
    window.find_field.setText("invented")
    assert window.find_after.isEnabled() and window.find_prev.isEnabled()
    window.find_after.click()
    first = window.source_view.textCursor().selectionStart()
    window.find_after.click()
    assert window.source_view.textCursor().selectionStart() > first
    window.find_prev.click()
    assert window.source_view.textCursor().selectionStart() == first


def test_the_settings_button_and_ctrl_comma_open_settings(window, monkeypatch):
    opened = []
    monkeypatch.setattr(SettingsDialog, "exec", lambda self: opened.append(self))
    window.settings_button.click()
    assert len(opened) == 1 and opened[0].windowTitle() == "Settings"
    assert app_module.SETTINGS_NOTE in [w.text() for w in opened[0].findChildren(type(window.hint))]


def test_new_content_fades_in_and_the_fade_leaves_nothing_behind(window):
    from PySide6.QtTest import QTest

    from summarease.app import CONTENT_MS

    window.motion = True
    window.paste_text("Invented words that fade in.")
    effect = window.source_view.graphicsEffect()
    assert effect is not None and effect.opacity() < 1
    window.paste_text("Other invented words, pasted mid-fade.")        # retargeted: one effect, not stacked
    assert window.source_view.graphicsEffect() is effect
    QTest.qWait(CONTENT_MS + 200)
    assert window.source_view.graphicsEffect() is None                   # drawn directly again


def test_with_reduce_motion_nothing_fades(window):
    window.motion = False
    window.paste_text("Invented words, shown at once.")
    assert window.source_view.graphicsEffect() is None


def test_frequent_actions_do_not_fade(window):
    window.motion = True
    window.paste_text("Invented words.")
    from PySide6.QtTest import QTest
    wait(lambda: window.sum_job is None)
    QTest.qWait(500)                                                     # the first summary's fade is over
    window.set_zoom(1)                                                   # zoom, find, level: instant
    window.find_field.setText("words")
    window.find_after.click()
    window.level.setCurrentIndex(0)
    wait(lambda: window.sum_job is None)
    assert window.source_view.graphicsEffect() is None and window.summary_view.graphicsEffect() is None


def test_the_settings_notes_and_the_narrow_header_are_never_cut_off(window):
    from PySide6.QtWidgets import QLabel

    from summarease import tokens as tk

    box = SettingsDialog(window)
    box.setModal(False)
    box.show()
    for on in (False, True):
        box.brief_note.setText("An invented note long enough to wrap. " * (12 if on else 1))
        box._fit()
        QApplication.processEvents()
        assert all(l.height() >= l.heightForWidth(l.width()) for l in box.findChildren(QLabel) if l.wordWrap())
    box.close()
    window.resize(*tk.MIN_WINDOW)       # the app's name gives its room to the buttons; the title bar has it
    QApplication.processEvents()
    assert window.brand.isHidden()
    window.resize(3 * tk.CARD_ROOM, tk.MIN_WINDOW[1])     # the three cards of these tests side by side
    QApplication.processEvents()
    assert not window.brand.isHidden()
