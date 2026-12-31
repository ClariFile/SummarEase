"""The SummarEase window. Run: python -m summarease.app

A header (the app, the document's name, Open file, Settings, Help, and Cancel while work runs), then two cards side by
side, or as tabs on a narrow window: the Original (the file's pages, or a Text side to type or paste into) and the
Summary (the detail level, Copy and Export), which follows what is shown without a button. Settings can add the
Extracted text card between them, for checking. Reading, summarizing and building an export run in worker processes
(worker.py); the window polls them and is updated in place. Pasted text stays in memory (record C9). Logs carry counts
and fixed reasons only: never document text or file names."""
import ctypes
import logging
import multiprocessing
import os
import re
import sys
import time
from collections import OrderedDict
from dataclasses import replace
from html import escape
from pathlib import Path

from PySide6.QtCore import (
    QBuffer, QEasingCurve, QEvent, QIODevice, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, QRegularExpression,
    QSettings, QSize, QStandardPaths, Qt, QTimer, QVariantAnimation, Signal,
)
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPalette,
    QPen, QPixmap, QShortcut, QTextDocument,
)
from PySide6.QtWidgets import (
    QAbstractScrollArea, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGraphicsOpacityEffect,
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit,
    QPushButton, QSizePolicy, QSplitter, QStackedWidget, QStyle, QStyledItemDelegate, QStyleOptionButton,
    QTabWidget, QTextBrowser, QVBoxLayout, QWidget,
)

from . import brief, export, figures, present
from . import tokens as tk
from .original import OFFICE, clear_stale, index, locate, render_bytes, render_file
from .readable import DETAILS, from_record, from_text, to_html
from .photo import SUPPORTED
from . import picture_ocr
from .reader import ocr
from .summarize import (
    DEFAULT_LEVEL, LEVEL_HINTS, LEVEL_NAMES, LEVELS, exam_sections, source_from_record, source_from_text, summarize,
)
from .worker import Job, call, read, read_image

ICON = Path(__file__).resolve().parent.parent / "assets" / "icons" / "summarease" / "summarease.ico"
APP_ID = "ClariFile.SummarEase"   # Windows' app id: the taskbar groups and icons the window by it
POLL_MS = 100
REVEAL_MS = 16          # a frame: the AI brief's words appear frame by frame, not as the model's bursts
REVEAL_LAG = 0.35       # seconds: the words shown follow the words written this closely, easing toward them
REVEAL_FLOOR = 30       # characters a second at least, so the last words never crawl
BRIEF_MARK = "⁠"   # invisible (word joiner): where the brief's next words go while it is written
SUMMARIZE_LIMIT = 120   # seconds
EXPORT_LIMIT = 300      # seconds to build and check an export
ORIGINAL_LIMIT = 300    # seconds to draw the original's pages (Office's own limit, 150 s, fits inside)
MATCH_MS = 150          # after a click in the extracted text, the original shows that place
EMPTY_ORIGINAL = "The original's pages appear here."
ZOOM_STEP, ZOOM_MIN, ZOOM_MAX = 0.1, 0.8, 2.0     # text zoom of both reading panes
FORMATS = "PDF, PPTX, DOCX, ODT, JPG, PNG and HEIC"
EMPTY_SOURCE = ("The words read from the original appear here, so you can check them against it. Nothing you "
                "paste is stored.")
PASTED_PICTURE = "Pasted picture (not stored)"
THEME_NAMES = {"system": "Match Windows", "light": "Light", "dark": "Dark"}
# Motion (Emil Kowalski's rules): every movement has a reason (where something went, what changed) and stays short;
# never on what is pressed many times a day (zoom, find, the narrow window's tabs); strong ease-out for what enters,
# strong ease-in-out for what moves on screen; retargeted from where it is; exits faster than entrances; none with
# Windows' animation effects off (Reduce motion).
FADE_IN_MS, FADE_OUT_MS = 200, 140     # the drop overlay
CONTENT_MS = 240                        # a new document's text, or a new summary, settling in
DIALOG_MS = 200                         # Settings and Help opening (closing is at once)
SLIDE_MS = 180                          # a choice's highlight sliding to the new choice (level, Document or Text)
SWITCH_MS = 160                         # the Original card changing between the document and the text
GLIDE_MS = 280                          # a pane scrolling to the place a link or a click asked for
MARK_MS = 200                           # a mark on the original's page fading in
SPIN_MS = 900                           # one turn of the working indicator while pages are drawn
TEXT_MS = 600                           # typing pauses this long before the text becomes what is summarized
PASTED_TEXT = "Pasted text (not stored)"
TEXT_HINT = "Type or paste text here. It is summarized when you pause, and kept in memory only, never stored."
SETTINGS_NOTE = ("Kept on this computer only: appearance, text size and OCR. Nothing about your documents or what "
                 "you paste.")
EMPTY_SUMMARY = "Open a file or paste text. Its summary appears here."
SUMMARIZING = "Summarizing…"
COPIED_MS = 1500          # how long the AI box says "Copied"
FIGURES = "Visual explanations"
FIGURES_ONLY_PPTX = ("This document is not a PowerPoint file. Visual explanations read native charts in PowerPoint "
                     "(.pptx) files only, for now: this document's figures are not analysed.")
FIGURES_NONE = "Open a PowerPoint file to see its charts explained here."
log = logging.getLogger("summarease")
HELP = """<p><b>SummarEase</b> summarizes documents and pasted text on this computer. It makes no network
connections: nothing you open or paste leaves the computer.</p>
<p>Two boxes: the <b>Original</b> and its <b>Summary</b>. The Original has two sides: <b>Document</b>, the open
file's pages, and <b>Text</b>, where you type or paste text. The side shown is summarized as soon as it is there, and
again when you choose another level. Click a line's reference in the summary and the original shows that place,
marked. To check what was read, Settings can show the extracted text beside them. Word, PowerPoint and ODT files are
drawn as pages by your installed Microsoft Office, from a temporary copy that is deleted afterwards; Office itself may
go online, which SummarEase can't control.</p>
<p>Every summary line is taken word for word from the document, with a link to where it is. The <b>AI brief</b> above
it is written on this computer by a local model, from those lines, in its own words: it can occasionally rephrase
inexactly, so the lines it used are one click away. Your documents are only read, never changed.
Pasted text is kept in memory only. Copy and Export make nothing unless you ask: an export is a new file, saved where
you choose, and never replaces a file.</p>
<p><b>Figures</b> opens Visual explanations: when you ask, the open PowerPoint file's charts are read as data, on
this computer. Each takeaway and exam note is worked out by fixed rules, not by AI, and says which stored values it
uses; what can't be checked is said, and unsupported charts are named, not guessed at. Only bar, column and line
charts are analysed for now. Nothing from it goes into the summary, Copy, Export or the AI brief.</p>
<p>OCR (reading text in pictures): {ocr}. Text read by OCR is marked, and what couldn't be read is said. A copied
picture can be pasted, and a file, picture or text dropped on the window; a pasted or dropped picture is read in
memory and not stored.</p>
<p>Settings (appearance, text size, OCR, the AI brief) are kept on this computer only, in {settings}.</p>
<p><b>Keys</b><br>Ctrl+O open · Ctrl+V paste text (to the Text side) or a picture · Ctrl+, settings · Ctrl+F find in the extracted text (when shown) · Enter / Shift+Enter next / previous
match<br>Ctrl+= / Ctrl+- / Ctrl+0 text size · Esc cancel the work in progress</p>
<p><b>Licences</b><br>SummarEase is free software under the GNU Affero General Public License, version 3. It uses
PyMuPDF (GNU AGPL 3), Qt for Python (PySide6, GNU LGPL 3), Tesseract OCR (Apache 2.0), RapidOCR with PaddleOCR's
models (Apache 2.0), ONNX Runtime and ONNX Runtime GenAI (MIT), Phi-3.5-mini (MIT), OpenCV (Apache 2.0), Pillow
(MIT-CMU) and pillow-heif (BSD 3, with libheif under GNU LGPL 3).</p>"""


def style_sheet(t):
    """The window's style sheet for a theme: every colour comes from it, none from the system. Violet only on the
    primary button, focus outlines, the current tab's bar and links (as teal in ClassiFile)."""
    return f"""
QWidget {{ font-family: "{tk.FONT}"; font-size: {tk.TEXT_BODY}px; color: {t['text']}; }}
QMainWindow, QWidget#page {{ background: {t['window']}; }}
QFrame#card {{ background: {t['base']}; border: {tk.HAIR}px solid {t['divider']}; border-radius: {tk.RADIUS_PANEL}px; }}
QWidget#cardhead, QWidget#cardbody {{ background: transparent; }}
QFrame#rule {{ background: {t['divider']}; border: none; }}
QLabel#cardtitle {{ font-weight: {tk.WEIGHT_STRONG}; }}
QLabel#brand, QLabel#title {{ font-size: {tk.TEXT_HEADING}px; font-weight: {tk.WEIGHT_STRONG}; }}
QLabel#docname, QLabel#secondary {{ color: {t['secondary']}; }}
QLabel#cardstatus {{ color: {t['secondary']}; font-size: {tk.TEXT_SECONDARY}px; }}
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
QPushButton#quiet {{ border-color: transparent; color: {t['secondary']}; }}
QPushButton#quiet:hover {{ color: {t['text']}; }}
QPushButton#quiet:disabled {{ border-color: transparent; }}
QPushButton#quiet:focus {{ border: {tk.HAIR + 1}px solid {t['accent']}; }}
QPushButton#quiet:checked {{ color: {t['text']}; background: {t['pressed']}; }}
QPlainTextEdit#editor {{ background: transparent; border: none; font-size: {tk.TEXT_READING}px;
                         selection-background-color: {t['selection']}; selection-color: {t['text']}; }}
QLineEdit {{ border: {tk.HAIR}px solid {t['control']}; border-radius: {tk.RADIUS_CONTROL}px; background: {t['base']};
             padding: {tk.RELATED - tk.HAIR}px {tk.RELATED + tk.TIGHT}px; min-height: {tk.CONTROL_TEXT}px;
             selection-background-color: {t['selection']}; selection-color: {t['text']}; }}
QPushButton:focus, QComboBox:focus, QLineEdit:focus {{ border: {tk.HAIR + 1}px solid {t['accent']}; }}
QComboBox {{ border: {tk.HAIR}px solid {t['control']}; border-radius: {tk.RADIUS_CONTROL}px; background: {t['base']};
             padding: {tk.RELATED - tk.HAIR}px {tk.RELATED + tk.TIGHT}px; min-height: {tk.CONTROL_TEXT}px;
             combobox-popup: 0; }}
QComboBox:hover {{ background: {t['hover']}; }}
QComboBox::drop-down {{ border: none; width: {tk.PAD}px; }}
QComboBox QAbstractItemView {{ background: {t['raised']}; border: {tk.HAIR}px solid {t['divider']};
                               selection-background-color: {t['selection']}; selection-color: {t['text']};
                               outline: none; }}
QComboBox QAbstractItemView::item {{ min-height: {tk.CONTROL_TEXT + tk.RELATED}px; padding: 0 {tk.RELATED}px; }}
QComboBox QAbstractItemView::item:selected {{ background: {t['selection']}; color: {t['text']}; }}
QTextBrowser {{ background: transparent; border: none; selection-background-color: {t['selection']};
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
QScrollBar:horizontal {{ background: transparent; height: {tk.RELATED + tk.TIGHT}px; margin: {tk.TIGHT}px; }}
QScrollBar::handle:horizontal {{ background: {t['control']}; border-radius: {tk.TIGHT}px; min-width: {tk.PAD}px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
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
    is drawn here, a chevron in the theme's secondary colour, centred in the drop-down's width. The open list uses the
    plain item delegate: the default one ignores the style sheet, so the current choice was hardly marked."""

    def __init__(self):
        super().__init__()
        self.setItemDelegate(QStyledItemDelegate(self))

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(self.palette().color(QPalette.PlaceholderText), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - tk.PAD / 2 - tk.HAIR, self.height() / 2
        p.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])
        p.end()


