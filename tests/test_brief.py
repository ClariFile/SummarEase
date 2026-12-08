"""The AI brief (records 1.0, 1.1): written from the Detailed lines whatever the level, grounded on them, by a model
in its own process that reads each document once and sends its words as they come; bounded in time; refusing a
tampered model; never logging document text. The real 2.6 GB model is never loaded here: onnxruntime_genai is faked,
and brief.serve (the model's process) runs in a thread."""
import logging
import sys
import threading
import time
import types
from multiprocessing import Pipe

import pytest

from summarease import brief, present
from summarease import tokens as tk
from summarease.readable import from_text
from summarease.summarize import BRIEF_INPUT_WORDS, brief_source, source_from_text, summarize

TEXT = ("The committee met and read the minutes. The survey found that remote staff are more satisfied but less "
        "connected. The committee recommends two in-office days a week. A follow-up survey will run in six months.")


def src_of(text=TEXT):
    return source_from_text(from_text(text))


# -- what the brief is written from ---------------------------------------------------------------------------
def test_the_brief_is_written_from_the_detailed_lines_whatever_the_level():
    src = src_of()
    assert [l.id for l in brief_source(src)] == [l.id for l in summarize(src, "detailed").lines]


def test_a_document_too_short_for_brief_still_gets_lines_to_write_from():
    one = ("The committee recommends that each team choose two fixed in-office days every week so that the "
           "satisfaction gains of remote work are kept while the weaker team connection reported in the survey is "
           "rebuilt over the next six months.")
    src = src_of(one)
    assert summarize(src, "brief").empty == "none_fit"          # word for word, Brief has no line that fits
    assert [l.text for l in brief_source(src)] == [" ".join(one.split())]


def test_a_long_document_gives_its_best_lines_within_the_cap_in_document_order():
    paras = [f"Topic {i} matters because the survey of remote staff found connection {i} weaker than before." for i in
             range(120)]
    src = src_of("\n\n".join(paras))
    lines = brief_source(src)
    detailed = {l.id for l in summarize(src, "detailed").lines}
    assert sum(len(l.text.split()) for l in lines) <= BRIEF_INPUT_WORDS
    assert lines and {l.id for l in lines} <= detailed and [l.id for l in lines] == sorted(l.id for l in lines)


def test_the_prompt_holds_only_the_lines_and_forbids_invention():
    lines = brief_source(src_of())
    p = brief.prefix_for(lines)
    assert all(l.text in p for l in lines)
    assert "ONLY the information in the points" in p and "do not add facts" in p
    assert brief.suffix_for("brief") != brief.suffix_for("key")         # the level sets the length
    assert "your own words" in brief.suffix_for("key")                  # casual, the default
    assert brief.MAX_NEW["brief"] < brief.MAX_NEW["key"] < brief.MAX_NEW["detailed"] < brief.MAX_NEW["comprehensive"]


# -- the model's process, with a fake model -------------------------------------------------------------------
class FakeTok:
    def encode(self, text):
        return list(range(len(text.split())))

    def create_stream(self):
        return types.SimpleNamespace(decode=lambda t: f"w{t} ")


class FakeGenerator:
    words = 5
    read = []          # every token appended, across generators: what the model was given to read

    def __init__(self, model, params):
        self.n, self.limit = 0, None

    def append_tokens(self, ids):
        FakeGenerator.read.append(len(ids))
        self.limit = self.n + self.words

    def rewind_to(self, n):
        self.n = 0              # back to the end of the document's lines: what was written for a level is gone

    def is_done(self):
        return self.n >= self.limit

    def generate_next_token(self):
        self.n += 1
        time.sleep(0.01)

    def get_next_tokens(self):
        return [self.n]


