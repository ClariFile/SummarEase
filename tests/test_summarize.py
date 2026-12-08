"""M2: extractive summaries at the four levels (record C12, C13), by every method. The automatic checks of
PROJECT.md's Evaluation on invented documents: traceable lines, budgets kept, levels nested, gaps disclosed, the same output
for the same input, and renaming a file changes nothing. Plus what each method promises."""
import shutil

import pytest

from office_fixtures import make_docx, make_odt, make_pptx
from summarease import checks
from summarease.readable import Block, from_record, from_text
from summarease.reader import read_document
from summarease.summarize import (
    BUDGETS, LEVELS, Source, _numbered, budget, build, exam_sections, method_for, sentences, source_from_record,
    source_from_text, summarize,
)
from summarease.worker import pdf_bold
from tools.sample_docs import make_slide_pdf, make_text_pdf


def load(path):
    res = read_document(path)
    blocks = from_record(res.record, pdf_bold(path, res.sha256) if path.suffix == ".pdf" else None)
    return res.record, blocks, source_from_record(res.record, blocks)


DOCS = [(make_text_pdf, "t.pdf"), (make_slide_pdf, "s.pdf"), (make_pptx, "a.pptx"), (make_docx, "a.docx"),
        (make_odt, "a.odt")]


@pytest.mark.parametrize("make, name", DOCS)
@pytest.mark.parametrize("method", ["baseline", "structure", "ranking"])
def test_every_level_passes_the_automatic_checks(tmp_path, make, name, method):
    path = make(tmp_path / name)
    record, blocks, src = load(path)
    levels = {lv: build(src, lv, method) for lv in LEVELS}
    texts = checks.unit_texts(record)
    for lv, s in levels.items():
        assert s.lines, lv
        assert checks.traceable(s, texts) == []
        assert checks.within_budget(s, blocks) == [] and checks.explained(s) == []
        assert checks.gaps_disclosed(s, blocks, record) == []
        assert checks.same(s, build(src, lv, method))                          # same input, same output
    assert checks.nested(levels) == []
    renamed = tmp_path / ("other name" + path.suffix)
    shutil.copyfile(path, renamed)
    _, _, moved = load(renamed)
    assert all(checks.same(levels[lv], build(moved, lv, method)) for lv in LEVELS)   # the name changes nothing


def test_budgets_follow_the_record():
    assert BUDGETS == {"brief": (30, 0.03), "key": (80, 0.10), "detailed": (150, 0.20), "comprehensive": (0, 0.40)}
    assert [budget(lv, 10_000) for lv in LEVELS] == [300, 1000, 2000, 4000]
    assert [budget(lv, 100) for lv in LEVELS] == [30, 80, 150, 40]


def test_a_long_document_keeps_every_budget_and_comprehensive_is_never_a_copy(tmp_path):
    record, blocks, src = load(make_text_pdf(tmp_path / "t.pdf", pages=30))
    levels = {lv: build(src, lv, "ranking") for lv in LEVELS}
    assert all(checks.within_budget(s, blocks) == [] for s in levels.values())
    assert levels["comprehensive"].words <= 0.4 * levels["comprehensive"].total
    assert len(levels["brief"].lines) <= 3 and len(levels["key"].lines) <= 12
    detailed = levels["detailed"]
    assert {s.heading.text for s, _ in detailed.sections if s.heading} >= {"Part 1 Overview of the model"}


def test_the_baseline_takes_the_opening_lines(tmp_path):
    _, _, src = load(make_text_pdf(tmp_path / "t.pdf", pages=4))
    key = build(src, "key", "baseline")
    ids = [l.id for l in key.lines]
    assert ids == sorted(ids) and key.lines[0].unit == 1


def test_slides_by_structure_brief_is_the_deck_title_and_the_summary_slide(tmp_path):
    _, _, src = load(make_slide_pdf(tmp_path / "s.pdf", slides=8))
    assert src.slides and method_for(src) == "structure"
    brief = build(src, "brief", "structure")
    assert brief.lines[0].text == "Invented Course on Networks"
    assert all(l.unit in (1, 8) for l in brief.lines)                         # the title slide and "Summary"
    detailed = build(src, "detailed", "structure")
    assert [s.heading.text for s, _ in detailed.sections][:2] == ["Invented Course on Networks", "Agenda"]


