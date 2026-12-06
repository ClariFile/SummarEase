"""The AI brief (record 1.0): a small local model rewrites the summary's own lines into prose, offline, grounded on
those lines and told to invent nothing; the lines stay on screen; a tampered model is refused; no document text is
logged; a brief failure never loses the summary. The real 2.6 GB model is never loaded here: generation is faked."""
import logging
import socket

import pytest

from summarease import brief, present
from summarease import tokens as tk
from summarease.readable import from_text
from summarease.summarize import source_from_text, summarize

TEXT = ("The committee met and read the minutes. The survey found that remote staff are more satisfied but less "
        "connected. The committee recommends two in-office days a week. A follow-up survey will run in six months.")


def a_summary(level="key"):
    return summarize(source_from_text(from_text(TEXT)), level)


def test_the_prompt_is_grounded_on_the_lines_and_forbids_invention():
    s = a_summary()
    p = brief.prompt_for(s)
    assert s.lines and all(l.text in p for l in s.lines)        # only the summary's own lines are given
    assert "ONLY the information in the points" in p and "do not add facts" in p
    assert "your own words" in p


def test_write_runs_the_grounded_prompt_through_the_engine(monkeypatch):
    seen = {}

    def fake_run(m, t, prompt):
        seen["prompt"] = prompt
        return "A prose brief."
    monkeypatch.setattr(brief, "available", lambda: True)
    monkeypatch.setattr(brief, "engine", lambda: ("model", "tok"))
    monkeypatch.setattr(brief, "_run", fake_run)
    s = a_summary()
    assert brief.write(s) == "A prose brief."
    assert seen["prompt"] == brief.prompt_for(s)


def test_write_is_empty_without_a_model(monkeypatch):
    monkeypatch.setattr(brief, "available", lambda: False)
    assert brief.write(a_summary()) == ""


def test_write_is_empty_when_there_are_no_lines(monkeypatch):
    monkeypatch.setattr(brief, "available", lambda: True)
    assert brief.write(summarize(source_from_text(from_text(".")), "key")) == ""   # nothing a summary can use


def test_a_tampered_or_missing_model_is_refused(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(brief, "MODELS", tmp_path)
    brief.available.cache_clear()
    assert not brief.available()                               # files missing
    name = next(iter(brief.DIGESTS))
    (tmp_path / name).write_bytes(b"not the real model")
    with caplog.at_level(logging.WARNING):
        assert not brief._ok(name)                             # present but wrong bytes
    assert name in caplog.text and "not the real model" not in caplog.text   # names the file, never its bytes
    brief.available.cache_clear()


def test_off_returns_the_lines_only():
    s = brief.summarize_with_brief(source_from_text(from_text(TEXT)), "key", False)
    assert s.brief_text == "" and s.lines


def test_on_adds_the_brief(monkeypatch):
    monkeypatch.setattr(brief, "write", lambda s: "A prose brief.")
    s = brief.summarize_with_brief(source_from_text(from_text(TEXT)), "key", True)
    assert s.brief_text == "A prose brief." and s.lines


def test_a_brief_failure_keeps_the_summary(monkeypatch, caplog):
    def boom(s):
        raise RuntimeError("secret model detail")
    monkeypatch.setattr(brief, "write", boom)
    with caplog.at_level(logging.INFO):
        s = brief.summarize_with_brief(source_from_text(from_text(TEXT)), "key", True)
    assert s.brief_text == "" and s.lines                      # the extractive summary survives
    assert "secret model detail" not in caplog.text and "RuntimeError" in caplog.text   # type only


def test_no_document_text_in_logs(monkeypatch, caplog):
    monkeypatch.setattr(brief, "write", lambda s: "SENSITIVE BRIEF PROSE")
    with caplog.at_level(logging.DEBUG):
        brief.summarize_with_brief(source_from_text(from_text(TEXT)), "key", True)
    assert "SENSITIVE BRIEF PROSE" not in caplog.text and "committee" not in caplog.text


def test_the_brief_makes_no_network_call(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", lambda *a, **k: pytest.fail("the brief went to the network"))
    monkeypatch.setattr(brief, "available", lambda: True)
    monkeypatch.setattr(brief, "engine", lambda: ("model", "tok"))
    monkeypatch.setattr(brief, "_run", lambda m, t, p: "offline brief")
    assert brief.write(a_summary()) == "offline brief"


def test_present_shows_the_brief_and_keeps_the_lines():
    s = a_summary()
    s.brief_text = "Remote staff are happier but less connected, so two office days a week are proposed."
    html = present.to_html(s, tk.THEMES["light"])
    assert "two office days a week" in html                    # the brief prose is shown
    assert "Written by AI" in html                             # marked as AI-written (disclosure)
    assert all(l.text in html for l in s.lines)                # the source lines stay, for checking
