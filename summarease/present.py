"""How a summary is shown, copied and exported. One list of paragraphs feeds all three, so Copy, the PDF and the
Word file say the same thing as the screen: each line word for word, then where it comes from, OCR and speaker notes
marked, and what couldn't be read."""
from html import escape

from . import tokens as tk
from .readable import DETAILS, LIST_MARK
from .summarize import LABEL_WORDS, LEVEL_NAMES, TITLE

NOTE = "Every line is taken word for word from the document; the reference after it says where."
BRIEF_LINES = "#brief-lines"     # the link that shows or hides the lines an AI brief was written from
BRIEF_NOTE = ("Written by AI from {n} of the document’s own lines, in the model’s words, not the document’s. It can "
              "occasionally rephrase something inexactly: check it against those lines, the extracted text and the "
              "original.")
EXAM_NOTE = ("Every point of the document, rewritten by AI as shorter notes close to the document's wording, some "
             "words made simpler. A note is kept only if it keeps its point's label, names, numbers and 'not', adds "
             "none, keeps half its point's words and brings in few new ones; otherwise the point is shown word for "
             "word, as is a point the AI left out.")
COPY_BRIEF = "#copy-brief"       # the AI box's Copy
STYLE_NAMES = {"casual": "Casual", "exam": "Exam"}
COPIED_HEAD = "AI brief ({style}, {level}), written by AI from the document's own lines; check it against them."
COPIED_EXAM = "Exam notes: every point of the document, shortened by AI close to the document's wording."
LINK_CHARS = 32     # a section name used as a reference is shortened beyond this
EMPTY = {
    "no_text": "No text was read from this document, so there is nothing to summarize.",
    "unusable": "The readable text has no sentence, bullet or line a summary can use. It is all in the Source.",
    "none_fit": "No whole line fits this level's length, and lines are never cut short. A higher level may show more.",
}
WHOLE = "This document is short, so this level shows every line it can use."
TABLES = "Tables are not summarized; they are in the Source."
SOURCE_TITLE = "Readable text"
SOURCE_NOTE = "The document's words as SummarEase read them, laid out for reading. Nothing is reworded."


def where(summary, line):
    """The reference shown after a line: its page or slide, or its section."""
    if summary.unit == "page":
        return f"p. {line.unit}"
    if summary.unit == "slide":
        return f"slide {line.unit}"
    label = summary.labels[line.section]
    return label if len(label) <= LINK_CHARS else label[:LINK_CHARS - 1].rstrip() + "…"


def mark(summary, line):
    """SummarEase's own mark for a line that is not the document's main text, or ""."""
    if line.kind == "ocr":
        return "OCR"
    if line.kind == "note":
        return "Speaker notes"
    if line.unit in summary.hidden:
        return "Hidden slide"
    return ""


def notes(summary):
    """SummarEase's notes about this summary, in order: why it is empty, what it leaves out, a short document."""
    out = [EMPTY[summary.empty]] if summary.empty else []
    if summary.omitted:
        n = len(summary.omitted)
        out.append(f"{n} section{'s' * (n > 1)} didn't fit this level's length: "
                   + "; ".join(omitted_name(summary, i, u) for i, u in summary.omitted) + ".")
    if summary.whole:
        out.append(WHOLE)
    if summary.tables:
        out.append(TABLES)
    return out


def omitted_name(summary, section, unit):
    label = summary.labels[section]
    return label if summary.unit not in ("page", "slide") else f"{label} ({'p.' if summary.unit == 'page' else 'slide'} {unit})"


def paragraphs(summary):
    """[(style, text)] in reading order. Styles: title, note, gap, section, item. The document's words are in the
    section and item texts; everything else is SummarEase's."""
    out = [("title", f"{LEVEL_NAMES[summary.level]} summary"), ("note", NOTE)]
    if summary.gaps:
        out.append(("gap", gap_line(summary)))
        out += [("gap", detail) for _, detail in summary.gaps]
    out += [("note", n) for n in notes(summary)]
    for section, lines in summary.sections:
        head = section.heading if section.heading in lines else None
        if summary.level in ("detailed", "comprehensive"):
            out.append(("section", f"{head.text} ({where(summary, head)})" if head
                        else f"{summary.labels[lines[0].section]}"))
        for l in lines:
            if l is head:
                continue
            m = mark(summary, l)
            out.append(("item", f"{bullet(l)}{'[' + m + '] ' if m else ''}{l.text} ({where(summary, l)})"))
    return out


def bullet(line):
    """SummarEase's bullet, unless the line already starts with the document's own list mark."""
    return "" if LIST_MARK.match(line.text) else "• "


def gap_line(summary):
    n = len(summary.gaps)
    unit = summary.unit if summary.unit in ("page", "slide") else "place"
    return f"Some pictures couldn't be read: {n} {unit}{'s' * (n > 1)}."