def test_speaker_notes_and_hidden_slides_appear_only_at_comprehensive(tmp_path):
    _, _, src = load(make_pptx(tmp_path / "a.pptx"))
    hidden = set(src.hidden)
    assert hidden
    for lv in ("brief", "key", "detailed"):
        s = build(src, lv, "structure")
        assert not any(l.kind == "note" or l.unit in hidden for l in s.lines), lv
    full = build(src, "comprehensive", "structure")
    assert any(l.kind == "note" for l in full.lines) and any(l.unit in hidden for l in full.lines)


def test_prose_is_summarized_by_central_sentences_in_the_app():
    src = source_from_text(from_text("One sentence here. Another one here."))
    assert method_for(src) == "ranking"      # not the opening-lines baseline (that stays for the rubric)


def test_ranking_removes_near_duplicates_and_prefers_central_sentences():
    text = ("Caching keeps query results in memory. "
            "Caching keeps query results in memory for later. "
            "The weather was mild that day in the old town. "
            "A cache stores query results so a repeated query is answered from memory. "
            "Query results in memory make a repeated query fast.")
    s = build(source_from_text(from_text(text)), "comprehensive", "ranking")
    texts = [l.text for l in s.lines]
    assert not ("Caching keeps query results in memory." in texts and
                "Caching keeps query results in memory for later." in texts)
    key = build(source_from_text(from_text(text)), "brief", "ranking")
    assert "The weather was mild that day in the old town." not in [l.text for l in key.lines]


def test_ocr_never_stands_alone_at_brief_when_there_is_native_text():
    blocks = [Block("lines", "Native sentence one is here. Native sentence two is here.", unit=1),
              Block("ocr", "Picture words read by OCR here", unit=2)]
    s = build(Source(blocks, "page", False), "brief", "ranking")
    assert s.lines and all(l.kind != "ocr" for l in s.lines)


def test_sentences_keep_every_word_and_do_not_split_abbreviations_or_list_marks():
    text = "1. First point, e.g. this one. Dr. Smith agreed. It costs 3.5 units! Next? Yes."
    parts = sentences(text)
    assert " ".join(parts).split() == text.split()
    assert parts == ["1. First point, e.g. this one.", "Dr. Smith agreed.", "It costs 3.5 units!", "Next?", "Yes."]


def test_pasted_text_is_summarized_and_linked_to_its_paragraphs():
    text = "\n\n".join(f"Paragraph {i} says something about caching and memory. It adds detail." for i in range(1, 9))
    blocks = from_text(text)
    s = build(source_from_text(blocks), "key", "baseline")
    assert checks.traceable(s, checks.unit_texts(blocks=blocks)) == []
    assert s.unit == "paragraph" and s.lines[0].unit == 1


# -- audit regressions (H1-H3, docs/STATUS.md; owner's answers to Q1 and Q2, 2026-10-20) -------------------
def many_headings(n=40, heading="Invented heading with seven plain words"):
    return [b for i in range(n) for b in (Block("heading", f"{heading} {i}", unit=i + 1),
                                          Block("lines", "Short factual sentence.", unit=i + 1))]


def test_headings_count_against_the_budget_and_sections_that_do_not_fit_are_named():
    blocks = many_headings()
    src = Source(blocks, "page", False)
    levels = {lv: build(src, lv, "baseline") for lv in LEVELS}
    for lv, s in levels.items():
        assert checks.within_budget(s, blocks) == [], lv
    assert checks.nested(levels) == []
    detailed, full = levels["detailed"], levels["comprehensive"]
    assert detailed.omitted and full.budget == max(budget("comprehensive", full.total), budget("detailed", full.total))
    shown = {s.heading.unit for s, _ in detailed.sections}
    assert {u for _, u in detailed.omitted} == set(range(1, 41)) - shown        # every section shown or named
    from summarease import present
    note = next(n for n in present.notes(detailed) if "didn't fit" in n)
    assert note.startswith(f"{len(detailed.omitted)} sections didn't fit this level's length")


