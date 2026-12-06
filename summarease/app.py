"""The SummarEase window. Run: python -m summarease.app

A compact header (the app, the document's name, Open, Paste, Help, and Cancel while work runs), then the workspace:
the Source pane (find, Copy and Export of the readable text, the text itself) and the Summary pane (the detail level,
Summarize, Copy and Export), side by side and resizable, or as two tabs on a narrow window. Reading, summarizing and
building an export run in worker processes (worker.py); the window polls them and is updated in place. Pasted text stays in memory (record C9). Logs carry counts and fixed reasons only: never document text or
file names."""
import ctypes
import logging
import multiprocessing
import os
import re
import sys
import time
from html import escape
from pathlib import Path

from PySide6.QtCore import (
    QBuffer, QEasingCurve, QIODevice, QPointF, QPropertyAnimation, QRectF, QRegularExpression, QSettings,
    QStandardPaths, Qt, QTimer,
)
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QImage, QKeySequence, QPainter, QPalette, QPen, QPixmap,
    QShortcut, QTextDocument,
)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGraphicsOpacityEffect, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPushButton, QSplitter, QStackedWidget, QTabWidget, QTextBrowser, QVBoxLayout, QWidget,
)

from . import brief, export, present
from . import tokens as tk
from .readable import DETAILS, from_record, from_text, to_html
from .photo import SUPPORTED
from . import picture_ocr
from .reader import ocr
from .summarize import (
    DEFAULT_LEVEL, LEVEL_HINTS, LEVEL_NAMES, LEVELS, source_from_record, source_from_text,
)
from .worker import Job, call, read, read_image

ICON = Path(__file__).resolve().parent.parent / "assets" / "icons" / "summarease" / "summarease.ico"
POLL_MS = 100
SUMMARIZE_LIMIT = 120   # seconds
EXPORT_LIMIT = 300      # seconds to build and check an export
ZOOM_STEP, ZOOM_MIN, ZOOM_MAX = 0.1, 0.8, 2.0     # text zoom of both reading panes
FORMATS = "PDF, PPTX, DOCX, ODT, JPG, PNG and HEIC"
EMPTY_SOURCE = (f"Open a document or a photo of a page ({FORMATS}), drop one here, or paste text or a picture. "
                "Nothing you paste is stored.")
PASTED_PICTURE = "Pasted picture (not stored)"
THEME_NAMES = {"system": "Match Windows", "light": "Light", "dark": "Dark"}
# Motion (Emil Kowalski's rules): only what happens now and then fades, never what is pressed many times a day
# (zoom, find, level, tabs); opacity only, on a strong ease-out, retargeted from where it is; exits faster than
# entrances; none with Windows' animation effects off (Reduce motion).
FADE_IN_MS, FADE_OUT_MS = 200, 140     # the drop overlay
CONTENT_MS = 240                        # a new document's text, or a new summary, settling in
DIALOG_MS = 200                         # Settings and Help opening (closing is at once)
SETTINGS_NOTE = ("Kept on this computer only: appearance, text size and OCR. Nothing about your documents or what "
                 "you paste.")
EMPTY_SUMMARY = "Open a document or paste text, then press Summarize."
READY_SUMMARY = "Choose a detail level and press Summarize."
log = logging.getLogger("summarease")
HELP = """<p><b>SummarEase</b> summarizes documents and pasted text on this computer. It makes no network
connections: nothing you open or paste leaves the computer.</p>
<p>Every summary line is taken word for word from the document, with a link to where it is. Your documents are only
read, never changed. Pasted text is kept in memory only. Copy and Export make nothing unless you ask: an export is a
new file, saved where you choose, and never replaces a file.</p>
<p>OCR (reading text in pictures): {ocr}. Text read by OCR is marked, and what couldn't be read is said. A copied
picture can be pasted, and a file, picture or text dropped on the window; a pasted or dropped picture is read in
memory and not stored.</p>
<p>Settings (appearance, text size, OCR) are kept on this computer only, in {settings}.</p>
<p><b>Keys</b><br>Ctrl+O open · Ctrl+V paste text or a picture · Ctrl+, settings · Ctrl+F find in the source · Enter / Shift+Enter next / previous
match<br>Ctrl+= / Ctrl+- / Ctrl+0 text size · Esc cancel the work in progress</p>
<p><b>Licences</b><br>SummarEase is free software under the GNU Affero General Public License, version 3. It uses
PyMuPDF (GNU AGPL 3), Qt for Python (PySide6, GNU LGPL 3), Tesseract OCR (Apache 2.0), RapidOCR with PaddleOCR's
models (Apache 2.0), ONNX Runtime (MIT), OpenCV (Apache 2.0), Pillow (MIT-CMU) and pillow-heif (BSD 3, with libheif
under GNU LGPL 3).</p>"""


