"""Visual explanations (figures.py): native PowerPoint charts are found in slide order, read as exact data only where
the structure is supported, checked against their embedded workbooks, and turned into takeaways that cite their
values; everything else is named and withheld, never guessed. Development cases: the locked evaluation is
tools/figure_eval.py, on its own fixtures."""
import hashlib
import socket
from decimal import Decimal

import pytest

from figure_fixtures import make_deck, text_shape
from summarease import figures, tokens
from summarease.worker import Job

PLANT = dict(kind="line", title="Plant growth", axis="Height (cm)", cats=["Week 1", "Week 2", "Week 3", "Week 4"],
             series=[("Height", [5, 8, 12, 15])])
SALES = dict(kind="column", cats=["North", "South", "East"], series=[("2025", [10, 25, 25]), ("2026", [12, 18, 30])])


def deck(tmp_path, *slides, name="d.pptx"):
    path = tmp_path / name
    anchors = make_deck(path, list(slides))
    return path, anchors, figures.analyse(path.read_bytes(), 7, "ab" * 32)


def facts(fig):
    return {c.fact for c in fig.claims}


def test_a_line_chart_gives_its_change_with_the_values_it_used(tmp_path):
    _, _, (f,) = deck(tmp_path, [PLANT])
    assert (f.slide, f.number, f.kind, f.status, f.title) == (1, 1, "line", "supported", "Plant growth")
    take = [c.text for c in f.claims if c.role == "takeaway"]
    exam = [c.text for c in f.claims if c.role == "exam"]
    assert take == ["Height rose from 5 in Week 1 to 15 in Week 4, rising at every step."]
    assert exam == ["Height: change = 15 − 5 = 10; percentage change = 10 ÷ 5 × 100 = +200%."]
    ids = {e.id for e in f.evidence}
    assert all(set(c.evidence) <= ids and c.support == "verified" for c in f.claims)
    first = next(e for e in f.evidence if e.id == "f1.s0.p0")
    assert (first.text, first.origin, first.precision) == ("5", "cache+workbook", "exact")
    assert "cell B2" in first.locator
    assert f.value_axis == "Height (cm)"            # quoted, never turned into a unit
    assert figures.NOT_CAUSE in f.limitations


def test_bars_name_their_highest_and_lowest_with_ties_and_exact_arithmetic(tmp_path):
    _, _, (f,) = deck(tmp_path, [dict(SALES, fmt="$#,##0")])
    assert f.kind == "column" and f.status == "supported"
    assert ("extremes", 0, ("South", "East"), Decimal(25), ("North",), Decimal(10)) in facts(f)
    assert ("range", 1, Decimal(30), Decimal(12), Decimal(18), Decimal(150)) in facts(f)
    assert any("South and East are 150% higher than North" in c.text for c in f.claims)
    assert any("$30 − $12 = $18" in c.text for c in f.claims)


def test_rounding_is_said_and_unsuitable_percentages_are_not_given(tmp_path):
    _, _, figs = deck(tmp_path, [dict(kind="bar", cats=["A", "B"], series=[("S", [3, 4])]),
                                 dict(kind="bar", cats=["A", "B"], series=[("S", [-2, 4])]),
                                 dict(kind="line", cats=["A", "B"], series=[("S", [0, 4])]),
                                 dict(kind="line", cats=["A", "B"], series=[("S", ["0.25", "0.4"])], fmt="0%")])
    third, neg, zero, pct = figs
    assert any("33.3% higher" in c.text and "rounded to 1 decimal place" in c.text for c in third.claims)
    assert not any("% higher" in c.text for c in neg.claims)          # no percentage from a negative base
    assert any("because the starting value is zero" in c.text for c in zero.claims)
    assert any("from 25% in A to 40% in B" in c.text for c in pct.claims)
    assert any("15 percentage points" in c.text for c in pct.claims)
    assert not any("percentage change =" in c.text for c in pct.claims)


@pytest.mark.parametrize("data, state, status", [
    ("literal", "literal", "supported"), ("cache", "cache_only", "partial"),
    ("workbook", "workbook_only", "partial"), ("external", "external", "partial")])
def test_where_values_come_from_is_kept_and_unchecked_values_are_qualified(tmp_path, data, state, status):
    _, _, (f,) = deck(tmp_path, [dict(PLANT, data=data)])
    assert f.series[0].state == state and f.status == status
    assert f.series[0].values == {0: 5, 1: 8, 2: 12, 3: 15}
    if status == "partial":
        assert all(c.support == "partial" for c in f.claims) and f.claims
        assert any(figures.QUALIFY[state] in l for l in f.limitations)