def test_hidden_slide_headings_and_long_headings_never_exceed_comprehensive():
    blocks = many_headings(30, "An invented and rather long heading that goes on for many more words than usual")
    src = Source(blocks, "slide", True, hidden=frozenset(range(1, 31, 2)))
    s = build(src, "comprehensive", "structure")
    assert checks.within_budget(s, blocks) == []


def test_a_table_only_document_says_why_its_summary_is_empty():
    s = build(Source([Block("table", rows=[["Invented fact", "Meaningful value"]], unit=1)], "block", False),
              "detailed", "baseline")
    assert not s.lines and s.empty == "unusable" and s.tables == 1 and checks.explained(s) == []


def test_a_sentence_longer_than_the_budget_is_never_cut_and_the_reason_is_given():
    text = " ".join(["word"] * 199) + " end."
    s = build(source_from_text(from_text(text)), "brief", "baseline")
    assert not s.lines and s.empty == "none_fit" and checks.explained(s) == []


def test_an_empty_document_and_an_ocr_only_document_get_an_accurate_outcome():
    assert build(Source([], "page", False), "key", "baseline").empty == "no_text"
    ocr_only = build(Source([Block("ocr", "Picture words read by OCR here", unit=1)], "page", False), "brief", "baseline")
    assert ocr_only.lines and ocr_only.lines[0].kind == "ocr" and not ocr_only.empty


def test_a_short_document_is_shown_whole_and_says_so():
    s = build(source_from_text(from_text("Four invented words here.")), "comprehensive", "baseline")
    assert [l.text for l in s.lines] == ["Four invented words here."] and s.whole
    long = build(source_from_text(from_text(" ".join(f"Sentence {i} is invented." for i in range(400)))),
                 "comprehensive", "baseline")
    assert not long.whole


def test_the_checks_catch_deliberate_mutations():
    from dataclasses import replace

    blocks = from_text("Do not publish this. Keep the second sentence too.")
    texts = checks.unit_texts(blocks=blocks)
    s = build(source_from_text(blocks), "comprehensive", "baseline")
    assert checks.traceable(s, texts) == []
    mutate = lambda **kw: replace(s, sections=[(sec, [replace(ls[0], **kw)] + ls[1:]) for sec, ls in s.sections])
    assert checks.traceable(mutate(text="publish this."), texts)                       # a negation dropped
    assert checks.traceable(mutate(text="Do not publish"), texts)                      # a boundary moved
    assert checks.traceable(mutate(unit=2), texts)                                     # the wrong location
    assert checks.within_budget(replace(s, budget=999, sections=[(sec, ls * 40) for sec, ls in s.sections]), blocks)
    assert not checks.same(s, replace(s, labels=["Another label"]))                    # a reference label
    assert not checks.same(s, mutate(kind="ocr"))                                      # a marker
    assert not checks.same(s, replace(s, whole=not s.whole))                           # a note


def test_a_line_that_repeats_the_start_of_the_line_before_is_still_found():
    source = "Alpha beta gamma\nAlpha beta gamma delta epsilon zeta\nNext"
    assert checks.whole_unit("Alpha beta gamma delta epsilon zeta", source)


def test_generated_context_cases_from_the_second_handoff():
    """Diagnostic cases (second ClassiFile handoff), checked against the current method: a title repeated on every
    page is taken once and the one conclusion is kept; a line with "only if" is taken whole or not at all; the
    rejected alternative is never shown without the choice made. Generated text: no accuracy claim."""
    from summarease.readable import from_text
    from summarease.summarize import build, source_from_text

    def lines(text, level):
        s = build(source_from_text(from_text(text)), level, "baseline")
        return [l.text for l in s.lines]

    page = "Quarterly Network Review\n\nThe agenda covers routers, switches and links."
    conclusion = "Conclusion: replace the core switch before March because it drops packets under load."
    got = lines("\n\n".join([page] * 6 + [conclusion]), "key")
    assert got.count("Quarterly Network Review") == 1 and conclusion in got
    qualified = "Restoring is safe only if the database is stopped first; otherwise data is corrupted."
    text = ("Backups run every night.\n\n" + qualified + "\n\nThe team chose option B. Option A was considered "
            "first.\n\nLater, option A was rejected because it costs too much.")
    for level in ("brief", "key"):
        got = lines(text, level)
        assert all(l in text.split("\n\n") for l in got)                  # whole source units only
        assert not any("only if" in l and l != qualified for l in got)
        assert not any("rejected" in l for l in got) or any("chose option B" in l for l in got)