def style_sheet(t):
    """The window's style sheet for a theme: every colour comes from it, none from the system. Violet only on the
    primary button, focus outlines, the current tab's bar and links (as teal in ClassiFile)."""
    return f"""
QWidget {{ font-family: "{tk.FONT}"; font-size: {tk.TEXT_BODY}px; color: {t['text']}; }}
QMainWindow, QWidget#page {{ background: {t['window']}; }}
QFrame#pane {{ background: {t['base']}; border-radius: {tk.RADIUS_PANEL}px; }}
QLabel#brand, QLabel#title {{ font-size: {tk.TEXT_HEADING}px; font-weight: {tk.WEIGHT_STRONG}; }}
QLabel#docname, QLabel#secondary {{ color: {t['secondary']}; }}
QLabel#hint, QLabel#notice {{ font-size: {tk.TEXT_SECONDARY}px; color: {t['secondary']}; }}
QLabel#notice[state="error"] {{ color: {t['red']}; }}
QLabel#caption {{ font-size: {tk.TEXT_CAPTION}px; font-weight: {tk.WEIGHT_STRONG}; color: {t['secondary']};
                  letter-spacing: {tk.SPACED}px; }}
QPushButton {{ border: {tk.HAIR}px solid {t['control']}; border-radius: {tk.RADIUS_CONTROL}px; background: transparent;
               color: {t['text']}; padding: {tk.RELATED - tk.HAIR}px {tk.GROUP - tk.HAIR}px;
               min-height: {tk.CONTROL_TEXT}px; }}
QPushButton#square {{ padding: {tk.RELATED - tk.HAIR}px; min-width: {tk.CONTROL_TEXT}px; }}
QPushButton:hover {{ background: {t['hover']}; }}
QPushButton:pressed {{ background: {t['pressed']}; }}
QPushButton:disabled {{ color: {t['disabled']}; border-color: {t['disabled_fill']}; }}
QPushButton#primary {{ background: {t['primary']}; color: {t['on_primary']}; border-color: {t['primary']};
                       font-weight: {tk.WEIGHT_STRONG}; }}
QPushButton#primary:hover {{ background: {t['primary_hover']}; border-color: {t['primary_hover']}; }}
QPushButton#primary:disabled {{ background: {t['disabled_fill']}; color: {t['disabled']};
                                border-color: {t['disabled_fill']}; }}
QLineEdit {{ border: {tk.HAIR}px solid {t['control']}; border-radius: {tk.RADIUS_CONTROL}px; background: {t['base']};
             padding: {tk.RELATED - tk.HAIR}px {tk.RELATED + tk.TIGHT}px; min-height: {tk.CONTROL_TEXT}px;
             selection-background-color: {t['selection']}; selection-color: {t['text']}; }}
QPushButton:focus, QComboBox:focus, QLineEdit:focus {{ border: {tk.HAIR + 1}px solid {t['accent']}; }}
QComboBox {{ border: {tk.HAIR}px solid {t['control']}; border-radius: {tk.RADIUS_CONTROL}px; background: {t['base']};
             padding: {tk.RELATED - tk.HAIR}px {tk.RELATED + tk.TIGHT}px; min-height: {tk.CONTROL_TEXT}px; }}
QComboBox:hover {{ background: {t['hover']}; }}
QComboBox::drop-down {{ border: none; width: {tk.PAD}px; }}
QComboBox QAbstractItemView {{ background: {t['raised']}; border: {tk.HAIR}px solid {t['divider']};
                               selection-background-color: {t['selection']}; selection-color: {t['text']}; }}
QTextBrowser {{ background: {t['base']}; border: none; selection-background-color: {t['selection']};
                selection-color: {t['text']}; }}
QSplitter::handle {{ background: {t['window']}; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {t['secondary']}; padding: {tk.RELATED}px {tk.GROUP}px;
                border: none; border-bottom: {tk.HAIR * 2}px solid transparent; }}
QTabBar::tab:hover {{ color: {t['text']}; background: {t['hover']}; }}
QTabBar::tab:selected {{ color: {t['text']}; border-bottom-color: {t['accent']}; }}
QTabBar::tab:focus {{ color: {t['text']}; }}
QScrollBar:vertical {{ background: transparent; width: {tk.RELATED + tk.TIGHT}px; margin: {tk.TIGHT}px; }}
QScrollBar::handle:vertical {{ background: {t['control']}; border-radius: {tk.TIGHT}px; min-height: {tk.PAD}px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""


def qt_palette(t):
    """The Qt palette for a theme: what native drawing (dialogs, menus) uses."""
    p = QPalette()
    for role, key in ((QPalette.Window, "window"), (QPalette.WindowText, "text"), (QPalette.Base, "base"),
                      (QPalette.AlternateBase, "hover"), (QPalette.Text, "text"), (QPalette.Button, "raised"),
                      (QPalette.ButtonText, "text"), (QPalette.PlaceholderText, "secondary"),
                      (QPalette.Highlight, "selection"), (QPalette.HighlightedText, "text"), (QPalette.Link, "link"),
                      (QPalette.ToolTipBase, "raised"), (QPalette.ToolTipText, "text"), (QPalette.Mid, "control"),
                      (QPalette.Midlight, "divider"), (QPalette.Dark, "control")):
        p.setColor(role, QColor(t[key]))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, QColor(t["disabled"]))
    return p


class ChoiceBox(QComboBox):
    """The style sheet's drop-down has no frame of its own (Qt's broke the rounded corner) and so no arrow: the arrow
    is drawn here, a chevron in the theme's secondary colour, centred in the drop-down's width."""

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(self.palette().color(QPalette.PlaceholderText), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - tk.PAD / 2 - tk.HAIR, self.height() / 2
        p.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])
        p.end()


def ease_out():
    """A strong ease-out (cubic-bezier(0.23, 1, 0.32, 1)): it moves at once, so the response feels immediate."""
    curve = QEasingCurve(QEasingCurve.BezierSpline)
    curve.addCubicBezierSegment(QPointF(0.23, 1), QPointF(0.32, 1), QPointF(1, 1))
    return curve


def fade_in(widget, ms):
    """Bring a widget's content in from transparent: 0 to 1 on the ease-out, from where a running fade has got to.
    The effect is taken off at the end, so the text is drawn directly again (crisp, and cheap to scroll)."""
    anim = getattr(widget, "_fade", None)
    if anim is not None:
        anim.stop()
    effect = widget.graphicsEffect()
    if not isinstance(effect, QGraphicsOpacityEffect):
        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.0)
        widget.setGraphicsEffect(effect)
    anim = widget._fade = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(ms)
    anim.setStartValue(effect.opacity())
    anim.setEndValue(1.0)
    anim.setEasingCurve(ease_out())
    anim.finished.connect(lambda: (widget.setGraphicsEffect(None), setattr(widget, "_fade", None)))
    anim.start()


def open_dialog(dialog, motion):
    """Show a modal dialog, fading in (DIALOG_MS) unless motion is off; it closes at once."""
    if motion:
        dialog.setWindowOpacity(0.0)
        anim = QPropertyAnimation(dialog, b"windowOpacity", dialog)
        anim.setDuration(DIALOG_MS)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(ease_out())
        QTimer.singleShot(0, anim.start)       # once the dialog is on screen
    return dialog.exec()


def app_settings():
    """%APPDATA%\\ClariFile\\SummarEase.ini: preferences only, never document text, names or paths."""
    return QSettings(QSettings.IniFormat, QSettings.UserScope, "ClariFile", "SummarEase")


def describe_drop(mime):
    """(can open, title, detail) for what is dragged over the window: a file (the first, if several), text or a
    picture. Copied text wins over a picture, as on paste: word processors put both on the clipboard."""
    files = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()] if mime.hasUrls() else []
    if files:
        more = f"The first of {len(files)} files is opened." if len(files) > 1 else "It is only read, never changed."
        if Path(files[0]).suffix.lower() in SUPPORTED:
            return True, "Drop to open", more
        return False, "SummarEase can't open this kind of file", f"It reads {FORMATS} files."
    if mime.hasText() and mime.text().strip():
        return True, "Drop to show this text", "It is not stored."
    if mime.hasImage():
        return True, "Drop to read this picture", "Its text is read by OCR, on this computer. It is not stored."
    return False, "Nothing here to open", f"Drop a {FORMATS} file, a picture or text."


class DropOverlay(QWidget):
    """Over the whole window while something is dragged onto it: what a drop will do, or that it can't be opened.
    It fades in quickly and out faster (opacity only, from wherever it is, so a quick in-and-out never jumps), and
    appears and goes at once when Windows' animation effects are off (Reduce motion)."""

    def __init__(self, win):
        super().__init__(win.centralWidget())
        self.win = win
        self.ok, self.title, self.detail = True, "", ""
        self.setAcceptDrops(True)
        self.effect = QGraphicsOpacityEffect(self)
        self.effect.setOpacity(0.0)
        self.setGraphicsEffect(self.effect)
        self.fade = QPropertyAnimation(self.effect, b"opacity", self)
        self.fade.setEasingCurve(ease_out())
        self.fade.finished.connect(lambda: self.effect.opacity() == 0 and self.hide())
        self.hide()

    def show_for(self, mime):
        self.ok, self.title, self.detail = describe_drop(mime)
        self.setAccessibleName(f"{self.title}. {self.detail}")
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()
        self.update()
        self._fade_to(1.0, FADE_IN_MS)

    def leave(self):
        self._fade_to(0.0, FADE_OUT_MS)

    def _fade_to(self, value, ms):
        self.fade.stop()
        if not self.win.motion:
            self.effect.setOpacity(value)
            self.setVisible(value > 0)
            return
        self.fade.setDuration(ms)
        self.fade.setStartValue(self.effect.opacity())
        self.fade.setEndValue(value)
        self.fade.start()

    def dragEnterEvent(self, e):
        e.acceptProposedAction()        # accepted even when it can't be opened, so the overlay hears it leave

    def dragMoveEvent(self, e):
        if self.ok:
            e.acceptProposedAction()
        else:
            e.ignore()                  # the pointer shows that a drop does nothing

    def dragLeaveEvent(self, e):
        self.leave()

    def dropEvent(self, e):
        self.leave()
        if self.ok:
            e.acceptProposedAction()
            self.win.take(e.mimeData(), dropped=True)

    def paintEvent(self, e):
        t = tk.THEMES[self.win.theme]
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        veil = QColor(t["window"])
        veil.setAlpha(235)
        p.fillRect(self.rect(), veil)
        zone = QRectF(self.rect()).adjusted(tk.PAD, tk.PAD, -tk.PAD, -tk.PAD)
        pen = QPen(QColor(t["accent"] if self.ok else t["control"]), 2, Qt.DashLine)   # the drop's focus outline
        pen.setDashPattern([3, 3])
        p.setPen(pen)
        p.drawRoundedRect(zone, tk.RADIUS_PANEL, tk.RADIUS_PANEL)
        title = QFont(tk.FONT)
        title.setPixelSize(tk.TEXT_TITLE)
        title.setWeight(QFont.Weight(tk.WEIGHT_STRONG))
        p.setFont(title)
        p.setPen(QColor(t["text"]))
        middle = zone.center().y()
        p.drawText(QRectF(zone.left(), middle - tk.TEXT_TITLE * 2, zone.width(), tk.TEXT_TITLE * 1.6),
                   Qt.AlignHCenter | Qt.AlignBottom, self.title)
        body = QFont(tk.FONT)
        body.setPixelSize(tk.TEXT_BODY)
        p.setFont(body)
        p.setPen(QColor(t["secondary"]))
        p.drawText(QRectF(zone.left() + tk.PAD, middle, zone.width() - 2 * tk.PAD, tk.TEXT_BODY * 4),
                   Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, self.detail)
        p.end()