def as_text(summary_or_paras):
    """For Copy: plain text, one paragraph per line, of a summary or of [(style, text)]."""
    paras = summary_or_paras if isinstance(summary_or_paras, list) else paragraphs(summary_or_paras)
    return "\n".join(t for _, t in paras) + "\n"


def source_paragraphs(blocks):
    """The readable text (record C5, C14) as [(style, text)] for Copy and Export: every word of the view, in its
    order, with SummarEase's own labels and marks. A table row's cells are joined by " | " (layout only)."""
    out = [("title", SOURCE_TITLE), ("note", SOURCE_NOTE)]
    for b in blocks:
        if b.kind == "gaps":
            out += [("gap", b.text)] + [("gap", d) for _, d in b.rows]
        elif b.kind in ("label", "note", "gap"):
            out.append((b.kind, b.text))
        elif b.kind in ("title", "heading"):
            out.append(("section", b.text))
        elif b.kind == "list":
            out += [("item", f"{'' if LIST_MARK.match(i) else '• '}{i}") for i in b.rows]
        elif b.kind == "table":
            out += [("body", " | ".join(r)) for r in b.rows]
        else:   # paragraph, lines, ocr, notes: a line break in the reader's text starts a new paragraph
            out += [("body", line) for line in b.text.split("\n") if line.strip()]
    return out


def exam_label(line):
    """An Exam line that labels the points under it: a box's title ("## Mulching") or a label ("Mulching:")."""
    return line.startswith(TITLE) or line.endswith(":") and len(line.split()) <= LABEL_WORDS