def _beds():
    """An invented two-slide deck, laid out as the reader gives a slide PDF: the title among the slide's lines, a
    one-word label over each point, a running header, a page number, a caption and picture text."""
    b = lambda kind, text, unit: Block(kind, text, unit=unit)
    blocks = [b("paragraph", "Garden Club", 2), b("heading", "Benefits of raised beds", 2),
              b("paragraph", "A raised bed has the following benefits:", 2)]
    for label, point in [("Drainage", "water drains away after heavy rain"),
                         ("Warmth", "the soil warms earlier in spring"), ("Access", "less bending is needed to weed"),
                         ("Yield", "crops can be planted closer together")]:
        blocks += [b("heading", label, 2), b("paragraph", "• " + point, 2)]
    blocks += [b("paragraph", "Figure 2.1 A raised bed", 2), b("paragraph", "2", 2),
               b("ocr", "Drainage\nwater drains away after", 2),
               b("paragraph", "Garden Club", 3), b("paragraph", "Soil mix", 3),
               b("paragraph", "equal parts compost and topsoil 3", 3), b("paragraph", "mixed well a week before", 3),
               b("paragraph", "planting", 3), b("paragraph", "Loam Loam holds water well.", 3)]
    return Source(blocks, "slide", True, repeated=frozenset({"Garden Club"}))


def test_exam_points_are_every_point_word_for_word_with_its_label():
    assert exam_sections(_beds()) == [
        ("Benefits of raised beds", ["A raised bed has the following benefits:",
                                     "Drainage: water drains away after heavy rain",
                                     "Warmth: the soil warms earlier in spring",
                                     "Access: less bending is needed to weed",
                                     "Yield: crops can be planted closer together"]),
        ("Slide 3", ["Soil mix", "equal parts compost and topsoil mixed well a week before planting",
                     "Loam: Loam holds water well."])]    # header, number, caption, OCR: out; a table's term set off


def test_exam_points_are_split_where_run_together_whole_where_wrapped_and_a_late_label_goes_first():
    b = lambda kind, text, unit: Block(kind, text, unit=unit)
    blocks = [b("heading", "Soil care", 4), b("paragraph", "➢Mulching:", 4),
              b("paragraph", "▪Keeps the soil moist through the long summer ➢Weeding:", 4),
              b("paragraph", "▪Removes plants that compete with the crop for", 4), b("paragraph", "water and light", 4),
              b("paragraph", "(5) Bed tasks :", 4),                     # drawn above its points, its text came last
              b("heading", "Tools", 5), b("paragraph", "➢Spade ➢Fork ➢Hoe", 5), b("paragraph", "1) Dig 2) Rake", 5),
              b("heading", "Spares", 6), b("paragraph", "➢Spade", 6)]
    assert exam_sections(Source(blocks, "slide", True)) == [
        ("Soil care", ["(5) Bed tasks:", "Mulching:", "Keeps the soil moist through the long summer", "Weeding:",
                       "Removes plants that compete with the crop for water and light"]),
        ("Tools", ["Spade", "Fork", "Hoe", "1) Dig", "2) Rake"]),
        ("Spares", ["Spade"])]                     # the same item under another heading is its own point