class SettingsDialog(QDialog):
    """Appearance, text size and OCR. Each applies as it changes; Close (or Esc) closes."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Settings")
        self.setModal(True)
        self.theme = ChoiceBox()
        self.theme.setAccessibleName("Appearance")
        for key, name in THEME_NAMES.items():
            self.theme.addItem(name, key)
        self.theme.setCurrentIndex(list(THEME_NAMES).index(win.theme_choice))
        self.theme.currentIndexChanged.connect(lambda: win.set_theme_choice(self.theme.currentData()))
        self.smaller = QPushButton("A\u2212")
        self.smaller.setAccessibleName("Smaller text")
        self.smaller.setToolTip("Smaller text (Ctrl+\u2212)")
        self.larger = QPushButton("A+")
        self.larger.setAccessibleName("Larger text")
        self.larger.setToolTip("Larger text (Ctrl+=)")
        self.reset = QPushButton("Reset")
        self.reset.setAccessibleName("Normal text size")
        self.reset.setToolTip("Normal text size (Ctrl+0)")
        self.size = label("", "secondary")
        self.size.setMinimumWidth(tk.PAD * 2)
        self.size.setAlignment(Qt.AlignCenter)
        for button, step in ((self.smaller, -1), (self.larger, 1), (self.reset, 0)):
            button.clicked.connect(lambda _=False, step=step: (win.set_zoom(step), self.refresh()))
        self.ocr = QCheckBox("Read text in pictures (OCR)")
        self.ocr.setChecked(win.ocr_on)
        self.ocr.toggled.connect(lambda on: (win.set_ocr(on), self.refresh()))
        self.ocr_note = label("", "hint")
        self.ocr_note.setWordWrap(True)
        self.brief = QCheckBox("Write summaries as an AI brief")
        self.brief.setChecked(win.brief_on)
        self.brief.toggled.connect(lambda on: (win.set_brief(on), self.refresh()))
        self.brief_note = label("", "hint")
        self.brief_note.setWordWrap(True)
        note = label(SETTINGS_NOTE, "hint")
        note.setWordWrap(True)
        close = QPushButton("Close")
        close.setObjectName("primary")
        close.setDefault(True)
        close.clicked.connect(self.accept)

        sizes = QHBoxLayout()
        sizes.setSpacing(tk.RELATED)
        for w in (self.smaller, self.size, self.larger, self.reset):
            sizes.addWidget(w)
        sizes.addStretch()
        grid = QGridLayout()
        grid.setHorizontalSpacing(tk.GROUP)
        grid.setVerticalSpacing(tk.GROUP)
        appearance = label("Appearance", "secondary")
        appearance.setBuddy(self.theme)
        grid.addWidget(appearance, 0, 0)
        grid.addWidget(self.theme, 0, 1)
        grid.addWidget(label("Text size", "secondary"), 1, 0)
        grid.addLayout(sizes, 1, 1)
        grid.addWidget(label("Pictures", "secondary"), 2, 0, Qt.AlignTop)
        ocr_box = QVBoxLayout()
        ocr_box.setSpacing(tk.TIGHT)
        ocr_box.addWidget(self.ocr)
        ocr_box.addWidget(self.ocr_note)
        grid.addLayout(ocr_box, 2, 1)
        grid.addWidget(label("Summary", "secondary"), 3, 0, Qt.AlignTop)
        brief_box = QVBoxLayout()
        brief_box.setSpacing(tk.TIGHT)
        brief_box.addWidget(self.brief)
        brief_box.addWidget(self.brief_note)
        grid.addLayout(brief_box, 3, 1)
        grid.setColumnStretch(1, 1)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(close)
        box = QVBoxLayout(self)
        box.setContentsMargins(tk.PAD, tk.PAD, tk.PAD, tk.PAD)
        box.setSpacing(tk.GROUP)
        box.addWidget(label("Settings", "title"))
        box.addLayout(grid)
        box.addWidget(note)
        box.addLayout(buttons)
        self.setMinimumWidth(tk.PAD * 20)
        self.refresh()

    def refresh(self):
        zoom = self.win.source_view.zoom
        self.size.setText(f"{round(zoom * 100)}%")
        self.smaller.setEnabled(zoom > ZOOM_MIN)
        self.larger.setEnabled(zoom < ZOOM_MAX)
        self.reset.setEnabled(zoom != 1.0)
        installed = ocr_installed()
        self.ocr.setEnabled(installed)
        self.ocr_note.setText(
            "No OCR engine is installed, so text in pictures is listed as not read." if not installed else
            "Text read by OCR is marked. Off: pictures are skipped and listed as not read, which is quicker."
            if self.ocr.isChecked() else "Off: pictures are skipped and listed as not read.")
        has_model = brief.available()
        self.brief.setEnabled(has_model)
        self.brief_note.setText(
            "No AI-brief model is installed, so summaries are shown as lines only." if not has_model else
            "A local model rewrites the summary into prose in its own words; the lines stay below, with their "
            "references. Slower, and it can occasionally rephrase inexactly. Off: the lines only, which is quicker."
            if self.brief.isChecked() else "Off: summaries are shown as lines from the document only.")


def ocr_installed():
    """Either engine: RapidOCR's models (photos, pasted pictures) or Tesseract (scanned PDFs, through the reader)."""
    return picture_ocr.available() or ocr.tessdata() is not None