@pytest.fixture
def served(monkeypatch):
    """brief.serve in a thread with a fake model: returns (send, receive-until)."""
    fake = types.ModuleType("onnxruntime_genai")
    fake.GeneratorParams = lambda model: types.SimpleNamespace(set_search_options=lambda **k: None)
    fake.Generator = FakeGenerator
    monkeypatch.setitem(sys.modules, "onnxruntime_genai", fake)
    monkeypatch.setattr(brief, "available", lambda: True)
    monkeypatch.setattr(brief, "engine", lambda: ("model", FakeTok()))
    FakeGenerator.words, FakeGenerator.read = 5, []
    parent, child = Pipe()
    t = threading.Thread(target=brief.serve, args=(child,), daemon=True)
    t.start()

    def until(kind, timeout=10):
        out, end = [], time.monotonic() + timeout
        while time.monotonic() < end:
            if parent.poll(0.05):
                out.append(parent.recv())
                if out[-1][0] == kind:
                    return out
        raise AssertionError(f"no {kind}: {out}")

    yield parent.send, until
    parent.send(("stop",))
    t.join(2)


def test_the_process_reads_a_document_once_then_writes_each_level_from_it(served):
    send, until = served
    send(("prepare", 1, src_of()))
    got = until("prepared")
    assert got[0][0] == "lines" and got[0][2] == brief_source(src_of())
    for rid, level in ((1, "brief"), (2, "key")):
        send(("write", rid, 1, level))
        got = until("done")
        assert [m[2] for m in got if m[0] == "chunk"] == [f"w{i} " for i in range(1, 6)]   # word by word, as written
        assert all(m[1] == rid for m in got)


def test_past_its_length_a_brief_finishes_its_sentence_then_stops(served, monkeypatch):
    send, until = served
    monkeypatch.setattr(brief, "MAX_NEW", {"key": 5})
    monkeypatch.setattr(FakeTok, "create_stream", lambda self: types.SimpleNamespace(
        decode=lambda t: f" w{t}" + ("." if t % 4 == 0 else "")))         # a sentence ends every 4 words
    FakeGenerator.words = 400
    send(("prepare", 1, src_of()))
    until("prepared")
    send(("write", 1, 1, "key"))
    text = "".join(m[2] for m in until("done") if m[0] == "chunk")
    assert text == " w1 w2 w3 w4. w5 w6 w7 w8."                         # not cut at w5: on to the sentence's end


def test_a_brief_cut_by_the_hard_limit_loses_only_its_unfinished_sentence():
    assert brief.whole_sentences("It covers routing. It covers forwarding, with a focus on the role of the") ==         "It covers routing."
    assert brief.whole_sentences("Version 3.5 is out.") == "Version 3.5 is out."
    assert brief.whole_sentences("one unfinished thought") == "one unfinished thought"   # nothing else to show


def test_the_style_is_read_with_each_brief(served, monkeypatch):
    send, until = served
    asked = []
    monkeypatch.setattr(brief, "suffix_for", lambda level, style="casual": asked.append((level, style)) or "go")
    send(("prepare", 1, src_of()))
    until("prepared")
    send(("write", 1, 1, "key", "exam"))
    until("done")
    send(("write", 2, 1, "key"))                                        # an older caller: casual
    until("done")
    assert asked == [("key", "exam"), ("key", "casual")]