def to_html(summary, t, details=False, brief_open=False, brief_status="", brief_style=None, copied=False):
    """The summary pane: each line with a link to where it comes from ("#l<line id>": that line in the Source pane).
    With an AI brief (or one being written: brief_status says so until its first words), the brief comes first, then
    the link to the lines it was written from (shown when brief_open), then the level's lines, word for word.
    brief_style: "casual" or "exam", named in the brief's caption (None: not named); copied: Copy just ran."""
    link = lambda l: (f' <a href="#l{l.id}" style="color:{t["link"]}; font-size:{tk.TEXT_CAPTION}px; '
                      f'text-decoration:none;">{escape(where(summary, l)).replace(" ", "&nbsp;")}</a>')   # never split "p. 3"
    tag = lambda l: (f'<span style="color:{t["secondary"]}; font-size:{tk.TEXT_CAPTION}px;">{escape(mark(summary, l))}'
                     f'</span> ' if mark(summary, l) else "")
    out = [f'<body style="font-family:\'{tk.FONT}\'; font-size:{tk.TEXT_READING}px; color:{t["text"]};">']
    small = f'color:{t["secondary"]}; font-size:{tk.TEXT_SECONDARY}px;'
    if summary.brief_text or brief_status:
        # the brief in its own box, so it is never taken for the document's words; its lines one click away
        quiet = f'color:{t["secondary"]}; font-size:{tk.TEXT_CAPTION}px;'
        exam = brief_style == "exam"
        a = lambda href, text: f'<a href="{href}" style="color:{t["link"]}; text-decoration:none;">{text}</a>'
        switch = (f'<span style="color:{t["text"]};">{STYLE_NAMES[brief_style]}</span>'
                  if brief_style in STYLE_NAMES else "")       # the style it was written in; switched above the box
        copy = ("Copied" if copied else a(COPY_BRIEF, "Copy")) if summary.brief_text and not brief_status else ""
        caption = (f'<table width="100%" cellspacing="0" cellpadding="0" style="margin-bottom:{tk.RELATED}px; {quiet}">'
                   f'<tr><td><span style="font-weight:{tk.WEIGHT_STRONG}; letter-spacing:{tk.SPACED}px;">'
                   f'{"AI EXAM NOTES" if exam else "AI BRIEF"}</span>'
                   f'{" &nbsp;·&nbsp; " + switch if switch and not exam else ""}</td>'
                   f'<td align="right">{copy}</td></tr></table>')
        inner, under = [caption], False
        for p in summary.brief_text.split("\n"):
            if not p.strip():
                continue
            if not exam:
                inner.append(f'<p style="margin-top:0; margin-bottom:{tk.RELATED}px;">{escape(p)}</p>')
            elif p.startswith("# "):                # Exam notes: "# " starts a section heading
                inner.append(f'<p style="margin-top:{tk.GROUP}px; margin-bottom:{tk.TIGHT}px; '
                             f'font-size:{tk.TEXT_HEADING}px; font-weight:{tk.WEIGHT_STRONG};">{escape(p[2:])}</p>')
                under = False
            elif exam_label(p):                     # a label ("Mulching:"): its points follow, set in under it
                inner.append(f'<p style="margin-top:{tk.TIGHT}px; margin-bottom:{tk.TIGHT}px; '
                             f'font-weight:{tk.WEIGHT_STRONG};">{escape(p.removeprefix(TITLE))}</p>')
                under = True
            else:                                   # a point
                inner.append(f'<table cellspacing="0" cellpadding="0" style="margin-top:0; '
                             f'margin-bottom:{tk.TIGHT + 2}px; margin-left:{tk.GROUP if under else 0}px;"><tr>'
                             f'<td width="{tk.GROUP}">•</td><td>{escape(p)}</td></tr></table>')
        if brief_status:
            inner.append(f'<p style="margin-top:0; margin-bottom:{tk.RELATED}px; {small}"><i>{escape(brief_status)}</i></p>')
        n = len(summary.brief_lines)
        if exam:
            inner.append(f'<p style="margin-top:{tk.TIGHT}px; margin-bottom:0; {small}">'
                         f'{escape(EXAM_NOTE)}</p>')
        elif n:
            toggle = "Hide them" if brief_open else "Show them"
            inner.append(f'<p style="margin-top:{tk.TIGHT}px; margin-bottom:0; {small}">'
                         f'{escape(BRIEF_NOTE.format(n=f"{n} line" + "s" * (n != 1)))} '
                         f'<a href="{BRIEF_LINES}" style="color:{t["link"]};">{toggle}</a></p>')
        if brief_open:
            inner += [f'<table cellspacing="0" cellpadding="0" style="margin-top:{tk.RELATED}px; margin-bottom:0; '
                      f'{small}"><tr><td width="{tk.GROUP}">'
                      f'{"§" if l.kind == "heading" else "•"}</td><td>{escape(l.text)}{link(l)}</td></tr></table>'
                      for l in summary.brief_lines]
        out.append(f'<table width="100%" cellspacing="0" cellpadding="{tk.GROUP}" border="{tk.HAIR}" '
                   f'style="border-collapse:collapse; border-style:solid; border-color:{t["divider"]}; '
                   f'margin-bottom:{tk.GROUP}px;" bgcolor="{t["window"]}"><tr><td>{"".join(inner)}</td></tr></table>')
        out.append(f'<p style="margin-top:{tk.RELATED}px; margin-bottom:{tk.RELATED}px; font-weight:{tk.WEIGHT_STRONG};">'
                   f'{escape(LEVEL_NAMES[summary.level])}, word for word from the document</p>')
    if summary.gaps:
        toggle = "Hide details" if details else "Show details"
        out.append(f'<p style="margin-top:0; margin-bottom:{tk.RELATED}px; color:{t["amber"]}; '
                   f'font-size:{tk.TEXT_SECONDARY}px;">{escape(gap_line(summary))} '
                   f'<a href="{DETAILS}" style="color:{t["link"]};">{toggle}</a></p>')
        if details:
            out.append(f'<ul style="margin-top:0; margin-bottom:{tk.GROUP}px; color:{t["secondary"]}; '
                       f'font-size:{tk.TEXT_SECONDARY}px;">' + "".join(
                           f'<li><a href="#u{u}" style="color:{t["link"]};">{escape(d)}</a></li>' for u, d in summary.gaps)
                       + "</ul>")
    note = f'<p style="margin-top:0; margin-bottom:{tk.RELATED}px; color:{t["secondary"]}; font-size:{tk.TEXT_SECONDARY}px;">'
    for n in notes(summary):
        if summary.omitted and n.startswith(f"{len(summary.omitted)} section"):
            n = escape(n.split(": ", 1)[0]) + ": " + "; ".join(
                f'<a href="#u{u}" style="color:{t["link"]};">{escape(omitted_name(summary, i, u))}</a>'
                for i, u in summary.omitted) + "."
        else:
            n = escape(n)
        out.append(note + n + "</p>")
    sectioned = summary.level in ("detailed", "comprehensive")
    for section, lines in summary.sections:
        head = section.heading if section.heading in lines else None
        if sectioned:
            first = head or lines[0]
            text = escape(head.text) if head else (f'<span style="color:{t["secondary"]};">'
                                                    f'{escape(summary.labels[first.section])}</span>')
            out.append(f'<p style="margin-top:{tk.GROUP}px; margin-bottom:{tk.TIGHT}px; '
                       f'font-weight:{tk.WEIGHT_STRONG};">{tag(first) if head else ""}{text}{link(first)}</p>')
        items = [l for l in lines if l is not head]
        if items:
            # A row per line: the bullet in its own column, so a wrapped line lines up with its first word.
            out += [f'<table cellspacing="0" cellpadding="0" style="margin-top:0; margin-bottom:{tk.TIGHT + 2}px; '
                    f'margin-left:{tk.PAD}px;"><tr><td width="{tk.GROUP}">{escape(bullet(l).strip())}</td><td>{tag(l)}'
                    + (f"<i>{escape(l.text)}</i>" if l.kind == "ocr" else escape(l.text)) + f"{link(l)}</td></tr></table>"
                    for l in items]
    return "".join(out) + "</body>"