def system_theme():
    return "dark" if QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"


def animations_enabled():
    """Windows' "Animation effects" setting (Reduce motion). Elsewhere, assume on."""
    if sys.platform != "win32":
        return True
    on = ctypes.c_bool(True)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)   # SPI_GETCLIENTAREAANIMATION
    return bool(on.value)


def label(text, name):
    w = QLabel(text)
    w.setObjectName(name)
    return w


class ReadingView(QTextBrowser):
    """A pane's one scroll area. The view fills the pane; its text column starts at the pane's padding, in line with
    the controls above it, and stops at about READING_CHARS characters, so lines stay readable at any width."""

    def __init__(self, accessible_name):
        super().__init__()
        self.setOpenLinks(False)
        self.setFrameShape(QFrame.NoFrame)
        self.setAccessibleName(accessible_name)
        font = QFont(tk.FONT)
        font.setPixelSize(tk.TEXT_READING)
        sample = "the quick brown fox jumps over the lazy dog "     # the width of ordinary text, per character
        self.base_column = self.column = round(QFontMetrics(font).horizontalAdvance(sample) / len(sample)
                                               * tk.READING_CHARS)
        self.zoom = 1.0

    def set_html(self, html, keep_scroll=False):
        """Show html, every text size scaled by the zoom; the column scales with it, so lines keep READING_CHARS."""
        bar = self.verticalScrollBar()
        at = bar.value()
        self.column = round(self.base_column * self.zoom)
        self.setHtml(re.sub(r"font-size:\s*(\d+)px", lambda m: f"font-size:{round(int(m[1]) * self.zoom)}px", html))
        self._fit()
        bar.setValue(at if keep_scroll else 0)

    def _fit(self):
        right = max(tk.PAD, self.viewport().width() - tk.PAD - self.column)
        root = self.document().rootFrame()
        fmt = root.frameFormat()
        if (fmt.leftMargin(), fmt.rightMargin(), fmt.topMargin()) != (tk.PAD, right, tk.PAD):
            fmt.setLeftMargin(tk.PAD)
            fmt.setRightMargin(right)
            fmt.setTopMargin(tk.PAD)
            fmt.setBottomMargin(tk.PAD)
            root.setFrameFormat(fmt)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()


class ElidedLabel(QLabel):
    """A label that shortens its text with "…" in the middle when it does not fit; the full text is its tooltip."""

    def __init__(self, name):
        super().__init__()
        self.setObjectName(name)
        self.full = ""
        self.setMinimumWidth(tk.PAD * 2)

    def set_full(self, text):
        self.full = text
        self.setToolTip(text)
        self._elide()

    def _elide(self):
        super().setText(self.fontMetrics().elidedText(self.full, Qt.ElideMiddle, self.width()))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()


def pane(caption, view, beside=(), right=(), rows=()):
    """A pane: its caption row (the caption, widgets beside it, widgets at the right), more rows, then its view."""
    frame = QFrame()
    frame.setObjectName("pane")
    box = QVBoxLayout(frame)
    box.setContentsMargins(0, tk.GROUP, 0, 0)
    box.setSpacing(tk.RELATED)
    top = QHBoxLayout()
    top.setSpacing(tk.RELATED)
    top.addWidget(label(caption, "caption"))
    for w in beside:
        top.addSpacing(tk.RELATED)
        top.addWidget(w)
    top.addStretch()
    for w in right:
        top.addWidget(w)
    for row in (top, *rows):
        row.setContentsMargins(tk.PAD, 0, tk.PAD, 0)
        box.addLayout(row)
    box.addWidget(view, 1)
    return frame