# -- Exam: every point, as a near-exact note -------------------------------------------------------------------
def test_an_exam_note_is_near_exact_simpler_and_kept_only_if_it_keeps_the_point():
    point = "Loam: Loam holds water well and is also exceptionally easy to dig."
    for note in ["Loam: Loam holds water well and is easy to dig.",               # filler dropped
                 "Loam: Loam holds water well and is very easy to dig.",          # a simpler word
                 "Loam: holds water well and is simple to dig"]:                  # shorter, a word swapped
        assert brief.settle([point], [note]) == [note.rstrip(".") + "."]
    for note in ["Loam keeps moisture and digs easily.",                         # reworded: label and words lost
                 "Loam: Loam is a rich soil, holds water, drains, and feeds roots well.",   # new content
                 "Loam: Loam holds water well and is also exceptionally easy to dig in every season."]:  # longer
        assert brief.settle([point], [note]) == [point]
    clay = "Clay does not drain very well in the NPK beds."
    for note in ["Clay drains very well in the NPK beds.",                       # its "not" lost
                 "Clay does not drain well in the beds.",                        # its name lost
                 "Clay does not drain well in 2 NPK beds.",                      # a number added
                 "Clay can not drain well in the NPK beds."]:                    # a "can" added
        assert brief.settle([clay], [note]) == [clay]
    assert brief.settle([clay], ["Clay does not drain well in NPK beds."]) == ["Clay does not drain well in NPK beds."]
    quiz = "(1) Two kinds of soil: clay soil and _____ soil."
    assert brief.settle([quiz], ["(1) Two kinds of soil: clay soil and sandy soil."]) == [quiz]   # never filled in
    bed = "Raised beds should be filled with a rich mixture of compost and topsoil."
    assert brief.settle([bed], ["Raised beds should be filled with a rich mix of compost and topsoil.",
                                "Raised beds should be filled with rich compost and topsoil."]) == [
        "Raised beds should be filled with rich compost and topsoil."]      # the point written back, then its note
    assert brief.settle([bed], ["Raised beds should be filled with rich compost and topsoil info."]) == [bed]   # a short form
    assert brief.settle([point, clay], ["Clay does not drain well in NPK beds."]) == [
        point, "Clay does not drain well in NPK beds."]
    # every point once, in order: one the model left out comes back word for word


def test_exam_is_written_point_by_point_and_needs_no_reading(served, monkeypatch):
    send, until = served
    said = ["Note: Clay", " drains", " badly", " in", " winter.", "\n", "Sand", " drains", " fast", " and", " warms",
            " early", "\n"]
    monkeypatch.setattr(FakeTok, "create_stream", lambda self: types.SimpleNamespace(
        decode=lambda t: said[t - 1] if t <= len(said) else ""))
    FakeGenerator.words = len(said)
    points = ["Loam", "Clay does not drain very well in winter.", "Sand drains fast and warms up early."]
    send(("exam", 1, [("Soil", points)]))                                # no reading of the document needed
    text = "".join(m[2] for m in until("done") if m[0] == "chunk")
    assert text == ("# Soil\nLoam\nClay does not drain very well in winter.\nSand drains fast and warms early.")
    # a term alone is not sent; the note that lost "not": word for word; "Note:" is not part of a note


def test_a_new_document_or_cancel_stops_a_brief_being_written(served):
    send, until = served
    FakeGenerator.words = 400
    send(("prepare", 1, src_of()))
    until("prepared")
    send(("write", 1, 1, "comprehensive"))
    until("chunk")
    send(("cancel",))
    got = until("done")
    assert len([m for m in got if m[0] == "chunk"]) < 50
    send(("write", 2, 1, "key"))
    until("chunk")
    send(("prepare", 2, src_of("A different invented document about rivers and the bridges over them.")))
    got = until("prepared")
    assert ("done", 2) in got and len([m for m in got if m[0] == "chunk"]) < 50


def test_a_brief_for_a_document_not_read_is_refused(served):
    send, until = served
    send(("write", 7, 99, "key"))
    assert until("failed")[-1] == ("failed", 7, "the document's lines aren't ready")


def test_a_missing_or_tampered_model_is_reported_and_never_run(served, monkeypatch):
    send, until = served
    monkeypatch.setattr(brief, "available", lambda: False)
    send(("prepare", 1, src_of()))
    assert until("missing") == [("missing",)]


