"""The Visual explanations card in the window: off until asked, read in a worker for the open file only, never mixed
with another file's, stoppable, linked to the slide (marked only where the place is known), and kept out of the
summary, Copy, Export and the AI brief."""
import logging

from PySide6.QtCore import QBuffer, QIODevice, QUrl
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from figure_fixtures import SLIDE, make_deck, text_shape
from summarease import present, tokens
from test_app import read_in, wait, window  # noqa: F401  (the window fixture)
from test_figures import PLANT, SALES
from tools.sample_docs import make_text_pdf


def open_deck(w, path, *slides):
    make_deck(path, list(slides))
    read_in(w, path)
    wait(lambda: w.sum_job is None)


def test_figures_are_off_until_asked_then_read_for_the_open_file(window, tmp_path, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    open_deck(window, tmp_path / "a.pptx", [text_shape("Opening slide")], [PLANT, dict(SALES, group="pieChart")])
    assert not window.figures_pane.isVisible() and window.fig_job is None and not window.figs
    window.figures_button.click()
    wait(lambda: window.fig_job is None)
    assert window.figures_pane.isVisible()
    assert [(f.slide, f.status) for f in window.figs] == [(2, "supported"), (2, "unsupported")]
    html = window.figures_view.toPlainText()
    assert "Height rose from 5 in Week 1 to 15 in Week 4" in html and "Pie chart · Not analysed" in html
    assert window.figures_status.full == "2 figures · 1 analysed"
    logged = caplog.text + "".join(capfd.readouterr())
    assert "figures: 2 found, 1 analysed" in logged
    assert not any(word in logged for word in ("Plant growth", "Week", "Height", "a.pptx"))
    # nothing of the figures reaches the summary, its Copy and Export, or the AI brief's lines
    text = present.as_text(window.summary) + str(window.source)
    assert "rose from" not in text and "Week 4" not in text


def test_another_file_never_shows_the_last_ones_figures(window, tmp_path):
    window.figures_button.click()
    open_deck(window, tmp_path / "a.pptx", [PLANT])
    wait(lambda: window.fig_job is None and window.figs)
    first = window.fig_session
    open_deck(window, tmp_path / "b.pptx", [SALES, SALES])
    wait(lambda: window.fig_job is None and len(window.figs) == 2)
    assert window.fig_session == first + 1 and all(f.session == window.fig_session for f in window.figs)
    assert all(f.kind == "column" for f in window.figs)
    read_in(window, make_text_pdf(tmp_path / "c.pdf", pages=1))
    assert not window.figs and "not a PowerPoint file" in window.figures_view.toPlainText()


def test_cancel_stops_the_figures_and_says_what_is_left(window, tmp_path):
    open_deck(window, tmp_path / "a.pptx", *[[PLANT, SALES]] * 10)
    window.figures_button.click()
    assert window.fig_job is not None and window.cancel_button.isVisibleTo(window)
    window.cancel_work()
    assert window.fig_job is None and "the rest were not analysed" in window.figures_view.toPlainText()
    window.figures_button.setChecked(False)
    window.figures_button.setChecked(True)          # opened again: read again, in full
    wait(lambda: window.fig_job is None)
    assert len(window.figs) == 20


def _page(w, h):
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(0xFFFFFF)
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "JPG")
    return bytes(buf.data())


def test_show_on_slide_marks_the_chart_only_where_its_place_is_known(window, tmp_path):
    window.figures_button.click()
    open_deck(window, tmp_path / "a.pptx", [text_shape("Opening slide")],
              [dict(PLANT, x=1219200, y=685800, cx=6096000, cy=3429000), dict(SALES, rot=5400000)])
    wait(lambda: window.fig_job is None and len(window.figs) == 2)
    if window.page_job:                                 # no Office drawing in this test: pages are given
        window.page_job.cancel()
        window.page_job = None
    window.original_view.clear()
    for _ in range(2):                                  # drawn at the slide's own proportions
        window.original_view.add_page(1200, round(1200 * SLIDE[1] / SLIDE[0]), _page(120, 68))
    window.page_office = True
    plain, rotated = window.figs
    window.figures_view.anchorClicked.emit(QUrl(f"#fig-{plain.id}"))
    page, boxes = window.original_view.hit
    assert page == 2 and [round(v, 3) for v in boxes[0]] == [0.1, 0.1, 0.6, 0.6]
    assert window.figures_status.full.endswith("marked")
    window.show_figure(rotated)                         # rotated: the slide is shown, nothing marked
    assert window.original_view.hit is None and "not marked" in window.figures_status.full
    window.page_office = False                          # not drawn from the slide by PowerPoint: no mark
    window.show_figure(plain)
    assert window.original_view.hit is None
    window.original_view.clear()                        # no pages: the place is named instead
    window.show_figure(plain)
    assert "isn't drawn here" in window.figures_status.full and window.figures_status.full.startswith("Slide 2")



def test_the_card_sits_beside_the_summary_or_becomes_a_tab(window):
    window.resize(2000, 800)
    window.figures_button.click()
    QApplication.processEvents()
    assert window.figures_pane.isVisible() and window.splitter.sizes()[-1] > 0
    assert "Open a PowerPoint file" in window.figures_view.toPlainText()
    window.resize(800, 800)
    QApplication.processEvents()
    tabs = lambda: [window.tabs.tabText(i) for i in range(window.tabs.count())]
    assert tabs()[-1] == "Figures"
    window.figures_close.click()
    assert not window.figures_button.isChecked() and "Figures" not in tabs()


def test_the_figures_card_never_squeezes_the_others(window):
    """Each card needs CARD_ROOM of the window: with less, opening Figures turns the cards into tabs."""
    window.set_show_text(False)
    for width, tabs in ((3 * tokens.CARD_ROOM - 1, True), (3 * tokens.CARD_ROOM, False)):
        window.set_show_figures(False)
        window.resize(width, 800)
        QApplication.processEvents()
        assert not window.narrow                                        # two cards fit
        window.set_show_figures(True)
        assert window.narrow is tabs
        assert not tabs or window.tabs.currentWidget() is window.figures_pane