class MainWindow(QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings if settings is not None else app_settings()
        choice = self.settings.value("theme", "system")
        self.theme_choice = choice if choice in THEME_NAMES else "system"
        self.ocr_on = self.settings.value("ocr", True, type=bool)
        self.brief_on = self.settings.value("brief", True, type=bool)
        if not self.ocr_on:
            os.environ[ocr.SWITCH_ENV] = "off"      # the workers inherit it: pictures are listed as not read
        self.motion = animations_enabled()
        self.setWindowTitle("SummarEase")
        self.setWindowIcon(QIcon(str(ICON)))
        self.resize(*tk.WINDOW)
        self.setMinimumSize(*tk.MIN_WINDOW)
        self.setAcceptDrops(True)
        self.theme = None
        self.blocks, self.source, self.name = [], None, None       # what the Source pane shows
        self.summary, self.summary_state = None, "idle"              # idle | working | error
        self.read_job = self.sum_job = self.export_job = None
        self.exporting = None                                       # (path, "summary" | "source") being built
        self.reading = None
        self.source_info = ""                                       # the Source pane's status for this document
        self.return_to = None                                       # the summary's scroll position before a link
        self.details = {"source": False, "summary": False}         # gap details open

        # header
        self.open_button = QPushButton("Open document…")
        self.open_button.clicked.connect(self.choose_file)
        self.paste_button = QPushButton("Paste")
        self.paste_button.setToolTip("Paste text or a picture from the clipboard (Ctrl+V). Nothing pasted is stored.")
        self.paste_button.clicked.connect(lambda: self.paste())
        self.doc_label = ElidedLabel("docname")
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setToolTip("Stop the work in progress (Esc). What is shown stays.")
        self.cancel_button.clicked.connect(self.cancel_work)
        self.cancel_button.hide()
        self.settings_button = QPushButton("Settings")
        self.settings_button.setToolTip("Appearance, text size and OCR (Ctrl+,)")
        self.settings_button.clicked.connect(self.show_settings)
        self.help_button = QPushButton("Help")
        self.help_button.clicked.connect(self.show_help)
        header = QHBoxLayout()
        header.setSpacing(tk.RELATED)
        header.addWidget(label("SummarEase", "brand"))
        header.addSpacing(tk.GROUP)
        header.addWidget(self.doc_label, 1)
        header.addSpacing(tk.GROUP)
        header.addWidget(self.cancel_button)
        header.addWidget(self.open_button)
        header.addWidget(self.paste_button)
        header.addWidget(self.settings_button)
        header.addWidget(self.help_button)

        # Source pane
        self.source_status = label("", "secondary")
        self.source_view = ReadingView("Source text")
        self.source_view.anchorClicked.connect(lambda url: self.follow(url, "source"))
        self.find_field = QLineEdit()
        self.find_field.setPlaceholderText("Find in source")
        self.find_field.setAccessibleName("Find in source")
        self.find_field.setClearButtonEnabled(True)
        self.find_field.returnPressed.connect(lambda: self.find_next())
        self.find_field.setAcceptDrops(False)       # a drop anywhere opens it; the window decides
        self.find_prev = QPushButton("\u2191")
        self.find_prev.setAccessibleName("Previous match")
        self.find_prev.setToolTip("Previous match (Shift+Enter)")
        self.find_prev.clicked.connect(lambda: self.find_next(backward=True))
        self.find_after = QPushButton("\u2193")
        self.find_after.setAccessibleName("Next match")
        self.find_after.setToolTip("Next match (Enter)")
        self.find_after.clicked.connect(lambda: self.find_next())
        for b in (self.find_prev, self.find_after):
            b.setObjectName("square")
            b.setEnabled(False)
        self.find_field.textChanged.connect(lambda text: [b.setEnabled(bool(text.strip()))
                                                          for b in (self.find_prev, self.find_after)])
        self.back_button = QPushButton("Back to summary")
        self.back_button.clicked.connect(self.back_to_summary)
        self.back_button.hide()
        self.source_copy = QPushButton("Copy")
        self.source_copy.setAccessibleName("Copy the readable text")
        self.source_copy.clicked.connect(self.copy_source)
        self.source_export = QPushButton("Export…")
        self.source_export.setAccessibleName("Export the readable text")
        self.source_export.clicked.connect(self.export_source)
        find_row = QHBoxLayout()
        find_row.setSpacing(tk.RELATED)
        find_row.addWidget(self.find_field, 1)
        find_row.addWidget(self.find_prev)
        find_row.addWidget(self.find_after)
        find_row.addWidget(self.back_button)
        self.source_pane = pane("SOURCE", self.source_view, beside=[self.source_status],
                                right=[self.source_copy, self.source_export], rows=[find_row])

        # Summary pane
        self.level = ChoiceBox()
        self.level.setAccessibleName("Detail level")
        for key in LEVELS:
            self.level.addItem(LEVEL_NAMES[key], key)
        self.level.setCurrentIndex(LEVELS.index(DEFAULT_LEVEL))
        self.level.currentIndexChanged.connect(self.refresh_summary_controls)
        level_label = label("Detail level", "secondary")
        level_label.setBuddy(self.level)
        self.summarize_button = QPushButton("Summarize")
        self.summarize_button.setObjectName("primary")
        self.summarize_button.clicked.connect(self.start_summary)
        self.copy_button = QPushButton("Copy")
        self.copy_button.setAccessibleName("Copy the summary")
        self.copy_button.clicked.connect(self.copy_summary)
        self.export_button = QPushButton("Export…")
        self.export_button.setAccessibleName("Export the summary")
        self.export_button.clicked.connect(self.export_summary)
        self.hint = label("", "hint")
        self.notice = label("", "notice")
        self.notice.setWordWrap(True)
        self.summary_view = ReadingView("Summary")
        self.summary_view.anchorClicked.connect(lambda url: self.follow(url, "summary"))
        controls = QHBoxLayout()
        controls.setSpacing(tk.RELATED)
        controls.addWidget(level_label)
        controls.addWidget(self.level)
        controls.addWidget(self.summarize_button)
        controls.addStretch()
        texts = QVBoxLayout()
        texts.setSpacing(tk.TIGHT)
        texts.addWidget(self.hint)
        texts.addWidget(self.notice)
        self.summary_pane = pane("SUMMARY", self.summary_view, right=[self.copy_button, self.export_button],
                                 rows=[controls, texts])

        # workspace: side by side, or tabs when narrow
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setHandleWidth(tk.GROUP)
        self.splitter.setChildrenCollapsible(False)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.splitter)
        self.stack.addWidget(self.tabs)
        self.narrow = None
        self._layout_panes()

        column = QVBoxLayout()
        column.setContentsMargins(tk.PAD, tk.GROUP, tk.PAD, tk.PAD)
        column.setSpacing(tk.GROUP)
        column.addLayout(header)
        column.addWidget(self.stack, 1)
        page = QWidget()
        page.setObjectName("page")
        page.setLayout(column)
        self.setCentralWidget(page)
        self.overlay = DropOverlay(self)
        order = (self.cancel_button, self.open_button, self.paste_button, self.settings_button, self.help_button,
                 self.source_copy, self.source_export, self.find_field, self.find_prev, self.find_after,
                 self.back_button, self.source_view, self.copy_button,
                 self.export_button, self.level, self.summarize_button, self.summary_view)    # the screen's order
        for a, b in zip(order, order[1:]):
            QWidget.setTabOrder(a, b)

        QShortcut(QKeySequence.Paste, self, lambda: self.paste())
        QShortcut(QKeySequence("Ctrl+,"), self, self.show_settings)
        QShortcut(QKeySequence.Open, self, self.choose_file)
        QShortcut(QKeySequence.Find, self, self.focus_find)
        QShortcut(QKeySequence("Shift+Return"), self.find_field, lambda: self.find_next(backward=True),
                  context=Qt.WidgetShortcut)
        QShortcut(QKeySequence(Qt.Key_Escape), self, self.cancel_work)
        for keys, step in ((QKeySequence.ZoomIn, 1), (QKeySequence("Ctrl+="), 1), (QKeySequence.ZoomOut, -1),
                           (QKeySequence("Ctrl+0"), 0)):
            QShortcut(keys, self, lambda step=step: self.set_zoom(step))
        self.timer = QTimer(self, interval=POLL_MS)
        self.timer.timeout.connect(self._poll)
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda *_: self.apply_theme())
        self.apply_theme()
        zoom = self.settings.value("zoom", 1.0, type=float)
        if zoom != 1.0:
            self._apply_zoom(zoom)
        self.refresh_summary_controls()

    # -- layout and theme -----------------------------------------------------------------------------------------
    def _layout_panes(self):
        narrow = self.width() < tk.NARROW
        if narrow == self.narrow:
            return
        self.narrow = narrow
        for caption in self.findChildren(QLabel, "caption"):     # the tabs name the panes
            caption.setVisible(not narrow)
        if narrow:
            self.tabs.addTab(self.source_pane, "Source")
            self.tabs.addTab(self.summary_pane, "Summary")
            self.stack.setCurrentWidget(self.tabs)
        else:
            self.tabs.clear()
            self.splitter.addWidget(self.source_pane)
            self.splitter.addWidget(self.summary_pane)
            self.source_pane.show()
            self.summary_pane.show()
            share = int(1000 * tk.SUMMARY_SHARE)
            self.splitter.setSizes([1000 - share, share])
            self.stack.setCurrentWidget(self.splitter)

    def apply_theme(self, name=None):
        """Use "light", "dark" or (None) Windows' setting: the style sheet, the palette and both texts are rebuilt,
        in place, keeping their scroll positions."""
        name = name or (self.theme_choice if self.theme_choice != "system" else system_theme())
        if name == self.theme:
            return
        self.theme = name
        t = tk.THEMES[name]
        QApplication.setPalette(qt_palette(t))
        self.setStyleSheet(style_sheet(t))
        self.render_source(keep_scroll=True)
        self.render_summary(keep_scroll=True)
        self.overlay.update()

    def set_theme_choice(self, choice):
        """"system", "light" or "dark", from Settings: applied now and kept."""
        self.theme_choice = choice
        self.settings.setValue("theme", choice)
        self.apply_theme()

    def set_ocr(self, on):
        """Read text in pictures, from Settings: the next document read uses it (the workers inherit it)."""
        self.ocr_on = on
        self.settings.setValue("ocr", on)
        if on:
            os.environ.pop(ocr.SWITCH_ENV, None)
        else:
            os.environ[ocr.SWITCH_ENV] = "off"

    def set_brief(self, on):
        """Write summaries as an AI brief, from Settings: the next Summarize uses it. The last summary is unchanged."""
        self.brief_on = on
        self.settings.setValue("brief", on)

    def show_settings(self):
        open_dialog(SettingsDialog(self), self.motion)

    def _placeholder(self, text):
        t = tk.THEMES[self.theme]
        return (f'<body style="font-family:\'{tk.FONT}\'; font-size:{tk.TEXT_READING}px;">'
                f'<p style="color:{t["secondary"]};">{text}</p></body>')

    def render_source(self, keep_scroll=False):
        html = to_html(self.blocks, tk.THEMES[self.theme], self.details["source"]) if self.blocks \
            else self._placeholder(EMPTY_SOURCE)
        self.source_view.set_html(html, keep_scroll)
        self._anchors = None

    def render_summary(self, keep_scroll=False):
        if self.summary:
            html = present.to_html(self.summary, tk.THEMES[self.theme], self.details["summary"])
        else:
            html = self._placeholder(READY_SUMMARY if self.source else EMPTY_SUMMARY)
        self.summary_view.set_html(html, keep_scroll)

    # -- input ----------------------------------------------------------------------------------------------------
    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open document", "",
                                              "Documents and photos (" + " ".join(f"*{e}" for e in SUPPORTED) + ")")
        if path:
            self.open_file(path)

    def open_file(self, path):
        path = Path(path)
        if path.suffix.lower() not in SUPPORTED:
            self.source_status.setText(f"SummarEase reads {FORMATS} files. That file was not opened.")
            return
        self._start_read(Job(read, str(path)), path.name)

    def _start_read(self, job, name):
        if self.read_job:
            self.read_job.cancel()
        self.read_job, self.reading = job, name
        self.source_status.setText("Reading…")
        self.refresh_buttons()
        self.timer.start()

    def paste(self):
        """Ctrl+V and Paste: what the clipboard holds (take)."""
        self.take(QGuiApplication.clipboard().mimeData())

    def take(self, mime, dropped=False):
        """A file opens (the first, if several); text is shown; a picture is read by OCR. Copied text wins over a
        picture: word processors put a picture of the selection on the clipboard too. Nothing pasted is stored."""
        files = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()] if mime.hasUrls() else []
        if files:
            self.open_file(files[0])
            if len(files) > 1 and self.read_job:
                self.source_status.setText(f"Reading the first of the {'dropped' if dropped else 'pasted'} files…")
        elif mime.hasText() and mime.text().strip():
            self.paste_text(mime.text())
        elif mime.hasImage():
            self.paste_picture(mime.imageData())
        else:
            self.source_status.setText("There is no text or picture to paste." if not dropped
                                       else "That can't be opened.")

    def paste_picture(self, image):
        """A picture from the clipboard or a drop: its bytes go to a worker and are read in memory, never saved."""
        image = image.toImage() if isinstance(image, QPixmap) else QImage(image)
        if image.isNull():
            self.source_status.setText("That picture couldn't be read.")
            return
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        image.save(buf, "PNG")
        self._start_read(Job(read_image, bytes(buf.data())), PASTED_PICTURE)
        log.info("pasted picture: %d x %d", image.width(), image.height())

    def paste_text(self, text=None):
        """Show pasted text (the clipboard's, unless given). It is kept in memory only, never written anywhere."""
        text = QGuiApplication.clipboard().text() if text is None else text
        if not text.strip():
            self.source_status.setText("The clipboard has no text to paste.")
            return
        if self.read_job:
            self.read_job.cancel()
            self.read_job = None
        blocks = from_text(text)
        self.set_source(blocks, source_from_text(blocks), "Pasted text (not stored)",
                        f"{len(blocks)} paragraph{'s' * (len(blocks) != 1)}")
        log.info("pasted text shown: %d words", len(text.split()))

    def set_source(self, blocks, source, name, status):
        """A new document: the Source pane shows it, and the summary of the last one goes (it is not this one's)."""
        if self.sum_job:
            self.sum_job.cancel()
            self.sum_job = None
        self.blocks, self.source, self.name = blocks, source, name
        self.summary, self.summary_state = None, "idle"
        self.details = {"source": False, "summary": False}
        self.doc_label.set_full(name)
        self.setWindowTitle(f"{name} - SummarEase")
        self.source_info = status
        self.source_status.setText(status)
        self.back_button.hide()
        self.render_source()
        self.render_summary()
        self.refresh_summary_controls()
        if self.motion:
            fade_in(self.source_view, CONTENT_MS)

    def dragEnterEvent(self, e):
        """The overlay takes over: it says what a drop will do and receives it."""
        self.overlay.show_for(e.mimeData())
        e.acceptProposedAction()

    def dropEvent(self, e):         # dropped before the overlay was entered
        self.overlay.leave()
        if describe_drop(e.mimeData())[0]:
            e.acceptProposedAction()
            self.take(e.mimeData(), dropped=True)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._layout_panes()
        if self.overlay.isVisible():
            self.overlay.setGeometry(self.overlay.parentWidget().rect())

    # -- summary --------------------------------------------------------------------------------------------------
    def chosen_level(self):
        return self.level.currentData()

    def refresh_summary_controls(self):
        """The level's one-line explanation, the buttons, and the notice for the summary's state. Changing the
        level only changes this: it never starts work and never clears the summary shown."""
        level = self.chosen_level()
        self.hint.setText(LEVEL_HINTS[level])
        self.summarize_button.setEnabled(self.source is not None and self.summary_state != "working")
        self.refresh_buttons()
        state = self.summary_state
        if state == "working":
            text = f"Summarizing ({LEVEL_NAMES[self.working_level]})…" + (" The last summary stays until it is ready."
                                                                         if self.summary else "")
        elif state == "error":
            text = f"Couldn't summarize: {self.error}." + (" The last summary is still shown." if self.summary else "")
        elif self.summary and self.summary.level != level:
            text = (f"This is the {LEVEL_NAMES[self.summary.level]} summary. "
                    f"Press Summarize for {LEVEL_NAMES[level]}.")
        elif self.summary and self.summary.empty:
            text = f"{LEVEL_NAMES[self.summary.level]}: no lines. The summary says why."
        elif self.summary:
            n = len(self.summary.lines)
            text = (f"{LEVEL_NAMES[self.summary.level]}: {n} line{'s' * (n != 1)}, {self.summary.words} of "
                    f"{self.summary.total} words.")
        else:
            text = ""
        self.notice.setText(text)
        self.notice.setProperty("state", "error" if state == "error" else "")
        self.notice.style().unpolish(self.notice)
        self.notice.style().polish(self.notice)

    def start_summary(self):
        if not self.source or self.summary_state == "working":
            return
        self.working_level = self.chosen_level()
        self.sum_job = Job(call, brief.summarize_with_brief, self.source, self.working_level, self.brief_on,
                           time_limit=SUMMARIZE_LIMIT)
        self.summary_state = "working"
        self.refresh_summary_controls()
        self.timer.start()

    def copy_summary(self):
        if self.summary:
            QGuiApplication.clipboard().setText(present.as_text(self.summary))
            self.notice.setText(f"Copied the {LEVEL_NAMES[self.summary.level]} summary.")

    def copy_source(self):
        """The readable text, as shown (record C5, C6), with SummarEase's marks: OCR, notes, what couldn't be read."""
        if self.blocks:
            QGuiApplication.clipboard().setText(present.as_text(present.source_paragraphs(self.blocks)))
            self.source_status.setText("Copied the readable text.")

    def export_summary(self):
        if self.summary:
            self._export("summary", f"Export the {LEVEL_NAMES[self.summary.level]} summary",
                         f"{LEVEL_NAMES[self.summary.level]} summary")

    def export_source(self):
        if self.blocks:
            self._export("source", "Export the readable text", "Readable text")

    def _export(self, what, title, suffix):
        folder = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        stem = ("Pasted text" if not self.name or not self.source or self.source.unit == "paragraph"
                else "Pasted picture" if self.name == PASTED_PICTURE else Path(self.name).stem)
        path, _ = QFileDialog.getSaveFileName(self, title, str(Path(folder) / f"{stem} - {suffix}.pdf"),
                                              "PDF (*.pdf);;Word document (*.docx)",
                                              options=QFileDialog.DontConfirmOverwrite)
        if path:
            self.export_to(path, what)

    def refresh_buttons(self):
        """Copy and Export of each pane, and Cancel, for what is shown and what runs."""
        self.copy_button.setEnabled(self.summary is not None)
        self.export_button.setEnabled(self.summary is not None and not self.export_job)
        self.source_copy.setEnabled(bool(self.blocks))
        self.source_export.setEnabled(bool(self.blocks) and not self.export_job)
        self.cancel_button.setVisible(any((self.read_job, self.sum_job, self.export_job)))

    def tell(self, what, text):
        (self.notice if what == "summary" else self.source_status).setText(text)

    def export_to(self, path, what="summary"):
        """Build and check a new file in a worker (the window stays responsive), then save it here: a taken name
        gets a number, so nothing is overwritten."""
        if self.export_job:
            return
        kind = Path(path).suffix.lower()
        if kind not in (".pdf", ".docx"):
            self.tell(what, "Couldn't export: SummarEase exports PDF and Word (.docx) files.")
            return
        paras = present.paragraphs(self.summary) if what == "summary" else present.source_paragraphs(self.blocks)
        self.export_job = Job(call, export.prepare, paras, kind, time_limit=EXPORT_LIMIT)
        self.exporting = (Path(path), what)
        self.tell(what, "Exporting…")
        self.refresh_buttons()
        self.timer.start()

    def _export_done(self, outcome):
        (path, what), self.exporting = self.exporting, None
        state, value = outcome
        try:
            if state != "ok":
                raise export.ExportError("the new file did not pass its check" if value == "ExportError" else value)
            final, _ = export.publish(value, path)
        except (export.ExportError, OSError) as e:
            reason = str(e) if isinstance(e, export.ExportError) else "the file could not be written there"
            self.tell(what, f"Couldn't export: {reason}. Nothing was saved.")
            log.info("export failed: %s", type(e).__name__)
            return None
        renamed = "" if final == path else " That name was taken, so a number was added."
        self.tell(what, f"Exported as {final.name}.{renamed}")
        log.info("exported %s %s", what, final.suffix)
        return final

    def cancel_work(self):
        """Stop whatever runs. What is shown stays: the last summary, the open document."""
        if self.read_job:
            self.read_job.cancel()
            self.read_job = None
            self.source_status.setText(f"Stopped reading. {self.source_info}".strip())
        if self.sum_job:
            self.sum_job.cancel()
            self.sum_job = None
            self.summary_state = "idle"
            self.refresh_summary_controls()
            self.notice.setText("Stopped." + (" The last summary is still shown." if self.summary else ""))
        if self.export_job:
            self.export_job.cancel()
            what = self.exporting[1]
            self.export_job = self.exporting = None
            self.tell(what, "Export stopped. Nothing was saved.")
        self.refresh_buttons()

    def show_help(self):
        box = QMessageBox(self)
        box.setWindowTitle("Help and about SummarEase")
        box.setTextFormat(Qt.RichText)
        state = ("available" if self.ocr_on else "switched off in Settings") if ocr_installed() else \
            "not installed, so text in pictures is listed as not read"
        box.setText(HELP.format(ocr=state, settings=escape(self.settings.fileName())))
        open_dialog(box, self.motion)

    # -- source: find, zoom, links --------------------------------------------------------------------------------
    def focus_find(self):
        if self.narrow:
            self.tabs.setCurrentWidget(self.source_pane)
        self.find_field.setFocus()
        self.find_field.selectAll()

    def find_next(self, backward=False):
        """The next (or previous) match in the Source, from where the last one was; at the end it starts again."""
        text = self.find_field.text().strip()
        if not text:
            return False
        view = self.source_view
        flags = QTextDocument.FindBackward if backward else QTextDocument.FindFlag(0)
        if not view.find(text, flags):
            cursor = view.textCursor()
            cursor.movePosition(cursor.MoveOperation.End if backward else cursor.MoveOperation.Start)
            view.setTextCursor(cursor)
            if not view.find(text, flags):
                self.source_status.setText("No match in the source.")
                return False
        self.source_status.setText(self.source_info)
        return True

    def set_zoom(self, step):
        """Text size of both reading panes: step 1 larger, -1 smaller, 0 back to normal."""
        zoom = 1.0 if step == 0 else min(ZOOM_MAX, max(ZOOM_MIN, self.source_view.zoom + step * ZOOM_STEP))
        self._apply_zoom(zoom)
        self.settings.setValue("zoom", self.source_view.zoom)

    def _apply_zoom(self, zoom):
        for view in (self.source_view, self.summary_view):
            view.zoom = round(min(ZOOM_MAX, max(ZOOM_MIN, zoom)), 2)
        self.render_source(keep_scroll=True)
        self.render_summary(keep_scroll=True)

    def anchors(self):
        """{anchor name: position} in the Source pane's text, found once per rendering."""
        if self._anchors is not None:
            return self._anchors
        out, block = {}, self.source_view.document().begin()
        while block.isValid():
            for name in block.charFormat().anchorNames():      # an anchor before a paragraph sits on its block
                out.setdefault(name, block.position())
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                for name in frag.charFormat().anchorNames():
                    out.setdefault(name, frag.position())
                it += 1
            block = block.next()
        self._anchors = out
        return out

    def show_line(self, line):
        """Scroll the Source to a summary line and select it there: that occurrence, in its own page, slide or
        paragraph, not the first match elsewhere. If the text can't be found as shown, scroll to its unit."""
        view = self.source_view
        view.scrollToAnchor(f"u{line.unit}")
        anchors = self.anchors()
        start = anchors.get(f"u{line.unit}")
        if start is None:
            return False
        later = [p for p in anchors.values() if p > start]
        words = r"\s+".join(QRegularExpression.escape(w) for w in line.text.split())
        found = view.document().find(QRegularExpression(words, QRegularExpression.UseUnicodePropertiesOption), start)
        if found.isNull() or (later and found.selectionStart() >= min(later)):
            return False
        view.setTextCursor(found)
        view.ensureCursorVisible()
        return True

    def back_to_summary(self):
        if self.narrow:
            self.tabs.setCurrentWidget(self.summary_pane)
        if self.return_to is not None:
            self.summary_view.verticalScrollBar().setValue(self.return_to)
        self.summary_view.setFocus()
        self.back_button.hide()

    def follow(self, url, where):
        """A link: "#gap-details" opens or closes that pane's gap details; "#l<id>" shows and selects that summary
        line in the Source; "#u<n>" shows unit n in the Source."""
        anchor = url.toString()
        if anchor == DETAILS:
            self.details[where] = not self.details[where]
            (self.render_source if where == "source" else self.render_summary)(keep_scroll=True)
            return
        if not anchor.startswith(("#u", "#l")):
            return
        if self.narrow:
            self.tabs.setCurrentWidget(self.source_pane)
        if where == "summary":
            self.return_to = self.summary_view.verticalScrollBar().value()
            self.back_button.show()
        line = next((l for l in self.summary.lines if f"#l{l.id}" == anchor), None) if self.summary else None
        if line:
            self.show_line(line)
        elif anchor.startswith("#u"):
            self.source_view.scrollToAnchor(anchor[1:])

    # -- workers --------------------------------------------------------------------------------------------------
    def _poll(self):
        if self.read_job and (res := self.read_job.poll()) is not None:
            self._read_done(res, time.monotonic() - self.read_job.started)
            self.read_job = None
        if self.sum_job and (res := self.sum_job.poll()) is not None:
            self._summary_done(res, time.monotonic() - self.sum_job.started)
            self.sum_job = None
        if self.export_job and (res := self.export_job.poll()) is not None:
            self.export_job = None
            self._export_done(res)
        if not self.read_job and not self.sum_job and not self.export_job:
            self.timer.stop()
        self.refresh_buttons()

    def _read_done(self, outcome, seconds):
        state, value = outcome
        res, bold = value if state == "ok" else (None, None)
        if res is not None and res.status == "ok":
            rec = res.record
            blocks = from_record(rec, bold)
            counts = f"{rec.unit_count} {rec.unit}{'s' * (rec.unit_count != 1)}" if rec.unit != "block" else ""
            empty = not any(b.kind not in ("label", "note", "gap", "gaps") for b in blocks)
            status = " · ".join(s for s in (counts, "No text was found in this document." if empty else "") if s)
            self.set_source(blocks, source_from_record(rec, blocks), self.reading, status or "Read in full.")
            log.info("read %s: %d %ss, %d blocks, %.1f s", rec.format, rec.unit_count, rec.unit, len(blocks), seconds)
        else:
            reason = value if res is None else "it is too large to read" if res.status == "pending" else res.reason
            self.source_status.setText(f"Couldn't open {self.reading}: {reason}.")
            log.info("read failed: %s, %.1f s", reason, seconds)

    def _summary_done(self, outcome, seconds):
        state, value = outcome
        if state == "ok":
            self.summary, self.summary_state = value, "idle"
            self.details["summary"] = False
            self.render_summary()
            if self.motion:
                fade_in(self.summary_view, CONTENT_MS)
            log.info("summary %s by %s: %d lines, %d of %d words (budget %d), brief %s, %.1f s", value.level,
                     value.method, len(value.lines), value.words, value.total, value.budget,
                     "yes" if value.brief_text else "no", seconds)   # whether, never the brief itself (no text in logs)
        else:
            self.summary_state, self.error = "error", value
            log.info("summary failed: %s, %.1f s", value, seconds)
        self.refresh_summary_controls()

    def closeEvent(self, e):
        for job in (self.read_job, self.sum_job, self.export_job):
            if job:
                job.cancel()
        super().closeEvent(e)


def main():
    multiprocessing.freeze_support()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    app = QApplication(sys.argv)
    app.setApplicationName("SummarEase")
    app.setStyle("Fusion")
    if not animations_enabled():    # Reduce motion: no animated menus, combo boxes or tooltips
        for effect in (Qt.UI_AnimateMenu, Qt.UI_FadeMenu, Qt.UI_AnimateCombo, Qt.UI_AnimateTooltip,
                       Qt.UI_FadeTooltip, Qt.UI_AnimateToolBox):
            QApplication.setEffectEnabled(effect, False)
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