def test_a_tampered_model_file_is_refused(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(brief, "MODELS", tmp_path)
    brief.available.cache_clear()
    assert not brief.available() and not brief.installed()
    name = next(iter(brief.DIGESTS))
    (tmp_path / name).write_bytes(b"not the real model")
    with caplog.at_level(logging.WARNING):
        assert not brief._ok(name)
    assert name in caplog.text and "not the real model" not in caplog.text   # names the file, never its bytes
    brief.available.cache_clear()


def test_an_error_in_the_model_logs_its_type_never_the_text(served, monkeypatch, caplog):
    send, until = served

    def boom(*a):
        raise RuntimeError("SECRET document words")
    monkeypatch.setattr(FakeGenerator, "append_tokens", boom)
    with caplog.at_level(logging.INFO):
        send(("prepare", 1, src_of()))
        got = until("failed")
    assert got[-1] == ("failed", None, "error in the AI (RuntimeError)")
    assert "SECRET" not in caplog.text and "committee" not in caplog.text


# -- the window's handle: bounded ---------------------------------------------------------------------------
def silent(conn):
    """A model process that never answers."""
    while True:
        conn.recv()


def crash(conn):
    raise SystemExit(3)


def test_a_brief_past_its_time_limit_is_stopped(monkeypatch):
    monkeypatch.setattr(brief, "WRITE_LIMIT", 0.5)
    e = brief.Engine(target=silent)
    rid = e.write(1, "key")
    end, got = time.monotonic() + 30, []
    while not got and time.monotonic() < end:
        got = e.poll()
        time.sleep(0.05)
    assert got == [("failed", rid, brief.TIMED_OUT)] and e.proc is None and not e.active


def test_a_process_that_dies_is_reported():
    e = brief.Engine(target=crash)
    rid = e.write(1, "key")
    end, got = time.monotonic() + 30, []
    while not got and time.monotonic() < end:
        got = e.poll()
        time.sleep(0.05)
    assert got == [("failed", rid, brief.STOPPED)] and e.proc is None
    e.close()


# -- shown ------------------------------------------------------------------------------------------------------
def test_the_brief_comes_first_then_its_lines_on_request_then_the_level_word_for_word():
    s = summarize(src_of(), "key")
    s.brief_lines = brief_source(src_of())
    s.brief_text = "Remote staff are happier but less connected, so two office days a week are proposed."
    t = tk.THEMES["light"]
    closed = present.to_html(s, t)
    assert "two office days a week" in closed and "Written by AI" in closed and present.BRIEF_LINES in closed
    assert "Key points, word for word" in closed and all(l.text in closed for l in s.lines)
    opened = present.to_html(s, t, brief_open=True)
    assert all(f'href="#l{l.id}"' in opened for l in s.brief_lines)    # each line it used, with its reference
    assert "Hide them" in opened


def test_the_brief_box_offers_copy_and_the_two_styles():
    s = summarize(src_of(), "key")
    s.brief_lines = brief_source(src_of())
    s.brief_text = "Remote staff are happier but less connected."
    t = tk.THEMES["light"]
    casual = present.to_html(s, t, brief_style="casual")
    assert f'href="{present.COPY_BRIEF}"' in casual and "Casual" in casual and "Written by AI" in casual
    exam = present.to_html(s, t, brief_style="exam", copied=True)
    assert "AI EXAM NOTES" in exam and "rewritten by AI as shorter notes" in exam and "Copied" in exam
    s.brief_text = "# Soil\nBeds:\nLoam holds water.\n## Tools\nA spade digs."
    exam = present.to_html(s, t, brief_style="exam")
    assert "# " not in exam and ">Soil</p>" in exam and ">Beds:</p>" in exam      # headings and a label: no bullet
    assert "<td>Loam holds water.</td>" in exam and "<td>A spade digs.</td>" in exam  # points: bullets
    assert ">Tools</p>" in exam and exam.count(f"margin-left:{tk.GROUP}px") == 2   # a title, a label: points set in
    writing = present.to_html(s, t, brief_status="Writing…", brief_style="casual")
    assert present.COPY_BRIEF not in writing                            # nothing half-written is copied


def test_while_it_is_written_the_summary_says_so():
    s = summarize(src_of(), "brief")
    html = present.to_html(s, tk.THEMES["light"], brief_status="The AI is still reading the document; the brief follows.")
    assert "still reading the document" in html and "Brief, word for word" in html