def test_exam_puts_a_box_title_above_its_text_as_the_page_draws_it():
    b = lambda kind, text, unit: Block(kind, text, unit=unit)
    blocks = [b("heading", "Soil facts", 5), b("paragraph", "The rate at which water drains away, in litres per hour.", 5),
              b("paragraph", "A loose soil that holds water well.", 5), b("paragraph", "Drainage", 5),
              b("paragraph", "Loam", 5), b("paragraph", "(LM)", 5)]            # stored: texts first, titles last
    places = {5: [("Soil facts", 300, 60, 500), ("Drainage", 70, 170, 245),   # drawn: each title above its text
                  ("The rate at which water drains away, in litres per hour.", 130, 210, 660),
                  ("Loam", 60, 300, 300), ("(LM)", 150, 325, 210), ("A loose soil that holds water well.", 130, 340, 660)]}
    assert exam_sections(Source(blocks, "slide", True, places=places)) == [
        ("Soil facts", ["## Drainage", "The rate at which water drains away, in litres per hour.",
                        "## Loam (LM)", "A loose soil that holds water well."])]
    assert exam_sections(Source(blocks, "slide", True))[0][1][0].startswith("The rate")   # no layout: as stored


def test_exam_reads_a_one_column_page_in_the_order_drawn():
    b = lambda kind, text, unit: Block(kind, text, unit=unit)
    blocks = [b("heading", "Beds (Contd.)", 7), b("paragraph", "Framed beds ➢Boards hold the soil in place.", 7),
              b("heading", "Beds (Contd.)", 8), b("paragraph", "➢Raised beds lift the soil above the path.", 8),
              b("paragraph", "Mulch ➢Keeps the soil moist through the long summer", 8),   # stored before the next,
              b("paragraph", "Some soils are: Loam ➢A loose soil that holds water well and drains.", 8)]   # drawn after
    head = ("Beds (Contd.)", 230, 63, 600)
    places = {7: [head, ("Framed beds", 60, 150, 200), ("Boards hold the soil in place.", 60, 176, 600)],
              8: [head, ("Raised beds lift the soil above the path.", 60, 150, 650), ("Some soils are:", 60, 280, 300),
                  ("Loam", 60, 306, 150), ("A loose soil that holds water well and drains.", 60, 330, 650),
                  ("Mulch", 60, 410, 150), ("Keeps the soil moist through the long summer", 60, 436, 650)]}
    assert exam_sections(Source(blocks, "slide", True, places=places)) == [
        ("Beds (Contd.)", ["## Framed beds", "Boards hold the soil in place."]),
        ("Beds (Contd.)", ["Raised beds lift the soil above the path.",   # the next page's first point: not the
                           "Some soils are:", "## Loam",                  # last title's, so its heading again
                           "A loose soil that holds water well and drains.",
                           "## Mulch", "Keeps the soil moist through the long summer"])]


def test_exam_keeps_a_line_carried_on_under_the_one_before_as_the_page_draws_it():
    b = lambda text: Block("paragraph", text, unit=3)
    blocks = [b("Ways to water:"), b("Drip"), b("A/C"), b("Hose"), b("A/C"),       # labels centred in shapes
              b("The timer will"), b("then open the valve at dawn"),               # a sentence wrapped short
              b("Tools"), b("Rake"), b("Spade")]                                   # a table's column: cells
    places = {3: [("Ways to water:", 60, 100, 400), ("Drip", 80, 200, 160), ("A/C", 110, 217, 130),
                  ("Hose", 250, 200, 330), ("A/C", 280, 217, 300),
                  ("The timer will", 60, 260, 200), ("then open the valve at dawn", 70, 277, 300),
                  ("Tools", 400, 260, 460), ("Rake", 400, 277, 450), ("Spade", 400, 294, 460)]}
    assert exam_sections(Source(blocks, "slide", True, places=places))[0][1] == [
        "Ways to water:", "Drip A/C", "Hose A/C", "The timer will then open the valve at dawn",
        "Tools", "Rake", "Spade"]


def test_a_footer_whose_page_number_changes_is_still_a_footer():
    blocks = [Block("paragraph", f"{n}/9 Garden Club", unit=n) for n in range(1, 10)]
    blocks += [Block("paragraph", "Plant 3 rows of beans", unit=2), Block("paragraph", "Plant 4 rows of peas", unit=3)]
    assert _numbered(blocks, 9) == frozenset({"/ Garden Club"})          # the rows of beans are on 2 pages only
    moved = [Block("paragraph", f"{n} Garden Club" if n % 3 else f"Garden Club {n}", unit=n) for n in range(1, 10)]
    assert _numbered(moved, 9) == frozenset({"Garden Club"})             # its number before or after it: one footer
