"""OCR lines the copied reader's junk filter dropped, put back when they are plainly not junk (owner, 2026-12-06).

The filter (reader/ocr.py, pinned) keeps a line when most of its tokens look like words. An email address, a web
address, a code such as "A-17" or a number with a symbol ("$12.50", "+95") is none of those, so a correctly read
line such as "Contact: plots@example.org" was thrown away. Here a dropped line comes back when every token is a word
(the reader's own test), a number, an email, a web address or a code, and at least one is one of the last four. Only
pictures in which the filter kept some text are looked at: a picture it judged all junk (a photograph, a decoration)
stays as it was. The lines stay OCR text, in the reader's order. The pinned files are unchanged; the same rule is
proposed upstream for ClassiFile's reader, and this module goes when a reader tag carries it.
"""
import re

from .reader.ocr import _EDGE_PUNCT, _wordlike

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
WEB = re.compile(r"(https?://)?[\w-]+(\.[\w-]+)*\.[a-z]{2,6}(/\S*)?")    # lowercase ending: "Feevemiags.oF" is noise
NUMBER = re.compile(r"[$€£¥#+(]?\d[\d.,:/-]*%?\)?")
MERIDIEM = re.compile(r"[AaPp]\.?[Mm]\.?")                             # the PM of "11:34 PM"
CODE = re.compile(r"[A-Za-z]{1,4}[-/]?\d+[A-Za-z]?([-/]\d+)*|\d+[-/][A-Za-z]{1,4}")


def structured(token):
    t = token.strip(_EDGE_PUNCT)
    return bool(t) and any(p.fullmatch(t) for p in (EMAIL, WEB, NUMBER, CODE, MERIDIEM))


def plausible(line):
    """A line the filter dropped that is plainly text: every token a word or a structured token, at least one
    structured, and more than a lone short token."""
    tokens = [t for t in line.split() if t.strip(_EDGE_PUNCT)]
    if not tokens or not any(map(structured, tokens)) or not all(_wordlike(t) or structured(t) for t in tokens):
        return False
    return len(tokens) > 1 or len(tokens[0].strip(_EDGE_PUNCT)) >= 4


def readmit(record):
    """Put plausible dropped lines back into each unit's OCR text, in place; returns the record."""
    if record is None:
        return record
    for u in record.units:
        if not u.ocr_layout or not u.ocr_text:
            continue
        added = 0
        texts = []
        for picture in u.ocr_layout:
            lines = [l for b in picture["blocks"] for l in b["lines"]]
            if not any(l.get("kept") for l in lines):
                continue                # judged all junk: left alone
            for l in lines:
                if not l.get("kept") and plausible(l["text"]):
                    l["kept"] = True
                    added += len("".join(l["text"].split()))
            texts.append("\n".join(" ".join(l["text"].split()) for l in lines if l.get("kept")))
        if added:
            u.ocr_text = "\n".join(t for t in texts if t) or None
            u.ocr_discarded_chars = max(0, (u.ocr_discarded_chars or 0) - added)
    return record