def test_a_conflict_or_a_gap_withholds_numbers_and_is_never_zero(tmp_path):
    _, _, (conflict, gap, dup, bad) = deck(tmp_path, [
        dict(PLANT, conflict={"B3": 9}), dict(PLANT, series=[("Height", [5, None, 12, 15])]),
        dict(PLANT, raw_pts={0: '<c:pt idx="0"><c:v>5</c:v></c:pt><c:pt idx="0"><c:v>6</c:v></c:pt>'}),
        dict(PLANT, raw_pts={0: '<c:pt idx="0"><c:v>five</c:v></c:pt>'})])
    assert conflict.status == "conflicting" and not conflict.claims
    assert gap.status == "partial" and not gap.claims
    assert gap.series[0].missing == [1] and 1 not in gap.series[0].values
    assert any("not zero" in l for l in gap.limitations)
    assert not dup.claims and dup.series[0].state == "malformed" and 0 in dup.series[0].missing
    assert not bad.claims
    html = figures.to_html([conflict, gap], tokens.THEMES["light"])
    assert "(withheld)" in html and "missing" in html


@pytest.mark.parametrize("problem", [
    dict(grouping="stacked"), dict(grouping="percentStacked"), dict(group="bar3DChart"), dict(combo=True),
    dict(secondary=True), dict(log=True), dict(group="pieChart"), dict(group="areaChart"), dict(pivot=True),
    dict(date_axis=True), dict(multi_level=True), dict(kind="line", grouping="stacked"), dict(chartex=True)])
def test_unsupported_charts_are_found_named_and_given_no_numbers(tmp_path, problem):
    _, _, (f,) = deck(tmp_path, [dict(SALES, **problem)])
    assert f.status == "unsupported" and not f.claims and not f.series
    assert f.limitations and "No numbers" in f.limitations[-1] or problem.get("chartex")


@pytest.mark.parametrize("problem", [dict(filtered=True), dict(unknown_ext=True), dict(disp_units=True),
                                     dict(cat_mismatch=True), dict(hidden_row=3)])
def test_unresolved_visibility_or_formatting_withholds_takeaways(tmp_path, problem):
    _, _, (f,) = deck(tmp_path, [dict(SALES, **problem)])
    assert f.status in ("partial", "conflicting") and not f.claims


def test_a_known_harmless_extension_changes_nothing(tmp_path):
    _, _, (f,) = deck(tmp_path, [dict(SALES, harmless_ext=True)])
    assert f.status == "supported"


def test_occurrences_follow_slide_order_with_their_own_anchors(tmp_path):
    _, anchors, figs = deck(tmp_path, [text_shape("Intro")],
                            [SALES, dict(PLANT, in_group=True), dict(PLANT, rot=5400000, x=10, cx=1000, cy=1000)],
                            [dict(reuse=1, x=2000000)])
    assert [(f.slide, f.shape_id) for f in figs] == [(s, i) for s, i, _ in anchors] == \
        [(2, "10"), (2, "11"), (2, "12"), (3, "10")]
    assert [f.number for f in figs] == [1, 2, 3, 1]
    assert figs[1].transform == "grouped" and figs[1].bounds == (1457200, 957200, 3048000, 2032000)
    assert figs[2].transform == "rotated"
    assert (figs[3].chart_part, figs[3].occurrence) == (figs[0].chart_part, 2)
    assert figs[3].bounds[0] == 2000000 and figs[3].status == "supported"


@pytest.mark.parametrize("problem, status", [
    (dict(dtd=True), "failed"), (dict(deep=True), "skipped"), (dict(big=True), "skipped"),
    (dict(chart_xml="<c:chartSpace"), "failed"), (dict(no_chart_part=True), "failed")])
def test_broken_or_oversized_charts_are_disclosed_and_the_rest_still_read(tmp_path, problem, status):
    _, _, (bad, good) = deck(tmp_path, [dict(SALES, **problem), SALES])
    assert bad.status == status and bad.reason and not bad.claims and bad.limitations
    assert good.status == "supported"


def test_a_too_large_embedded_workbook_leaves_the_values_unchecked(tmp_path):
    _, _, (f,) = deck(tmp_path, [dict(SALES, big_book=True)])
    assert f.series[0].state == "cache_only" and f.status == "partial"
    assert any("larger than the safety limits" in l for l in f.limitations)


def test_limits_on_figures_entries_and_inflated_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(figures, "MAX_FIGURES", 2)
    _, _, figs = deck(tmp_path, [SALES, SALES, SALES])
    assert [f.status for f in figs] == ["supported", "supported", "skipped"]
    monkeypatch.setattr(figures, "MAX_ENTRIES", 5)
    with pytest.raises(figures.Limit):
        deck(tmp_path, [SALES], name="e.pptx")
    monkeypatch.setattr(figures, "MAX_ENTRIES", 10_000)
    monkeypatch.setattr(figures, "MAX_INFLATED", 1500)
    with pytest.raises(figures.Limit):
        deck(tmp_path, [SALES], name="f.pptx")