class CheckBox(QCheckBox):
    """Fusion outlines a check box in a darker shade of the window, which can't be seen on the dark theme: the box is
    drawn here in the theme's own colours, the outline as the other controls', violet with the keyboard focus."""

    def paintEvent(self, e):
        super().paintEvent(e)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        box = QRectF(self.style().subElementRect(QStyle.SE_CheckBoxIndicator, option, self))
        colors, focus = self.palette(), self.hasFocus()
        ink = colors.color(QPalette.Active if self.isEnabled() else QPalette.Disabled, QPalette.WindowText)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(box, colors.color(QPalette.Window))
        width = tk.HAIR + focus
        p.setPen(QPen(colors.color(QPalette.Link if focus else QPalette.Mid), width))
        p.setBrush(colors.color(QPalette.Base))
        p.drawRoundedRect(box.adjusted(width / 2, width / 2, -width / 2, -width / 2), 3, 3)
        if self.isChecked():
            x, y, w, h = box.getRect()
            p.setPen(QPen(ink, 1.75, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline([QPointF(x + w * .27, y + h * .52), QPointF(x + w * .43, y + h * .69),
                            QPointF(x + w * .74, y + h * .33)])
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


def ease_in_out():
    """A strong ease-in-out (cubic-bezier(0.77, 0, 0.175, 1)), for what moves on screen: a pane scrolling to a place."""
    curve = QEasingCurve(QEasingCurve.BezierSpline)
    curve.addCubicBezierSegment(QPointF(0.77, 0), QPointF(0.175, 1), QPointF(1, 1))
    return curve


def glide(bar, value, motion, done=None):
    """Scroll to value in GLIDE_MS on the ease-in-out, so the eye follows where the view went; at once with motion off
    or for a step too small to see. A new glide takes over from where a running one is. done runs when it ends."""
    running = getattr(bar, "_glide", None)
    if running:
        running[0].stop()
        if running[1]:
            running[1]()
    bar._glide = None
    value = max(bar.minimum(), min(bar.maximum(), round(value)))
    if not motion or abs(value - bar.value()) < 4:
        bar.setValue(value)
        if done:
            done()
        return
    anim = QPropertyAnimation(bar, b"value", bar)
    anim.setDuration(GLIDE_MS)
    anim.setStartValue(bar.value())
    anim.setEndValue(value)
    anim.setEasingCurve(ease_in_out())
    bar._glide = (anim, done)

    def end():
        bar._glide = None
        if done:
            done()
    anim.finished.connect(end)
    anim.start()


def motion_of(widget):
    """Whether the window a widget is in moves things (MainWindow.motion: Windows' animation effects)."""
    return getattr(widget.window(), "motion", True)


class Segmented(QWidget):
    """A few choices side by side, one chosen: a track with a raised pill behind the chosen one, which slides to a new
    choice (SLIDE_MS, ease-out; at once with motion off). Mouse, or Left, Right, Home and End. It answers the few
    QComboBox calls the window uses (addItem, findData, currentData, setCurrentIndex, currentIndexChanged)."""
    currentIndexChanged = Signal(int)
    activated = Signal(int)            # a choice clicked or keyed, even the current one
    INSET = tk.TIGHT - tk.HAIR         # between the track's edge and the pill
    HEIGHT = tk.CONTROL_TEXT + 2 * tk.RELATED   # as tall as a button

    def __init__(self, name):
        super().__init__()
        self.setAccessibleName(name)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.items, self.index, self.hover = [], -1, -1
        self.muted = set()             # choices shown but not open just now (set_muted)
        self.colors = tk.THEMES["light"]
        self.pill = QRectF()
        self.slide = QVariantAnimation(self)
        self.slide.setDuration(SLIDE_MS)
        self.slide.setEasingCurve(ease_out())
        self.slide.valueChanged.connect(self._slid)

    def addItem(self, text, data=None):
        self.items.append((text, data))
        self.updateGeometry()
        if self.index < 0:
            self.setCurrentIndex(0)

    def count(self):
        return len(self.items)

    def itemText(self, i):
        return self.items[i][0]

    def findData(self, data):
        return next((i for i, (_, d) in enumerate(self.items) if d == data), -1)

    def currentIndex(self):
        return self.index

    def currentData(self):
        return self.items[self.index][1] if self.index >= 0 else None

    def setCurrentIndex(self, i):
        if not 0 <= i < len(self.items) or i == self.index:
            return
        first, self.index = self.index < 0, i
        target = self._rects()[i]
        self.slide.stop()
        if not first and self.isVisible() and motion_of(self):
            self.slide.setStartValue(QRectF(self.pill))
            self.slide.setEndValue(target)
            self.slide.start()
        else:
            self.pill = target
        self.setAccessibleDescription(self.items[i][0])
        self.update()
        self.currentIndexChanged.emit(i)

    def set_muted(self, indices, why=""):
        """Grey out these choices and keep them from being chosen; `why` becomes the tooltip."""
        self.muted = set(indices)
        self.setToolTip(why if self.muted else "")
        self.update()

    def set_colors(self, t):
        self.colors = t
        self.update()

    def _widths(self, pad):
        fm = self.fontMetrics()
        return [fm.horizontalAdvance(text) + 2 * pad for text, _ in self.items]

    def sizeHint(self):
        return QSize(len(self.items) * max(self._widths(tk.GROUP), default=0) + 2 * self.INSET, self.HEIGHT)

    def minimumSizeHint(self):
        return QSize(sum(self._widths(tk.RELATED)) + 2 * self.INSET, self.HEIGHT)

    def _rects(self):
        """Each choice's place, filling the track: equal widths when every name fits, else in proportion to them."""
        widths = self._widths(tk.GROUP)
        if len(widths) * max(widths, default=0) <= self.width() - 2 * self.INSET:
            widths = [1] * len(widths)
        scale = (self.width() - 2 * self.INSET) / max(1, sum(widths))
        out, x = [], float(self.INSET)
        for w in widths:
            out.append(QRectF(x, self.INSET, w * scale, self.height() - 2 * self.INSET))
            x += w * scale
        return out

    def _slid(self, rect):
        self.pill = rect
        self.update()

    def _at(self, pos):
        return next((i for i, r in enumerate(self._rects()) if r.contains(QPointF(pos))), -1)

    def paintEvent(self, e):
        t, p = self.colors, QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(t["divider"]), tk.HAIR))
        p.setBrush(QColor(t["window"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), tk.RADIUS_CONTROL, tk.RADIUS_CONTROL)
        if self.index >= 0:
            focus = self.hasFocus()
            p.setPen(QPen(QColor(t["accent"] if focus else t["divider"]), 2 if focus else tk.HAIR))
            p.setBrush(QColor(t["raised"]))
            radius = tk.RADIUS_CONTROL - self.INSET / 2
            p.drawRoundedRect(self.pill.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        font = QFont(self.font())
        for i, (rect, (text, _)) in enumerate(zip(self._rects(), self.items)):
            chosen = i == self.index
            font.setWeight(QFont.Weight(tk.WEIGHT_STRONG) if chosen else QFont.Normal)
            font.setStrikeOut(i in self.muted)          # muted: crossed out, so it reads as not open, not as idle
            p.setFont(font)
            p.setPen(QColor(t["disabled"] if not self.isEnabled() or i in self.muted else
                            t["text"] if chosen or i == self.hover else t["secondary"]))
            p.drawText(rect, Qt.AlignCenter, text)
        p.end()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.slide.stop()
        if self.index >= 0:
            self.pill = self._rects()[self.index]

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and (i := self._at(e.position())) >= 0 and i not in self.muted:
            self.setFocus(Qt.MouseFocusReason)
            self.setCurrentIndex(i)
            self.activated.emit(i)

    def mouseMoveEvent(self, e):
        i = self._at(e.position())
        self.setCursor(Qt.ForbiddenCursor if i in self.muted else Qt.PointingHandCursor)
        i = -1 if i in self.muted else i
        if i != self.hover:
            self.hover = i
            self.update()

    def leaveEvent(self, e):
        self.hover = -1
        self.update()

    def keyPressEvent(self, e):
        last = len(self.items) - 1
        target = {Qt.Key_Left: self.index - 1, Qt.Key_Right: self.index + 1, Qt.Key_Home: 0, Qt.Key_End: last}.get(e.key())
        if target is None:
            super().keyPressEvent(e)
        else:
            target = max(0, min(last, target))
            if target not in self.muted:
                self.setCurrentIndex(target)
                self.activated.emit(self.index)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.update()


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
        return True, "Drop to summarize this text", "It goes to the Text side. It is not stored."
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
        self.ocr = CheckBox("Read text in pictures (OCR)")
        self.ocr.setChecked(win.ocr_on)
        self.ocr.toggled.connect(lambda on: (win.set_ocr(on), self.refresh()))
        self.ocr_note = label("", "hint")
        self.ocr_note.setWordWrap(True)
        self.brief = CheckBox("Write summaries as an AI brief")
        self.brief.setChecked(win.brief_on)
        self.brief.toggled.connect(lambda on: (win.set_brief(on), self.refresh()))
        self.brief_note = label("", "hint")
        self.brief_note.setWordWrap(True)
        self.extracted = CheckBox("Show the extracted text beside the summary")
        self.extracted.setChecked(win.show_text)
        self.extracted.toggled.connect(win.set_show_text)
        extracted_note = label("The words SummarEase read, to check them against the original.", "hint")
        extracted_note.setWordWrap(True)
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
        grid.addWidget(label("Checking", "secondary"), 4, 0, Qt.AlignTop)
        check_box = QVBoxLayout()
        check_box.setSpacing(tk.TIGHT)
        check_box.addWidget(self.extracted)
        check_box.addWidget(extracted_note)
        grid.addLayout(check_box, 4, 1)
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
        has_model = brief.installed()       # a quick look: the full check runs in the model's own process
        self.brief.setEnabled(has_model)
        self.brief_note.setText(
            "No AI-brief model is installed, so summaries are shown as lines only." if not has_model else
            "A local model writes a brief in its own words from the document's lines, above them, as the words come. "
            "It reads each document once, in the background, and can occasionally rephrase inexactly. Off: the "
            "lines only, and no model in memory." if self.brief.isChecked()
            else "Off: summaries are shown as lines from the document only.")
        self._fit()

    def showEvent(self, e):
        super().showEvent(e)
        self._fit()

    def _fit(self):
        """Every note as tall as its lines at this width, and the dialog with them: left to itself, Qt shares the
        height out before the lines are wrapped and cuts the longest note off."""
        self.setMinimumHeight(0)
        self.layout().activate()
        for note in self.findChildren(QLabel):
            if note.wordWrap():
                note.setMinimumHeight(0)
                note.setMinimumHeight(note.heightForWidth(note.width()))
        self.layout().activate()
        self.resize(max(self.width(), self.minimumWidth()), self.layout().totalMinimumSize().height())


def ocr_installed():
    """Either engine: RapidOCR's models (photos, pasted pictures) or Tesseract (scanned PDFs, through the reader)."""
    return picture_ocr.available() or ocr.tessdata() is not None


def _ocr_boxes(record):
    """A photo's OCR lines that were kept, as [(x0, y0, x1, y1, text)] in shares of the picture: on its one page,
    they are where the text is (picture_ocr.read). Its words aren't in the picture itself, as a PDF's are."""
    out = []
    for layout in record.units[0].ocr_layout if record.units else []:
        for b in layout.get("blocks", []):
            for line in b.get("lines", []):
                if line.get("kept") and line.get("bbox"):
                    out.append((*line["bbox"], line["text"]))
    return out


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

    def __init__(self, accessible_name, chars=tk.READING_CHARS):
        super().__init__()
        self.setOpenLinks(False)
        self.setFrameShape(QFrame.NoFrame)
        self.setAccessibleName(accessible_name)
        font = QFont(tk.FONT)
        font.setPixelSize(tk.TEXT_READING)
        sample = "the quick brown fox jumps over the lazy dog "     # the width of ordinary text, per character
        self.base_column = self.column = round(QFontMetrics(font).horizontalAdvance(sample) / len(sample)
                                               * chars)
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


class PagesView(QAbstractScrollArea):
    """The Original card's pages, one under another on a grey well, fitted to the card's width. Only the pages in
    sight are decoded and scaled (a few kept), so a long document stays light. A mark shows where a line or a match is
    (it fades in, and the view glides to it). With no document, the well is a drop zone that opens a file when
    clicked (open_requested); while pages are drawn, a working indicator turns. moved: the person scrolled."""
    moved = Signal()
    open_requested = Signal()
    KEEP = 12       # scaled pages kept
    MARK_ALPHA = 70

    def __init__(self):
        super().__init__()
        self.setFrameShape(QFrame.NoFrame)
        self.setAccessibleName("Original pages")
        self.setFocusPolicy(Qt.StrongFocus)
        self.viewport().setMouseTracking(True)
        self.pages, self.cache, self.hit, self.message, self.busy = [], OrderedDict(), None, None, False
        self.colors = tk.THEMES["light"]
        self.width_, self.tops, self.quiet, self.over = 1, [], False, False
        self.mark_alpha = self.MARK_ALPHA
        self.fade = QVariantAnimation(self)
        self.fade.setDuration(MARK_MS)
        self.fade.setEasingCurve(ease_out())
        self.fade.valueChanged.connect(lambda a: (setattr(self, "mark_alpha", a), self.viewport().update()))
        self.spin = QVariantAnimation(self)
        self.spin.setStartValue(0.0)
        self.spin.setEndValue(360.0)
        self.spin.setDuration(SPIN_MS)
        self.spin.setLoopCount(-1)
        self.spin.valueChanged.connect(lambda _: self.viewport().update())
        self.verticalScrollBar().setSingleStep(48)
        self.verticalScrollBar().valueChanged.connect(self._scrolled)

    def set_colors(self, t):
        self.colors = t
        self.viewport().update()

    def clear(self, message=None, busy=False):
        """No pages: the drop zone (message None), a message, or a message with the working indicator (busy)."""
        self.pages, self.hit = [], None
        self.cache.clear()
        self._relayout()
        self.verticalScrollBar().setValue(0)
        self.set_message(message, busy)

    def set_message(self, message, busy=False):
        self.message, self.busy = message, busy
        if busy and motion_of(self):
            self.spin.start()
        else:
            self.spin.stop()
        self.viewport().setCursor(Qt.PointingHandCursor if self.idle() else Qt.ArrowCursor)
        self.viewport().update()

    def idle(self):
        return not self.pages and self.message is None

    def add_page(self, w, h, data):
        self.pages.append((w, h, data))
        if len(self.pages) == 1:
            self.set_message(None)
            self.viewport().setCursor(Qt.ArrowCursor)
        self._relayout()
        self.viewport().update()

    def _relayout(self):
        self.width_ = max(40, self.viewport().width() - 2 * tk.PAD)
        self.tops, y = [], tk.PAD
        for w, h, _ in self.pages:
            self.tops.append(y)
            y += round(self.width_ * h / w) + tk.GROUP
        bar = self.verticalScrollBar()
        bar.setRange(0, max(0, y - tk.GROUP + tk.PAD - self.viewport().height()))
        bar.setPageStep(self.viewport().height())

    def _height(self, i):
        w, h, _ = self.pages[i]
        return round(self.width_ * h / w)

    def position(self):
        """(page, share of its height) at the top of the view; (0, 0) with no pages."""
        top = self.verticalScrollBar().value()
        for i in range(len(self.pages) - 1, -1, -1):
            if self.tops[i] <= top + tk.PAD:
                return i + 1, max(0.0, min(1.0, (top - self.tops[i]) / max(1, self._height(i))))
        return (1, 0.0) if self.pages else (0, 0.0)

    def set_position(self, page, share=0.0, smooth=False):
        """Scroll so that share of page is at the top, without telling moved; smooth: glide there."""
        if not 1 <= page <= len(self.pages):
            return
        y = self.tops[page - 1] + share * self._height(page - 1) - (tk.PAD if share == 0 else 0)
        self._go(y, smooth)

    def _go(self, y, smooth):
        self.quiet = True
        glide(self.verticalScrollBar(), y, smooth and motion_of(self), done=lambda: setattr(self, "quiet", False))

    def mark(self, page, boxes):
        """Mark boxes [(x0, y0, x1, y1) as shares of the page] on page: the mark fades in, and the view glides to it
        if it isn't in sight."""
        self.hit = (page, boxes) if boxes and 1 <= page <= len(self.pages) else None
        if self.hit:
            h = self._height(page - 1)
            top = self.tops[page - 1] + min(b[1] for b in boxes) * h
            bottom = self.tops[page - 1] + max(b[3] for b in boxes) * h
            bar = self.verticalScrollBar()
            if top < bar.value() or bottom > bar.value() + self.viewport().height():
                self._go(top - self.viewport().height() / 3, True)
            self.fade.stop()
            if motion_of(self):
                self.fade.setStartValue(0)
                self.fade.setEndValue(self.MARK_ALPHA)
                self.fade.start()
            else:
                self.mark_alpha = self.MARK_ALPHA
        self.viewport().update()

    def _scaled(self, i):
        dpr = self.devicePixelRatioF()
        key = (i, self.width_, dpr)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        img = QImage.fromData(self.pages[i][2], "JPG")
        pix = QPixmap.fromImage(img.scaledToWidth(round(self.width_ * dpr), Qt.SmoothTransformation))
        pix.setDevicePixelRatio(dpr)
        self.cache[key] = pix
        while len(self.cache) > self.KEEP:
            self.cache.popitem(last=False)
        return pix

    def _zone(self):
        return QRectF(self.viewport().rect()).adjusted(tk.GROUP, tk.GROUP, -tk.GROUP, -tk.GROUP)

    def paintEvent(self, e):
        c = self.colors
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.viewport().rect(), QColor(c["base"]))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["window"]))
        p.drawRoundedRect(QRectF(self.viewport().rect()), tk.RADIUS_CONTROL, tk.RADIUS_CONTROL)      # the well
        if not self.pages:
            self._paint_empty(p, c)
            p.end()
            return
        top, bottom = self.verticalScrollBar().value(), self.verticalScrollBar().value() + self.viewport().height()
        for i in range(len(self.pages)):
            y, h = self.tops[i], self._height(i)
            if y + h < top or y > bottom:
                continue
            rect = QRect(tk.PAD, y - top, self.width_, h)
            p.drawPixmap(rect.topLeft(), self._scaled(i))
            p.setPen(QPen(QColor(c["divider"]), tk.HAIR))
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(rect).adjusted(-0.5, -0.5, 0.5, 0.5))
            if self.hit and self.hit[0] == i + 1:
                path = QPainterPath()
                for x0, y0, x1, y1 in self.hit[1]:
                    path.addRoundedRect(QRectF(rect.x() + x0 * self.width_ - 2, rect.y() + y0 * h - 1,
                                               (x1 - x0) * self.width_ + 4, (y1 - y0) * h + 2), 2, 2)
                mark = QColor(c["accent"])
                mark.setAlpha(int(self.mark_alpha))
                p.fillPath(path.simplified(), mark)
        p.end()

    def _paint_empty(self, p, c):
        zone = self._zone()
        if self.idle():         # the drop zone: dashed, and a shade darker under the pointer
            pen = QPen(QColor(c["text"] if self.over else c["control"]), tk.HAIR, Qt.DashLine)
            pen.setDashPattern([4, 4])
            p.setPen(pen)
            p.setBrush(QColor(c["hover"]) if self.over else Qt.NoBrush)
            p.drawRoundedRect(zone, tk.RADIUS_PANEL, tk.RADIUS_PANEL)
            title, detail = "Drop a file here, or click to choose one", f"{FORMATS} · Ctrl+O\nIt is only read, never changed."
        else:
            title, detail = "", self.message
        middle = zone.center().y()
        if self.busy:
            spinner = QRectF(zone.center().x() - 10, middle - 34, 20, 20)
            pen = QPen(QColor(c["secondary"]), 2.5, Qt.SolidLine, Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawArc(spinner, int(-self.spin.currentValue() * 16) if self.spin.state() else 0, 270 * 16)
        if title:
            font = QFont(tk.FONT)
            font.setPixelSize(tk.TEXT_HEADING)
            font.setWeight(QFont.Weight(tk.WEIGHT_STRONG))
            p.setFont(font)
            p.setPen(QColor(c["text"]))
            p.drawText(QRectF(zone.left() + tk.GROUP, middle - tk.PAD * 2, zone.width() - 2 * tk.GROUP, tk.PAD * 2 - tk.RELATED),
                       Qt.AlignHCenter | Qt.AlignBottom | Qt.TextWordWrap, title)
        font = QFont(tk.FONT)
        font.setPixelSize(tk.TEXT_SECONDARY)
        p.setFont(font)
        p.setPen(QColor(c["secondary"]))
        p.drawText(QRectF(zone.left() + tk.GROUP, middle, zone.width() - 2 * tk.GROUP, zone.bottom() - middle),
                   Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, detail or "")

    def viewportEvent(self, e):
        kind = e.type()
        if kind in (QEvent.Enter, QEvent.Leave, QEvent.MouseMove) and self.idle():
            over = kind != QEvent.Leave and self._zone().contains(QPointF(e.position())) if kind == QEvent.MouseMove \
                else kind == QEvent.Enter
            if over != self.over:
                self.over = over
                self.viewport().update()
        elif kind == QEvent.MouseButtonRelease and self.idle() and e.button() == Qt.LeftButton:
            self.open_requested.emit()
            return True
        return super().viewportEvent(e)

    def resizeEvent(self, e):
        page, share = self.position()
        super().resizeEvent(e)
        self._relayout()
        if page:
            self.set_position(page, share)

    def _scrolled(self):
        self.viewport().update()
        if not self.quiet:
            self.moved.emit()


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

    def setText(self, text):
        self.set_full(text)

    def _elide(self):
        super().setText(self.fontMetrics().elidedText(self.full, Qt.ElideMiddle, self.width()))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()


HEADER_HEIGHT = tk.PAD * 2 + tk.RELATED          # every card's header: its title, its status, its actions


def card(title, body, status=None, right=(), rows=(), inset=0):
    """One of the window's three areas, in its own box: a header (the title, a short status beside it, actions at the
    right) of the same height in every card, a hairline, optional rows of controls, then the body. inset: space around
    the body inside the box (the pages' well)."""
    frame = QFrame()
    frame.setObjectName("card")
    box = QVBoxLayout(frame)
    box.setContentsMargins(tk.HAIR, 0, tk.HAIR, tk.HAIR)
    box.setSpacing(0)
    head = QWidget()
    head.setObjectName("cardhead")
    head.setFixedHeight(HEADER_HEIGHT)
    top = QHBoxLayout(head)
    top.setContentsMargins(tk.PAD - tk.HAIR, 0, tk.GROUP - tk.HAIR, 0)
    top.setSpacing(tk.RELATED)
    name = label(title, "cardtitle")
    top.addWidget(name)
    if status is not None:
        status.setObjectName("cardstatus")
        top.addSpacing(tk.TIGHT)
        top.addWidget(status, 1)
    else:
        top.addStretch(1)
    for w in right:
        top.addWidget(w)
    rule = QFrame()
    rule.setObjectName("rule")
    rule.setFixedHeight(tk.HAIR)
    box.addWidget(head)
    box.addWidget(rule)
    if rows:
        controls = QVBoxLayout()
        controls.setContentsMargins(tk.PAD - tk.HAIR, tk.GROUP, tk.PAD - tk.HAIR, 0)
        controls.setSpacing(tk.RELATED)
        for row in rows:
            (controls.addLayout if isinstance(row, (QHBoxLayout, QVBoxLayout)) else controls.addWidget)(row)
        box.addLayout(controls)
        box.addSpacing(tk.GROUP)                    # the controls end as the header does: space, then a hairline
        under = QFrame()
        under.setObjectName("rule")
        under.setFixedHeight(tk.HAIR)
        box.addWidget(under)
    if inset:
        holder = QWidget()
        holder.setObjectName("cardbody")
        wrap = QVBoxLayout(holder)
        wrap.setContentsMargins(inset, inset, inset, inset)
        wrap.addWidget(body)
        body = holder
    box.addWidget(body, 1)
    frame.title = name
    return frame


class MainWindow(QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings if settings is not None else app_settings()
        choice = self.settings.value("theme", "system")
        self.theme_choice = choice if choice in THEME_NAMES else "system"
        self.ocr_on = self.settings.value("ocr", True, type=bool)
        self.brief_on = self.settings.value("brief", True, type=bool)
        self.show_text = self.settings.value("extracted", False, type=bool)   # the Extracted text box: for checking
        style = self.settings.value("brief_style", "casual")
        self.brief_style = style if style in present.STYLE_NAMES else "casual"   # casual, or exam: the document's wording
        self.brief_copied = False
        self.brief_written = None       # the style of the brief shown (Summarize may be pressed for another)
        if not self.ocr_on:
            os.environ[ocr.SWITCH_ENV] = "off"      # the workers inherit it: pictures are listed as not read
        self.motion = animations_enabled()
        self.setWindowTitle("SummarEase")
        self.setWindowIcon(QIcon(str(ICON)))
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(tk.WINDOW[0], screen.width() - tk.PAD * 2), min(tk.WINDOW[1], screen.height() - tk.PAD * 2))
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
        # the AI brief (brief.py): its model's process, and where this document's brief has got to
        self.engine = brief.Engine()
        self.doc_id = 0                                             # one per document shown
        self.brief_lines = None                                     # the lines it is written from, once known
        self.brief_sent = None                                      # the document the engine was given to read
        self.brief_ready = None                                     # the document the engine has read
        self.brief_rid = None                                       # the brief being written
        self.brief_open = False                                     # its lines shown under it
        self.brief_problem = ""                                     # why the last brief wasn't written
        self.brief_dirty = False                                    # new words to show
        self.brief_started = 0.0
        self.brief_shown = 0                                        # characters of the brief revealed so far
        self.brief_cursor = None                                    # where the next ones go (render_summary)
        self.shown_status = ""
        self.reveal_last, self.reveal_carry = 0.0, 0.0
        # the original (original.py): its pages, their words, and where each unit of the text is on them
        self.page_job = None
        self.pages = {}                                             # {page: index(words)}
        self.unit_pos = {}                                          # {unit: (page, share of its height)}
        self.page_units = False                                     # the text's units are the original's pages
        self.ocr_boxes = []                                         # a photo's OCR lines: [(x0, y0, x1, y1, text)]
        self.page_words = {}                                        # {page: its words, as original.render sends them}
        self.page_office = False                                    # the pages were drawn by Office
        self.reading_original = None
        self.syncing = False
        self._synced = None                                         # the place the panes were last lined up at
        self._unit_marks = None

        # what is summarized: the open file (Document) or the Text tab's text, as the Original card shows
        self.source_kind = None                                     # "file" | "text" | None
        self.file_input = None                                      # the open file's (blocks, source, name, status)
        self.text_loaded = None                                     # the text the source was made from
        self.pages_status = ""                                      # the Original card's status for the file
        self.quiet_switch = False
        # Visual explanations (figures.py): the open file's charts, read on request in a worker, kept for this
        # session only; a result for another file (another session) is dropped
        self.show_figures = False
        self.fig_job, self.figs, self.fig_file, self.fig_rev = None, [], None, None
        self.fig_session, self.fig_problem = 0, ""

        # top bar: the app, what is open, and the few things that are not about one card
        self.doc_label = ElidedLabel("docname")
        self.open_button = QPushButton("Open file…")
        self.open_button.setToolTip(f"Open a {FORMATS} file (Ctrl+O). It is only read, never changed.")
        self.open_button.clicked.connect(self.choose_file)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setToolTip("Stop the work in progress (Esc). What is shown stays.")
        self.cancel_button.clicked.connect(self.cancel_work)
        self.cancel_button.hide()
        self.settings_button = QPushButton("Settings")
        self.settings_button.setToolTip("Appearance, text size, OCR and the AI brief (Ctrl+,)")
        self.settings_button.clicked.connect(self.show_settings)
        self.help_button = QPushButton("Help")
        self.help_button.clicked.connect(self.show_help)
        self.figures_button = QPushButton("Figures")
        self.figures_button.setToolTip("Visual explanations: the open PowerPoint file's charts, read as data, with "
                                       "takeaways and exam notes you can check")
        self.figures_button.setCheckable(True)
        self.figures_button.toggled.connect(self.set_show_figures)
        for b in (self.figures_button, self.settings_button, self.help_button):
            b.setObjectName("quiet")
        header = QHBoxLayout()
        header.setSpacing(tk.RELATED)
        self.brand = label("SummarEase", "brand")
        header.addWidget(self.brand)
        header.addSpacing(tk.GROUP)
        header.addWidget(self.doc_label, 1)
        header.addSpacing(tk.GROUP)
        header.addWidget(self.cancel_button)
        header.addWidget(self.open_button)
        header.addWidget(self.figures_button)
        header.addWidget(self.settings_button)
        header.addWidget(self.help_button)

        # Original card: the document's pages, or text typed or pasted
        self.original_status = ElidedLabel("cardstatus")
        self.input_switch = Segmented("What to summarize")
        self.input_switch.addItem("Document", "document")
        self.input_switch.addItem("Text", "text")
        self.input_switch.setToolTip("Summarize the open document, or text you type or paste")
        self.input_switch.currentIndexChanged.connect(self._switch_input)
        self.original_view = PagesView()
        self.original_view.moved.connect(self._original_moved)
        self.original_view.open_requested.connect(self.choose_file)
        self.editor = QPlainTextEdit()
        self.editor.setObjectName("editor")
        self.editor.setAccessibleName("Text to summarize")
        self.editor.setPlaceholderText(TEXT_HINT)
        self.editor.setFrameShape(QFrame.NoFrame)
        self.editor.setAcceptDrops(False)           # a drop anywhere is the window's: it decides
        self.editor.setTabChangesFocus(True)        # Tab moves on, as everywhere else in the window
        self.editor.document().setDocumentMargin(tk.GROUP)
        self.text_timer = QTimer(self, singleShot=True, interval=TEXT_MS)
        self.text_timer.timeout.connect(self._text_settled)
        self.editor.textChanged.connect(self._text_changed)
        self.paste_button = QPushButton("Paste")
        self.paste_button.setToolTip("Paste text from the clipboard (Ctrl+V). A copied picture or file is opened as a "
                                     "document. Nothing pasted is stored.")
        self.paste_button.clicked.connect(lambda: self.paste())
        self.text_copy = QPushButton("Copy")
        self.text_copy.setAccessibleName("Copy the text")
        self.text_copy.clicked.connect(self.copy_text)
        self.text_clear = QPushButton("Clear")
        self.text_clear.setAccessibleName("Clear the text")
        self.text_clear.setObjectName("quiet")
        self.text_clear.clicked.connect(self.clear_text)
        self.text_count = label("", "hint")
        text_tools = QHBoxLayout()
        text_tools.setContentsMargins(tk.GROUP - tk.RELATED, tk.RELATED, tk.GROUP - tk.RELATED, tk.GROUP - tk.RELATED)
        text_tools.setSpacing(tk.RELATED)
        for w in (self.paste_button, self.text_copy, self.text_clear):
            text_tools.addWidget(w)
        text_tools.addStretch()
        text_tools.addWidget(self.text_count)
        text_page = QWidget()
        text_page.setObjectName("cardbody")
        text_box = QVBoxLayout(text_page)
        text_box.setContentsMargins(0, 0, 0, 0)
        text_box.setSpacing(0)
        text_box.addWidget(self.editor, 1)
        text_box.addLayout(text_tools)
        self.input_stack = QStackedWidget()
        self.input_stack.addWidget(self.original_view)
        self.input_stack.addWidget(text_page)
        self.original_pane = card("Original", self.input_stack, self.original_status, right=[self.input_switch],
                                  inset=tk.RELATED)

        # Extracted text card: the words read from the original (for checking; record C5)
        self.source_status = ElidedLabel("cardstatus")
        self.source_view = ReadingView("Extracted text")
        self.source_view.anchorClicked.connect(lambda url: self.follow(url, "source"))
        self.source_view.verticalScrollBar().valueChanged.connect(self._source_moved)
        self.source_viewport = self.source_view.viewport()      # kept: at exit, events outlive the view
        self.source_viewport.installEventFilter(self)       # a click there shows the place in the original
        self.match_timer = QTimer(self, singleShot=True, interval=MATCH_MS)
        self.match_timer.timeout.connect(self.show_in_original)
        self.find_field = QLineEdit()
        self.find_field.setPlaceholderText("Find in the text")
        self.find_field.setAccessibleName("Find in the extracted text")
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
        self.source_pane = card("Extracted text", self.source_view, self.source_status,
                                right=[self.source_copy, self.source_export], rows=[find_row])

        # Summary card: choose a level, read what it gives, Summarize; then the summary
        self.level = Segmented("Detail level")
        for key in LEVELS:
            self.level.addItem(LEVEL_NAMES[key], key)
        self.level.setCurrentIndex(LEVELS.index(DEFAULT_LEVEL))
        self.level.currentIndexChanged.connect(self.refresh_summary_controls)
        self.summary_status = ElidedLabel("cardstatus")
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
        self.hint.setWordWrap(True)
        self.notice = label("", "notice")
        self.notice.setWordWrap(True)
        self.summary_view = ReadingView("Summary", tk.SUMMARY_CHARS)
        self.summary_view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)   # its lines always wrap: one only flashed
        self.summary_view.anchorClicked.connect(lambda url: self.follow(url, "summary"))
        self.notice.hide()                  # shown only when it has something to say (say)
        # how the AI brief is written, beside the level's meaning: there whenever a brief can be written
        self.style_label = label("Style", "hint")
        self.style_switch = Segmented("AI brief style")
        for key, name in present.STYLE_NAMES.items():
            self.style_switch.addItem(name, key)
        self.style_switch.setCurrentIndex(self.style_switch.findData(self.brief_style))
        self.style_switch.setToolTip("Casual: an AI brief, in its own plain words. Exam: every point of the "
                                     "document for revision, shortened by AI close to the document's wording "
                                     "(Detailed level only).")
        self.style_switch.currentIndexChanged.connect(lambda: self.set_brief_style(self.style_switch.currentData()))
        meaning = QHBoxLayout()
        meaning.setSpacing(tk.RELATED)
        meaning.addWidget(self.hint, 1)
        meaning.addWidget(self.summarize_button)
        meaning.addSpacing(tk.GROUP)
        meaning.addWidget(self.style_label)
        meaning.addWidget(self.style_switch)
        self.summary_pane = card("Summary", self.summary_view, self.summary_status,
                                 right=[self.copy_button, self.export_button], rows=[self.level, meaning, self.notice])

        # Visual explanations card: the open file's charts, on request
        self.figures_status = ElidedLabel("cardstatus")
        self.figures_view = ReadingView(FIGURES, tk.SUMMARY_CHARS)
        self.figures_view.anchorClicked.connect(self.follow_figure)
        self.figures_close = QPushButton("Close")
        self.figures_close.setObjectName("quiet")
        self.figures_close.setAccessibleName("Close the visual explanations")
        self.figures_close.clicked.connect(lambda: self.figures_button.setChecked(False))
        self.figures_pane = card(FIGURES, self.figures_view, self.figures_status, right=[self.figures_close])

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
        self.focus_order = (self.cancel_button, self.open_button, self.figures_button, self.settings_button,
                 self.help_button,
                 self.input_switch, self.original_view, self.editor, self.paste_button, self.text_copy,
                 self.text_clear, self.source_copy, self.source_export, self.find_field, self.find_prev,
                 self.find_after, self.back_button, self.source_view, self.copy_button, self.export_button,
                 self.level, self.summarize_button, self.style_switch, self.summary_view, self.figures_close,
                 self.figures_view)    # the screen's order
        self._tab_order()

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
        self.reveal_timer = QTimer(self, interval=REVEAL_MS, timerType=Qt.PreciseTimer)
        self.reveal_timer.timeout.connect(self._reveal)
        self.timer.timeout.connect(self._poll)
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda *_: self.apply_theme())
        self.apply_theme()
        zoom = self.settings.value("zoom", 1.0, type=float)
        if zoom != 1.0:
            self._apply_zoom(zoom)
        self._show_style()
        self.refresh_summary_controls()

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_shown", False):      # the first focus on the work, not a ring around the first button
            self._shown = True
            QTimer.singleShot(0, self.original_view.setFocus)

    # -- layout and theme -----------------------------------------------------------------------------------------
    def _layout_panes(self, force=False):
        """The three cards side by side, the Summary widest, or as tabs on a narrow window (the tabs name them)."""
        cards = 2 + self.show_text + self.show_figures
        narrow = self.width() < cards * tk.CARD_ROOM
        if narrow == self.narrow and not force:
            return
        self.narrow = narrow
        panes = ((self.original_pane, "Original"), (self.source_pane, "Extracted text"), (self.summary_pane, "Summary"),
                 (self.figures_pane, "Figures"))
        for p, _ in panes:
            p.title.setVisible(not narrow)
        self.brand.setVisible(not narrow)       # the title bar names the app; the buttons need the room
        on = {self.source_pane: self.show_text, self.figures_pane: self.show_figures}
        shown = [(p, name) for p, name in panes if on.get(p, True)]
        current = self.tabs.currentWidget()
        self.tabs.clear()
        if narrow:
            for p, name in shown:
                self.tabs.addTab(p, name)
            if current is not None:
                self.tabs.setCurrentWidget(current)
            self.stack.setCurrentWidget(self.tabs)
        else:
            for p, _ in panes:
                self.splitter.addWidget(p)
            self.source_pane.setVisible(self.show_text)
            self.figures_pane.setVisible(self.show_figures)
            self.original_pane.show()
            self.summary_pane.show()
            shares = tk.THREE_SHARES if self.show_text else (tk.TWO_SHARES[0], 0, tk.TWO_SHARES[1])
            shares = (*shares, shares[2]) if self.show_figures else (*shares, 0)    # beside the Summary, as wide
            shares = [s / sum(shares) for s in shares]
            # once the splitter has its new width: sized now, the shares would be squeezed by the old one
            QTimer.singleShot(0, lambda: self.splitter.setSizes([int(self.splitter.width() * s) for s in shares]))
            self.stack.setCurrentWidget(self.splitter)
        self._tab_order()

    def _tab_order(self):
        """Tab follows the screen. Set again after the cards move: moving them resets Qt's order."""
        order = getattr(self, "focus_order", ())
        for a, b in zip(order, order[1:]):
            QWidget.setTabOrder(a, b)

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
        for w in (self.original_view, self.input_switch, self.level, self.style_switch):
            w.set_colors(t)
        self.render_source(keep_scroll=True)
        self.render_summary(keep_scroll=True)
        self.render_figures(keep_scroll=True)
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
        """The AI brief, from Settings. Off: its model's process ends (its memory is freed) and a brief shown goes.
        On: the model starts reading the document shown, for the next Summarize."""
        self.brief_on = on
        self.settings.setValue("brief", on)
        self._show_style()
        self.brief_problem = ""
        if on:
            self._prepare_brief()
        else:
            self.engine.close()
            self.brief_sent = self.brief_ready = self.brief_rid = None
            if self.summary:
                self.summary.brief_text = ""
        self.render_summary(keep_scroll=True)
        self.refresh_summary_controls()

    def set_show_text(self, on):
        """Show or hide the Extracted text box, from Settings: applied now and kept."""
        self.show_text = on
        self.settings.setValue("extracted", on)
        self._layout_panes(force=True)

    def _show_style(self):
        """The Casual/Exam switch, only where a brief can be written (it is on and a model is installed)."""
        on = self.brief_on and brief.installed()
        self.style_label.setVisible(on)
        self.style_switch.setVisible(on)

    def _prepare_brief(self):
        """Give the engine this document to read, in the background, if the brief is on and not yet given. Exam needs
        no reading: it is written from the summary's own lines."""
        if self.brief_on and self.brief_style != "exam" and self.source is not None and brief.installed() and \
                (self.engine.proc is None or self.brief_sent != self.doc_id):
            self.engine.prepare(self.doc_id, self.source)
            self.brief_sent, self.brief_ready = self.doc_id, None
            self.timer.start()

    def show_settings(self):
        open_dialog(SettingsDialog(self), self.motion)

    def _placeholder(self, text):
        t = tk.THEMES[self.theme]
        return (f'<body style="font-family:\'{tk.FONT}\'; font-size:{tk.TEXT_READING}px;">'
                f'<p style="color:{t["secondary"]};">{text}</p></body>')

    def render_source(self, keep_scroll=False):
        html = to_html(self.blocks, tk.THEMES[self.theme], self.details["source"]) if self.blocks \
            else self._placeholder(EMPTY_SOURCE)
        self.syncing = True                 # a new rendering is not the person scrolling
        self.source_view.set_html(html, keep_scroll)
        self.syncing = False
        self._anchors = self._unit_marks = None

    def brief_status(self):
        """What to say in the summary while its brief is on its way: "" when it isn't."""
        if self.brief_rid is None:
            return ""
        if self.summary and self.summary.brief_text:
            return "Writing…"
        return ("Writing the AI brief…" if self.brief_ready == self.doc_id
                else "The AI is still reading the document; the brief follows.")

    def _streaming(self):
        """A brief is being written, or its words are still being revealed."""
        s = self.summary
        return bool(s) and (self.brief_rid is not None or self.brief_shown < len(s.brief_text))

    def render_summary(self, keep_scroll=False):
        """The whole summary pane. While a brief comes in, it shows the words revealed so far, then an invisible mark
        where _reveal adds the next ones in place, so the pane isn't rebuilt for every word."""
        self.brief_dirty = False
        self.brief_cursor, self.shown_status = None, self.brief_status()
        s = self.summary
        if s:
            self.brief_shown = min(self.brief_shown, len(s.brief_text))
            streaming = self._streaming() and self.brief_shown
            if streaming:
                s = replace(s, brief_text=s.brief_text[:self.brief_shown] + BRIEF_MARK)
            html = present.to_html(s, tk.THEMES[self.theme], self.details["summary"], self.brief_open,
                                   self.shown_status, self.brief_written, self.brief_copied)
        else:
            streaming, html = False, self._placeholder(SUMMARIZING if self.source else EMPTY_SUMMARY)
        self.summary_view.set_html(html, keep_scroll)
        if streaming:
            c = self.summary_view.document().find(BRIEF_MARK)
            if not c.isNull():
                c.setPosition(c.selectionStart())
                self.brief_cursor = c

    def _reveal(self):
        """One frame of the brief appearing: the words shown ease toward the words written (REVEAL_LAG), so they
        flow at the model's own pace, without its bursts or the pieces words are made of, and never stall."""
        s, now = self.summary, time.monotonic()
        dt, self.reveal_last = now - self.reveal_last, now
        backlog = len(s.brief_text) - self.brief_shown if s else 0
        if backlog <= 0:
            self.reveal_timer.stop()
            if s and self.brief_rid is None and self.brief_cursor:   # all shown: the finished pane, without the mark
                self.render_summary(keep_scroll=True)
            return
        lag = REVEAL_LAG if self.brief_rid is not None else REVEAL_LAG / 3     # written: catch up briskly
        self.reveal_carry += dt * max(REVEAL_FLOOR, backlog / lag)
        n = min(backlog, int(self.reveal_carry))
        if not n:
            return
        self.reveal_carry -= n
        text = s.brief_text[self.brief_shown:self.brief_shown + n]
        self.brief_shown += n
        if self.brief_written == "exam" and "\n" in text:
            # an Exam line is a bullet or a heading: a new one is drawn whole, never typed into the line before it
            end = s.brief_text.find("\n", self.brief_shown)
            self.brief_shown = len(s.brief_text) if end < 0 else end
            self.render_summary(keep_scroll=True)
            return
        if self.brief_cursor is None or self.brief_status() != self.shown_status:
            self.render_summary(keep_scroll=True)
            return
        c = self.brief_cursor
        for i, part in enumerate(text.split("\n")):
            if i and c.positionInBlock():       # a new paragraph; blank lines between them aren't shown
                c.insertBlock()
            if part:
                c.insertText(part)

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
        self._start_read(Job(read, str(path)), path.name, ("file", str(path)))

    def _start_read(self, job, name, original):
        """original: where the Original card's pages come from once the text is read: ("file", path) or ("bytes",
        data). The card shows the document side at once, working until the pages come."""
        if self.read_job:
            self.read_job.cancel()
        self.read_job, self.reading, self.reading_original = job, name, original
        self.show_input("document")
        if not self.original_view.pages:
            self.original_view.clear("Reading the file…", busy=True)
        self.source_status.setText("Reading…")
        self.refresh_buttons()
        self.timer.start()

    def paste(self):
        """Ctrl+V (outside a text box) and the Paste button: copied text goes into the Text tab, at its cursor; a
        copied file or picture is opened as a document (take). Nothing pasted is stored."""
        mime = QGuiApplication.clipboard().mimeData()
        has_file = mime.hasUrls() and any(u.isLocalFile() for u in mime.urls())
        if not has_file and mime.hasText() and mime.text().strip():
            self.show_input("text")
            self.editor.setFocus()
            self.editor.insertPlainText(mime.text())
            self._text_settled()            # now, not after a pause
        else:
            self.take(mime)

    def take(self, mime, dropped=False):
        """A file opens (the first, if several); text goes into the Text tab; a picture is read by OCR. Copied text
        wins over a picture: word processors put a picture of the selection on the clipboard too."""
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
        data = bytes(buf.data())
        self._start_read(Job(read_image, data), PASTED_PICTURE, ("bytes", data))
        log.info("pasted picture: %d x %d", image.width(), image.height())

    def paste_text(self, text=None):
        """Text (the clipboard's, unless given) replaces the Text tab's and becomes what is summarized. It is kept in
        memory only, never written anywhere."""
        text = QGuiApplication.clipboard().text() if text is None else text
        if not text.strip():
            self.source_status.setText("The clipboard has no text to paste.")
            return
        if self.read_job:
            self.read_job.cancel()
            self.read_job = None
        self.show_input("text")
        self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        self.editor.blockSignals(False)
        self._text_changed()
        self._text_settled()

    # -- Document or Text -----------------------------------------------------------------------------------------
    def show_input(self, mode):
        """Turn the Original card to the document or the text, without changing what is summarized."""
        i = self.input_switch.findData(mode)
        if i != self.input_switch.currentIndex():
            self.quiet_switch = True
            self.input_switch.setCurrentIndex(i)
            self.quiet_switch = False

    def _switch_input(self, i):
        """The card shows the other side (a short crossfade). Chosen by the person, it is also what is summarized:
        the open file, or the text; the other panes follow."""
        self.input_stack.setCurrentIndex(i)
        if self.motion:
            fade_in(self.input_stack.currentWidget(), SWITCH_MS)
        self._refresh_original_status()
        if self.quiet_switch:
            return
        if self.input_switch.currentData() == "text":
            self.text_timer.stop()
            self._load_text()
            self.editor.setFocus()
        elif self.source_kind != "file":
            if self.file_input:
                self.set_source(*self.file_input)
            else:
                self._clear_source()

    def _text_changed(self):
        n = len(self.editor.toPlainText().split())
        self.text_count.setText(f"{n} word{'s' * (n != 1)}" if n else "")
        self.text_copy.setEnabled(bool(n))
        self.text_clear.setEnabled(bool(self.editor.toPlainText()))
        self.text_timer.start()

    def _text_settled(self):
        """Typing paused (or text was pasted): the text becomes what is summarized, if the Text side is shown."""
        self.text_timer.stop()
        if self._text_side():
            self._load_text()

    def _text_side(self):
        return self.input_switch.currentData() == "text"

    def _load_text(self):
        text = self.editor.toPlainText()
        if self.source_kind == "text" and text == self.text_loaded:
            return
        if not text.strip():
            self._clear_source()
            return
        blocks = from_text(text)
        self.text_loaded = text
        self.set_source(blocks, source_from_text(blocks), PASTED_TEXT,
                        f"{len(blocks)} paragraph{'s' * (len(blocks) != 1)}", kind="text")
        log.info("text shown: %d words", len(text.split()))

    def _clear_source(self):
        """Nothing to summarize (the Text side is empty, or no file is open on the Document side)."""
        self.set_source([], None, None, "", kind=None)

    def copy_text(self):
        cursor = self.editor.textCursor()
        QGuiApplication.clipboard().setText(cursor.selectedText().replace("\u2029", "\n") if cursor.hasSelection()
                                            else self.editor.toPlainText())
        self.text_count.setText("Copied.")

    def clear_text(self):
        self.editor.clear()
        self.editor.setFocus()
        self._text_settled()

    def _refresh_original_status(self):
        self.original_status.setText("Not stored" if self._text_side() else self.pages_status)

    def set_source(self, blocks, source, name, status, original=None, sha256=None, record=None, kind="file"):
        """What is summarized changes: the extracted text shows it, a file's pages start to be drawn in the Original
        card (original: as in _start_read; None keeps the pages there), the AI starts reading it, and the summary of
        the last one goes (it is not this one's). kind: "file", "text", or None for nothing."""
        if self.sum_job:
            self.sum_job.cancel()
            self.sum_job = None
        self.engine.cancel()
        self.doc_id += 1
        self.brief_lines = self.brief_rid = None
        self.brief_open, self.brief_problem = False, ""
        self.blocks, self.source, self.name, self.source_kind = blocks, source, name, kind
        self.summary, self.summary_state = None, "idle"
        self.details = {"source": False, "summary": False}
        if kind == "file":
            self.file_input = (blocks, source, name, status)
        if original is not None:
            self._start_original(original, sha256, record)
            self._figure_file(original, sha256)
        self._prepare_brief()
        self.doc_label.set_full(name or "")
        self.setWindowTitle(f"{name} - SummarEase" if name else "SummarEase")
        self.source_info = status
        self.source_status.setText(status)
        self.back_button.hide()
        self.render_source()
        self.render_summary()
        self.refresh_summary_controls()
        if self.motion and blocks:
            fade_in(self.source_view, CONTENT_MS)
        self._auto_summary()

    def _matching(self):
        """The extracted text is the open file's, whose pages the Original card holds: places can be matched."""
        return self.source_kind == "file" and bool(self.pages)

    # -- the original ---------------------------------------------------------------------------------------------
    def _start_original(self, original, sha256, record):
        """Draw the new document's pages in a worker (Word, PowerPoint and ODT through Office)."""
        if self.page_job:
            self.page_job.cancel()
            self.page_job = None
        self.pages, self.page_words, self.unit_pos, self._unit_marks, self._synced = {}, {}, {}, None, None
        self.page_units = bool(record) and record.unit in ("page", "slide")
        self.ocr_boxes = _ocr_boxes(record) if record and record.format == "photo" else []
        kind, value = original
        office = kind == "file" and Path(value).suffix.lower() in OFFICE
        self.original_view.clear("Asking Microsoft Office to draw the pages…" if office else "Drawing the pages…",
                                 busy=True)
        self.pages_status = ""
        self._refresh_original_status()
        self.page_job = (Job(render_file, value, sha256, time_limit=ORIGINAL_LIMIT) if kind == "file"
                         else Job(render_bytes, value, time_limit=ORIGINAL_LIMIT))
        self.page_office = office
        self.timer.start()

    def _page_arrived(self, msg):
        _, n, w, h, data, words = msg
        if n == 1 and self.ocr_boxes:       # a photo: its OCR lines are where its text is
            words = words + self.ocr_boxes
        self.pages[n] = index(words)
        self.page_words[n] = words
        self.original_view.add_page(w, h, data)
        if n == 1 and self.motion:
            fade_in(self.original_view, CONTENT_MS)
        self.pages_status = f"{n} page{'s' * (n != 1)}…"
        self._refresh_original_status()

    def _pages_done(self, outcome):
        state, value = outcome
        if state == "ok":
            by = " · drawn by Microsoft Office from a temporary copy" if self.page_office else ""
            self.pages_status = f"{value} page{'s' * (value != 1)}{by}"
            self._map_units()
            log.info("original drawn: %d pages", value)
        else:
            self.pages_status = ""
            self.original_view.set_message(f"The pages can't be shown: {value}. The extracted text is beside it.")
            log.info("original not drawn: %s", value)
        self._refresh_original_status()

    def _map_units(self):
        """Where each unit of the extracted text starts on the original: a page that is the unit itself (PDF pages,
        slides, a photo), or where the unit's first words are found (Word and ODT blocks)."""
        if self.page_units:
            self.unit_pos = {n: (n, 0.0) for n in self.pages}
            return
        first, near = {}, 1
        for b in self.blocks:
            if b.unit is not None and b.unit not in first and b.kind not in ("label", "note", "gap", "gaps") and b.words():
                first[b.unit] = b.text
        for unit in sorted(first):
            hit = locate(self.pages, first[unit][:160], near)
            if hit:
                near = hit[0]
                self.unit_pos[unit] = (near, min(self.page_words[near][i][1] for i in hit[1]))

    def unit_at(self, position):
        """The unit of the extracted text at a position in it: the last unit anchor at or before it."""
        if self._unit_marks is None:
            self._unit_marks = sorted((p, int(n[1:])) for n, p in self.anchors().items()
                                      if n.startswith("u") and n[1:].isdigit())
        unit = None
        for p, u in self._unit_marks:
            if p > position:
                break
            unit = u
        return unit

    def show_in_original(self):
        """Mark on the original what is selected in the extracted text, or the paragraph clicked: on the page of
        its unit, or the nearest page that has it."""
        if not self._matching():
            return False
        cursor = self.source_view.textCursor()
        text = cursor.selectedText() or cursor.block().text()
        unit = self.unit_at(cursor.selectionStart())
        hit = locate(self.pages, text, self.unit_pos.get(unit, (None,))[0])
        if not hit:
            self.original_view.mark(0, [])
            return False
        page, idx = hit
        self.original_view.mark(page, [self.page_words[page][i][:4] for i in idx])
        return True

    def eventFilter(self, obj, e):
        if obj is self.source_viewport and e.type() == QEvent.MouseButtonRelease:
            self.match_timer.start()
        return super().eventFilter(obj, e)

    def _source_moved(self):
        """The extracted text was scrolled: the original follows, to where the unit at its top starts."""
        if self.syncing or not self.unit_pos or not self._matching():
            return
        unit = self.unit_at(self.source_view.cursorForPosition(QPoint(tk.PAD, tk.PAD)).position())
        pos = self.unit_pos.get(unit)
        if pos and pos != getattr(self, "_synced", None):
            self._synced = pos
            self.original_view.set_position(*pos)

    def _original_moved(self):
        """The original was scrolled: the extracted text follows, to the unit at the original's top."""
        if not self.unit_pos or not self._matching():
            return
        here = self.original_view.position()
        unit = max((u for u, pos in self.unit_pos.items() if pos <= here), key=lambda u: self.unit_pos[u],
                   default=None)
        if unit is not None and self.unit_pos[unit] != getattr(self, "_synced", None):
            self._synced = self.unit_pos[unit]
            self.syncing = True
            self.source_view.scrollToAnchor(f"u{unit}")
            self.syncing = False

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
        """The level's one-line explanation, the summary's counts in its header, and a line below the picker only
        when there is something to say: a problem, or why there is no brief."""
        self._lock_level()
        level = self.chosen_level()
        self.hint.setText(LEVEL_HINTS[level])
        self.refresh_buttons()
        shown = bool(self.summary) and self.summary.level == level and (
            self.style_switch.isHidden() or self.brief_written == self.brief_style)
        self.summarize_button.setText("Re-summarize" if shown else "Summarize")
        ready = bool(self.editor.toPlainText().strip()) if self._text_side() else self.source is not None
        self.summarize_button.setEnabled(ready and self.summary_state != "working")
        state, s = self.summary_state, self.summary
        if state == "working":
            self.summary_status.setText(SUMMARIZING)
        elif s and not s.empty:
            n = len(s.lines)
            self.summary_status.setText(f"{n} line{'s' * (n != 1)} · {s.words} of {s.total} words")
        else:
            self.summary_status.setText("")
        if state == "error":
            text = f"Couldn't summarize: {self.error}." + (" The last summary is still shown." if s else "")
        elif s and self.brief_problem:
            text = f"No AI brief: {self.brief_problem}."
        elif s and s.empty and not s.brief_text:
            text = f"{LEVEL_NAMES[s.level]}: no lines. The summary says why."
        else:
            text = ""
        self.say(text, "error" if state == "error" else "")

    def _lock_level(self):
        """Exam notes are written from the Detailed level only (owner, 2026-12-08): the other levels are muted while
        Exam is on, and the level chosen before comes back with Casual or with the brief off."""
        exam = not self.style_switch.isHidden() and self.brief_style == "exam"
        if exam == bool(self.level.muted):
            return
        detailed = LEVELS.index("detailed")
        if exam:
            self.level_before_exam = self.chosen_level()
            self.level.set_muted([i for i in range(len(LEVELS)) if i != detailed],
                                 "Exam notes are written from the Detailed level.")
            self.level.setCurrentIndex(detailed)
        else:
            self.level.set_muted([])
            self.level.setCurrentIndex(LEVELS.index(getattr(self, "level_before_exam", DEFAULT_LEVEL)))

    def say(self, text, state=""):
        """The line under the level picker: hidden when there is nothing to say."""
        self.notice.setText(text)
        self.notice.setVisible(bool(text))
        if self.notice.property("state") != state:
            self.notice.setProperty("state", state)
            self.notice.style().unpolish(self.notice)
            self.notice.style().polish(self.notice)

    def _auto_summary(self, *_):
        """Summarize what is shown at the chosen level, as soon as there is something to summarize or the level
        changes: no button to press. Nothing is done if that summary is shown or under way."""
        if not self.source:
            return
        level = self.chosen_level()
        if self.sum_job:
            if self.working_level == level:
                return
            self.sum_job.cancel()
            self.sum_job, self.summary_state = None, "idle"
        elif self.summary and self.summary.level == level and self.summary_state != "error":
            return
        self.start_summary()

    def start_summary(self):
        if self._text_side():
            self._text_settled()            # what was typed a moment ago is summarized, not what was there before
        if not self.source or self.summary_state == "working":
            return
        self.working_level = self.chosen_level()
        self.sum_job = Job(call, summarize, self.source, self.working_level, time_limit=SUMMARIZE_LIMIT)
        self.summary_state = "working"
        self.brief_problem = ""
        self.refresh_summary_controls()
        self.timer.start()

    def copy_summary(self):
        if self.summary:
            QGuiApplication.clipboard().setText(present.as_text(self.summary))
            self.say(f"Copied the {LEVEL_NAMES[self.summary.level]} summary.")

    def copy_brief(self):
        """The AI brief on the clipboard, headed as AI-written (record 1.1). "Copied" shows in its place for a moment."""
        s = self.summary
        if not (s and s.brief_text) or self.brief_rid is not None:     # never half-written
            return
        style = self.brief_written or self.brief_style
        head = (present.COPIED_EXAM if style == "exam" else present.COPIED_HEAD).format(
            style=present.STYLE_NAMES[style], level=LEVEL_NAMES[s.level])
        text = "\n".join(p.lstrip("#").lstrip() if p.startswith(("# ", "## ")) else p
                         for p in s.brief_text.split("\n"))     # headings and titles plain
        QGuiApplication.clipboard().setText(f"{head}\n\n{text}")
        self.brief_copied = True
        self.render_summary(keep_scroll=True)
        QTimer.singleShot(COPIED_MS, self._uncopied)

    def _uncopied(self):
        if self.brief_copied:
            self.brief_copied = False
            self.render_summary(keep_scroll=True)

    def set_brief_style(self, style):
        """Casual or Exam, from the switch: kept, and used by the next Summarize (a brief being written goes on)."""
        if style not in present.STYLE_NAMES or style == self.brief_style:
            return
        self.brief_style = style
        self.settings.setValue("brief_style", style)
        self.style_switch.setCurrentIndex(self.style_switch.findData(style))
        self.refresh_summary_controls()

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
        self.cancel_button.setVisible(any((self.read_job, self.sum_job, self.export_job, self.fig_job))
                                      or self.brief_rid is not None)

    def tell(self, what, text):
        self.say(text) if what == "summary" else self.source_status.setText(text)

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
            self.say("Stopped. Click a level to summarize again." if not self.summary else
                     "Stopped. The last summary is still shown.")
        if self.brief_rid is not None:      # a brief cut short could mislead: it goes, the lines stay
            self.engine.cancel()
            self.brief_rid = None
            if self.summary:
                self.summary.brief_text = ""
            self.render_summary(keep_scroll=True)
            self.say("Stopped the AI brief. The lines are shown.")
        if self.fig_job:
            self.fig_job.cancel()
            self.fig_job = None
            self.fig_problem = ("Stopped. The figures finished before then are shown; the rest were not analysed. "
                                "Close and open Figures to analyse them again.")
            self.render_figures(keep_scroll=True)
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
        if not self.show_text:
            return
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
        self.show_in_original()
        return True

    def set_zoom(self, step):
        """Text size of both reading panes: step 1 larger, -1 smaller, 0 back to normal."""
        zoom = 1.0 if step == 0 else min(ZOOM_MAX, max(ZOOM_MIN, self.source_view.zoom + step * ZOOM_STEP))
        self._apply_zoom(zoom)
        self.settings.setValue("zoom", self.source_view.zoom)

    def _apply_zoom(self, zoom):
        for view in (self.source_view, self.summary_view, self.figures_view):
            view.zoom = round(min(ZOOM_MAX, max(ZOOM_MIN, zoom)), 2)
        self.render_source(keep_scroll=True)
        self.render_summary(keep_scroll=True)
        self.render_figures(keep_scroll=True)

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

    def show_in_editor(self, line):
        """A summary line of typed or pasted text, selected where it is on the Text side."""
        words = r"\s+".join(QRegularExpression.escape(w) for w in line.text.split())
        found = self.editor.document().find(QRegularExpression(words, QRegularExpression.UseUnicodePropertiesOption))
        if not found.isNull():
            self.editor.setTextCursor(found)
            self.editor.centerCursor()

    def back_to_summary(self):
        if self.narrow:
            self.tabs.setCurrentWidget(self.summary_pane)
        if self.return_to is not None:
            glide(self.summary_view.verticalScrollBar(), self.return_to, self.motion)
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
        if anchor == present.COPY_BRIEF:
            self.copy_brief()
            return
        if anchor == present.BRIEF_LINES:
            self.brief_open = not self.brief_open
            self.render_summary(keep_scroll=True)
            return
        if not anchor.startswith(("#u", "#l")):
            return
        if self.narrow:
            self.tabs.setCurrentWidget(self.source_pane if self.show_text else self.original_pane)
        if where == "summary" and self.show_text:
            self.return_to = self.summary_view.verticalScrollBar().value()
            self.back_button.show()
        lines = (self.summary.lines + self.summary.brief_lines) if self.summary else []
        line = next((l for l in lines if f"#l{l.id}" == anchor), None)
        unit = line.unit if line else int(anchor[2:]) if anchor[2:].isdigit() else None
        if line and self.source_kind == "text" and not self.show_text:
            self.show_in_editor(line)
            return
        if line:
            found = self._glide_source(lambda: self.show_line(line))
            if found and self.show_in_original():
                return
        else:
            self._glide_source(lambda: self.source_view.scrollToAnchor(anchor[1:]))
        if self._matching() and unit in self.unit_pos:
            self.original_view.set_position(*self.unit_pos[unit], smooth=True)

    def _glide_source(self, move):
        """Run move (which scrolls the extracted text to a place), then make that jump a glide, so the eye follows
        it. The original doesn't follow the glide: it is taken to the place itself."""
        bar = self.source_view.verticalScrollBar()
        before = bar.value()
        self.syncing = True
        result = move()
        after = bar.value()
        bar.setValue(before)
        glide(bar, after, self.motion, done=lambda: setattr(self, "syncing", False))
        return result

    # -- Visual explanations --------------------------------------------------------------------------------------
    def set_show_figures(self, on):
        """Show or hide the Visual explanations card (the Figures button). Shown, it reads the open file's charts,
        once per file; hidden, a reading under way stops. Not kept between sessions: opt-in each time."""
        if self.figures_button.isChecked() != on:
            self.figures_button.setChecked(on)
            return
        self.show_figures = on
        self._layout_panes(force=True)
        if on:
            self.start_figures()
            if self.narrow:
                self.tabs.setCurrentWidget(self.figures_pane)
        elif self.fig_job:
            self.fig_job.cancel()
            self.fig_job = None
            self.figs, self.fig_rev = [], None        # incomplete: read again next time
        self.render_figures()
        self.refresh_buttons()

    def _figure_file(self, original, sha256):
        """A new file is open: another file's figures go, and its own are read if the card is shown."""
        kind, value = original
        new = (value, sha256) if kind == "file" else None
        if new == self.fig_file:
            return
        if self.fig_job:
            self.fig_job.cancel()
            self.fig_job = None
        self.fig_file, self.figs, self.fig_rev, self.fig_problem = new, [], None, ""
        self.fig_session += 1
        if self.show_figures:
            self.start_figures()
        self.render_figures()

    def start_figures(self):
        if self.fig_job or not self.fig_file or Path(self.fig_file[0]).suffix.lower() != ".pptx" \
                or self.fig_rev == self.fig_file[1]:
            return
        self.figs, self.fig_problem = [], ""
        self.fig_job = Job(figures.run, self.fig_file[0], self.fig_file[1], self.fig_session,
                           time_limit=figures.TOTAL_SECONDS)
        self.timer.start()
        self.refresh_buttons()

    def _figures_done(self, outcome):
        state, value = outcome
        if state == "ok":
            self.fig_rev = self.fig_file[1] if self.fig_file else None
            log.info("figures: %d found, %d analysed, %.1f s, memory cap %s", value["figures"],
                     sum(f.status in ("supported", "partial") for f in self.figs), value["seconds"],
                     "on" if value["capped"] else "off")
        else:
            done = f" The {len(self.figs)} figure{'s' * (len(self.figs) != 1)} finished before then are shown." \
                if self.figs else ""
            self.fig_problem = f"Figures couldn't all be read: {value}.{done} The rest were not analysed."
            log.info("figures failed: %s, %d done", value, len(self.figs))     # fixed reasons, never document text
        self.render_figures(keep_scroll=True)
        self.refresh_buttons()

    def render_figures(self, keep_scroll=False):
        if not self.show_figures or self.theme is None:
            return
        f = self.fig_file
        if not f:
            self.figures_view.set_html(self._placeholder(FIGURES_NONE), keep_scroll)
            self.figures_status.setText("")
            return
        if Path(f[0]).suffix.lower() != ".pptx":
            self.figures_view.set_html(self._placeholder(FIGURES_ONLY_PPTX), keep_scroll)
            self.figures_status.setText("Not analysed")
            return
        n = len(self.figs)
        if self.fig_job:
            status = f"Reading the charts… {n} so far" if n else "Reading the charts…"
        elif self.fig_rev == f[1] and not n:
            status = "No charts found"
        else:
            done = sum(x.status in ("supported", "partial") for x in self.figs)
            status = f"{n} figure{'s' * (n != 1)} · {done} analysed"
        self.figures_status.setText(status)
        empty = "This file has no native charts on its slides." if self.fig_rev == f[1] and not n else ""
        self.figures_view.set_html(figures.to_html(self.figs, tk.THEMES[self.theme],
                                                   problem=self.fig_problem or empty), keep_scroll)

    def follow_figure(self, url):
        anchor = url.toString()
        fig = next((x for x in self.figs if anchor == f"{figures.LINK}{x.id}"), None)
        if fig is not None:
            self.show_figure(fig)

    def figure_box(self, fig):
        """The figure's place on its drawn slide, as shares of the page, only where the mapping is known to hold:
        the page was drawn by PowerPoint from that slide, at the slide's own proportions, and the chart is neither
        rotated nor flipped. Otherwise None: the slide is shown, nothing on it is marked."""
        if not (self.page_office and fig.bounds and fig.slide_size and fig.transform in ("plain", "grouped")
                and 1 <= fig.slide <= len(self.original_view.pages)):
            return None
        w, h, _ = self.original_view.pages[fig.slide - 1]
        sw, sh = fig.slide_size
        if abs(w / h - sw / sh) > 0.005 * sw / sh:
            return None
        x, y, cx, cy = fig.bounds
        box = (x / sw, y / sh, (x + cx) / sw, (y + cy) / sh)
        return tuple(min(1.0, max(0.0, v)) for v in box)

    def show_figure(self, fig):
        """The figure's slide in the Original card, the chart marked when its place is known (figure_box)."""
        if self.narrow:
            self.tabs.setCurrentWidget(self.original_pane)
        self.show_input("document")
        where = f"Slide {fig.slide}, {fig.shape_name or 'object ' + fig.shape_id}"
        if not 1 <= fig.slide <= len(self.original_view.pages):
            self.figures_status.setText(f"{where}: the slide isn't drawn here, so it can't be shown.")
            return
        box = self.figure_box(fig)
        if box:
            self.original_view.mark(fig.slide, [box])       # glides to it if it isn't in sight
        else:
            self.original_view.mark(0, [])
            self.original_view.set_position(fig.slide, 0.0, smooth=self.motion)
        self.figures_status.setText(f"{where} · {'marked' if box else 'slide shown; its exact place is not marked'}")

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
        while self.page_job and (res := self.page_job.poll()) is not None:
            if res[0] == "page":
                self._page_arrived(res)
            else:
                self.page_job = None
                self._pages_done(res)
        while self.fig_job and (res := self.fig_job.poll()) is not None:
            if res[0] == "figure":
                if res[1].session == self.fig_session:      # never another document's
                    self.figs.append(res[1])
                    self.render_figures(keep_scroll=True)
            else:
                self.fig_job = None
                self._figures_done(res)
        writing = self.brief_rid is not None
        for msg in self.engine.poll():
            self._engine_event(msg)
        if self.brief_dirty:                # words come in at about 10 a second: shown at most every POLL_MS
            self.render_summary(keep_scroll=True)
            if writing != (self.brief_rid is not None) or self.brief_problem:
                self.refresh_summary_controls()
        if not any((self.read_job, self.sum_job, self.export_job, self.page_job, self.fig_job, self.engine.active)):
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
            self.set_source(blocks, source_from_record(rec, blocks), self.reading, status or "Read in full.",
                            self.reading_original, res.sha256, rec)
            log.info("read %s: %d %ss, %d blocks, %.1f s", rec.format, rec.unit_count, rec.unit, len(blocks), seconds)
        else:
            reason = value if res is None else "it is too large to read" if res.status == "pending" else res.reason
            self.source_status.setText(f"Couldn't open {self.reading}: {reason}.")
            log.info("read failed: %s, %.1f s", reason, seconds)

    def _summary_done(self, outcome, seconds):
        state, value = outcome
        if state == "ok":
            first = self.summary is None        # a first summary fades in; another level's simply replaces it
            self.summary, self.summary_state = value, "idle"
            value.brief_lines = self.brief_lines or []
            self.details["summary"] = False
            self.engine.cancel()
            self.brief_rid, self.brief_shown, self.brief_copied = None, 0, False
            self._write_brief()
            self.render_summary()
            if self.motion and first:
                fade_in(self.summary_view, CONTENT_MS)
            log.info("summary %s by %s: %d lines, %d of %d words (budget %d), %.1f s", value.level, value.method,
                     len(value.lines), value.words, value.total, value.budget, seconds)
        else:
            self.summary_state, self.error = "error", value
            log.info("summary failed: %s, %.1f s", value, seconds)
        self.refresh_summary_controls()

    def _write_brief(self):
        """Ask the engine for this summary's AI brief, if it's on: its words then come in through _poll. The engine
        reads the document first if it hasn't (a new process after a failure, or the brief just turned on)."""
        s = self.summary
        if not (self.brief_on and brief.installed() and s):
            return
        self.brief_written = self.brief_style
        if self.brief_style == "exam":         # every point, condensed under strict checks (owner, 2026-12-07)
            sections = exam_sections(self.source)
            if sections:
                self.brief_rid = self.engine.exam(sections)
        elif self.brief_lines != []:
            self._prepare_brief()
            self.brief_rid = self.engine.write(self.doc_id, s.level, "casual")
        if self.brief_rid is None:
            return
        self.brief_started = time.monotonic()
        self.timer.start()

    def _engine_event(self, msg):
        """One message from the AI's process (brief.serve). Stale ones (another document, another brief) are
        dropped. The brief and the lines are never logged."""
        kind = msg[0]
        if kind == "lines" and msg[1] == self.doc_id:
            self.brief_lines = msg[2]
            if self.summary:
                self.summary.brief_lines = msg[2]
                self.brief_dirty = True
        elif kind == "prepared" and msg[1] == self.doc_id:
            self.brief_ready = self.doc_id
            self.brief_dirty = True
        elif kind == "chunk" and msg[1] == self.brief_rid and self.summary:
            # shown by _reveal, frame by frame; leading space is dropped as it comes so what is shown stays a prefix
            self.summary.brief_text += msg[2] if self.summary.brief_text else msg[2].lstrip()
            if not self.reveal_timer.isActive():
                self.reveal_last, self.reveal_carry = time.monotonic(), 0.0
                self.reveal_timer.start()
        elif kind == "done" and msg[1] == self.brief_rid:
            self.brief_rid = None
            self.brief_dirty = True
            if self.summary:
                if self.brief_written != "exam":   # Exam's lines are whole: a point may have no full stop
                    self.summary.brief_text = brief.whole_sentences(self.summary.brief_text)
                log.info("AI brief %s: %d words from %d lines, %.1f s", self.summary.level,
                         len(self.summary.brief_text.split()), len(self.summary.brief_lines),
                         time.monotonic() - self.brief_started)
        elif kind == "failed" and (msg[1] is None or msg[1] == self.brief_rid):
            if msg[1] is None:
                self.brief_sent = self.brief_ready = None
            if (self.brief_rid is not None or msg[1] is None) and self.brief_lines != []:   # [] is said otherwise
                self.brief_problem = msg[2]
            if self.brief_rid is not None and self.summary:
                self.summary.brief_text = ""
            self.brief_rid = None
            self.brief_dirty = True
            log.info("AI brief failed: %s", msg[2])
        elif kind == "missing":
            self.brief_problem = "the AI model is missing or failed its integrity check"
            self.brief_sent = self.brief_ready = self.brief_rid = None
            self.brief_dirty = True
            log.info("AI brief: model missing or not intact")

    def closeEvent(self, e):
        for job in (self.read_job, self.sum_job, self.export_job, self.page_job, self.fig_job):
            if job:
                job.cancel()
        self.engine.close()
        super().closeEvent(e)


def main():
    multiprocessing.freeze_support()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if os.name == "nt":     # the taskbar shows SummarEase's own icon, not python.exe's, and groups its windows apart
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    app = QApplication(sys.argv)
    app.setApplicationName("SummarEase")
    app.setWindowIcon(QIcon(str(ICON)))
    app.setStyle("Fusion")
    if not animations_enabled():    # Reduce motion: no animated menus, combo boxes or tooltips
        for effect in (Qt.UI_AnimateMenu, Qt.UI_FadeMenu, Qt.UI_AnimateCombo, Qt.UI_AnimateTooltip,
                       Qt.UI_FadeTooltip, Qt.UI_AnimateToolBox):
            QApplication.setEffectEnabled(effect, False)
    clear_stale()
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