def test_relationships_never_leave_the_package():
    assert figures.inside("ppt/slides", "../charts/chart1.xml") == "ppt/charts/chart1.xml"
    for target in ("../../../outside.xml", "/../x", "C:/x", "..\\x", "file:///x"):
        assert figures.inside("ppt/slides", target) is None


def test_workbook_references_are_single_rows_or_columns():
    assert figures.cells_of("Sheet1!$B$2:$B$4") == ("Sheet1", ["B2", "B3", "B4"])
    assert figures.cells_of("'My ''data'''!$A$1:$C$1") == ("My 'data'", ["A1", "B1", "C1"])
    assert figures.cells_of("Sheet1!$A$1:$B$2") is None and figures.cells_of("(Sheet1!$A$1,Sheet1!$A$3)") is None


def test_reading_is_offline_and_changes_nothing(tmp_path, monkeypatch):
    path, _, _ = deck(tmp_path, [SALES, dict(PLANT, data="external")])
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    listing = sorted(p.name for p in tmp_path.iterdir())

    def no_network(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(socket, "socket", no_network)
    figs = figures.analyse(path.read_bytes())
    assert len(figs) == 2
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == listing


def test_the_worker_sends_each_figure_then_its_counts(tmp_path):
    path, _, _ = deck(tmp_path, [SALES, PLANT])
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    job, got = Job(figures.run, str(path), sha, 3, time_limit=figures.TOTAL_SECONDS), []
    while (res := job.poll()) is None or res[0] == "figure":
        if res:
            got.append(res[1])
    assert res[0] == "ok" and res[1]["figures"] == 2 and [f.session for f in got] == [3, 3]
    assert res[1]["capped"] is True                 # the worker's memory is capped (Windows job object)
    job = Job(figures.run, str(path), "0" * 64, 3, time_limit=figures.TOTAL_SECONDS)
    while (res := job.poll()) is None:
        pass
    assert res == ("failed", "the file changed after it was read; open it again")


def test_the_card_shows_status_takeaways_values_and_limits_in_both_themes(tmp_path):
    _, _, figs = deck(tmp_path, [PLANT, dict(SALES, group="pieChart")])
    for t in tokens.THEMES.values():
        html = figures.to_html(figs, t)
        assert "Slide 1 · Figure 1 — Plant growth" in html and "Takeaway:" in html and "Exam note:" in html
        assert "Show&nbsp;on&nbsp;slide&nbsp;1" in html and "Pie chart · Not analysed" in html
        assert "Week 3" in html and figures.SCOPE in html
        # record C18: exact values, derived observations, estimates and unavailable information told apart
        assert all(w in html for w in ("Exact values:", "Derived observations:", "Unavailable:", "Nothing here is an estimate"))


def _over_the_cap():
    """In a worker: cap this process at 64 MiB, then ask for 128 MiB."""
    capped, _ = figures.cap_memory(64 * 2**20)
    try:
        bytearray(128 * 2**20)
        return capped, False
    except MemoryError:
        return capped, True


def test_the_memory_cap_is_enforced_by_windows():
    from summarease.worker import call
    job = Job(call, _over_the_cap, time_limit=60)
    while (res := job.poll()) is None:
        pass
    assert res == ("ok", (True, True))


def test_a_figure_or_a_document_over_its_time_is_said_not_analysed(tmp_path, monkeypatch):
    monkeypatch.setattr(figures, "FIGURE_SECONDS", -1)
    _, _, (f,) = deck(tmp_path, [SALES])
    assert (f.status, f.reason) == ("skipped", "figure_time") and "time allowed" in f.limitations[0]
    monkeypatch.setattr(figures, "TOTAL_SECONDS", 0)
    _, _, (f,) = deck(tmp_path, [SALES], name="e.pptx")
    assert (f.status, f.reason) == ("skipped", "document_time")


def test_a_unit_written_into_the_number_format_is_kept(tmp_path):
    _, _, (mm, euro, locale) = deck(tmp_path, [dict(SALES, fmt='0" mm"'), dict(SALES, fmt="[$€-407]#,##0"),
                                               dict(SALES, fmt="[$-409]0.0")])
    assert any("highest − lowest = 30 mm − 12 mm = 18 mm" in c.text for c in mm.claims)
    assert any("€30 − €12 = €18" in c.text for c in euro.claims)
    assert any("30 − 12 = 18;" in c.text for c in locale.claims)
