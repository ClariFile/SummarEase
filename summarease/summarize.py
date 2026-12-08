"""Extractive summaries (record C12, C13): every line is a sentence, bullet or line taken word for word from the
document, with its page, slide or section. Nothing is reworded, joined or invented. File names are never seen here:
the input is the readable text only (C7).

Three methods (MILESTONES.md, M2) rank the document's lines; one level builder turns any ranking into the four
nested levels within their budgets, so every method obeys the same rules:
  baseline   the opening lines of the document, or of each section
  structure  slides: titles and bullets, slides chosen by structure (title, agenda and summary slides)
  ranking    prose: sentences scored by how central their words are to this document, near-duplicates removed
"""
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .readable import OWN_KINDS, words

LEVELS = ("brief", "key", "detailed", "comprehensive")
LEVEL_NAMES = {"brief": "Brief", "key": "Key points", "detailed": "Detailed", "comprehensive": "Comprehensive"}
LEVEL_HINTS = {
    "brief": "The main takeaway, in 1 to 3 lines.",
    "key": "The main points, in the document's order.",
    "detailed": "Section by section: each heading with up to 3 lines.",
    "comprehensive": "The fullest useful summary, never a copy of the document.",
}
DEFAULT_LEVEL = "key"
METHODS = ("baseline", "structure", "ranking")

# Length budgets [Default] (record C12), in words of the readable text W: (floor, share of W).
BUDGETS = {"brief": (30, 0.03), "key": (80, 0.10), "detailed": (150, 0.20), "comprehensive": (0, 0.40)}
BRIEF_LINES = 3
KEY_LINES = 12
SECTION_LINES = 3
NEAR_DUPLICATE = 0.6    # ranking: a line sharing this share of its words with a better line is a repeat
OCR_WEIGHT = 0.5        # ranking: OCR text weighs less than native text (C12)
SECTIONS_WITHOUT_HEADINGS = 8   # a document with no headings is cut into about this many page or paragraph ranges
SLIDE_PDF_WORDS = 150   # a PDF whose pages are mostly landscape with at most this many words each is a slide deck
KEY_SLIDE = re.compile(r"\b(summary|conclusions?|key (points|takeaways)|takeaways?|recap|wrap[- ]up|in short)\b", re.I)
GUIDE_SLIDE = re.compile(r"\b(agenda|outline|overview|objectives?|contents|goals?|introduction)\b", re.I)
STOPWORDS = frozenset("""a about above after again all also am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have having he her here
hers him his how i if in into is it its itself just me more most my no nor not now of off on once only or other our
ours out over own same she should so some such than that the their theirs them then there these they this those
through to too under until up very was we were what when where which while who whom why will with would you your
yours""".split())
ABBREVIATIONS = frozenset("""e.g. i.e. etc. vs. dr. mr. mrs. ms. prof. fig. figs. no. al. approx. cf. st. jr. sr. inc.
ltd. co. u.s. p. pp. vol. eq. eqs. ch. sec. ref. refs.""".split())


@dataclass(frozen=True)
class Line:
    id: int          # reading order in the document
    text: str        # word for word from the document (spaces normalized)
    unit: int        # the page, slide, block or pasted paragraph it comes from
    kind: str        # heading | sentence | bullet | ocr | note
    section: int


@dataclass
class Section:
    label: str                   # SummarEase's own label: the unit range ("Pages 3-5"), shown when there is no heading
    heading: Line | None
    lines: list = field(default_factory=list)
    first: int | None = None     # its first and last unit
    last: int | None = None


@dataclass
class Source:
    """What the summarizer needs: the readable blocks and a few facts about the document. No file name."""
    blocks: list
    unit: str                    # page | slide | block | paragraph
    slides: bool
    repeated: frozenset = frozenset()   # headers, footers: lines on at least half the units (spaces normalized)
    template: frozenset = frozenset()   # the reader's template lines, digits as # ("Page # of #")
    hidden: frozenset = frozenset()     # hidden slides: like speaker notes, shown only at Comprehensive
    numbered: frozenset = frozenset()   # lines on half the units once numbers are set aside (_bare)
    places: dict = field(default_factory=dict)   # unit: [(text, left, top, right)], its lines as drawn (_places)


@dataclass
class Summary:
    level: str
    method: str
    sections: list               # [(Section, [Line shown under it])]; Brief and Key points: one section, label ""
    budget: int
    total: int                   # W: words of the readable text
    gaps: list                   # [(unit, detail)]: what couldn't be read, as in the readable text
    hidden: frozenset = frozenset()
    unit: str = "page"           # what a line's unit is: page | slide | block | paragraph
    labels: list = field(default_factory=list)   # each section's name: its heading, else its unit range
    empty: str = ""              # why nothing is shown: no_text | unusable (no line a summary can use) | none_fit
    whole: bool = False          # a short document: every line this level could use is shown (C12)
    tables: int = 0              # table blocks: in the Source, not summarized
    omitted: list = field(default_factory=list)  # [(section, first unit)] with material that did not fit the budget
    brief_text: str = ""         # an AI brief, in the model's own words (brief.py); "" when off/absent
    brief_lines: list = field(default_factory=list)   # the lines the AI brief is written from (brief_source)

    @property
    def lines(self):
        return [l for _, ls in self.sections for l in ls]

    @property
    def words(self):
        return sum(len(l.text.split()) for l in self.lines)


def norm(text):
    return " ".join(text.split())


# -- sources --------------------------------------------------------------------------------------------------
def source_from_record(record, blocks):
    half = max(2, math.ceil(len(record.units) / 2))
    repeated = {norm(l["line"]) for l in record.recurring_lines if len(l["pages"]) >= half} \
        | {norm(l["line"]) for l in record.running_lines}
    template = {norm(l["line"]) for l in record.template_lines}
    slides = record.format == "pptx" or (record.format == "pdf" and _slide_pdf(record))
    hidden = frozenset(u.index for u in record.units if u.kind == "hidden slide")
    return Source(blocks, record.unit, slides, frozenset(repeated), frozenset(template), hidden,
                  _numbered(blocks, len(record.units)), _places(record))


MARK_CHARS = "•◦▪▫‣●■□➢➤►▶✓✔\ue000-\uf8ff"   # list marks; the last are symbol fonts' private glyphs


def _plain(text):
    return " ".join(re.sub(f"[{MARK_CHARS}]", " ", text).split())


def _places(record):
    """Where each line is drawn on its page (the reader's layout, when it has one): the order the page shows,
    which a PDF's stored text order can differ from (a box's title stored after its text)."""
    out = {}
    for u in record.units:
        layout = getattr(u, "layout", None) or {}
        out[u.index] = [(_plain(l["text"]), l["bbox"][0], l["bbox"][1], l["bbox"][2])
                        for b in layout.get("blocks") or [] for l in b.get("lines") or []
                        if l.get("bbox") and _plain(l.get("text") or "")]
    return {k: v for k, v in out.items() if v}


def _bare(text):
    """A line with its numbers set aside, wherever they are: "5 Garden Club" and "Garden Club 6" are one footer."""
    return " ".join(re.sub(r"[0-9]+", " ", norm(text)).split())


def _numbered(blocks, units):
    """Headers and footers whose number changes from page to page ("10/14 Garden Club"), which the reader's
    recurring lines miss: lines with a number that, numbers set aside, are on at least half the units (3 or more)."""
    on = defaultdict(set)
    for b in blocks:
        if b.kind in ("paragraph", "heading", "title") and b.unit is not None:
            for line in b.text.split(chr(10)):
                if re.search(r"[0-9]", line):
                    on[_bare(line)].add(b.unit)
    need = max(3, math.ceil(units / 2))
    return frozenset(k for k, us in on.items() if len(us) >= need)


def source_from_text(blocks):
    return Source(blocks, "paragraph", False)


def _slide_pdf(record):
    pages = [u for u in record.units if (u.layout or {}).get("width")]
    if not pages:
        return False
    landscape = sum(u.layout["width"] > u.layout["height"] for u in pages) / len(pages)
    per_page = sorted(len(u.text.split()) for u in record.units)[len(record.units) // 2]
    return landscape >= 0.8 and per_page <= SLIDE_PDF_WORDS


# -- the document's lines -------------------------------------------------------------------------------------
def sentences(text):
    """Split prose into sentences without changing a word. Abbreviations and initials do not end a sentence."""
    tokens = text.split()
    out, cur = [], []
    for i, t in enumerate(tokens):
        cur.append(t)
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        if nxt and re.search(r"[.!?][\"')\]”’]*$", t) and t.casefold() not in ABBREVIATIONS \
                and not re.fullmatch(r"[A-Z]\.|\(?(\d{1,3}|[A-Za-z])[.)]", t) and (nxt[0].isupper() or nxt[0].isdigit() or nxt[0] in "\"'“‘(["):
            out.append(" ".join(cur))
            cur = []
    if cur:
        out.append(" ".join(cur))
    return out


def sections_of(src):
    """The document as sections of Lines. Slides: one section per slide. Prose: a section per heading; with no
    headings at all, page (or paragraph) ranges."""
    sections, n = [], 0

    def add(kind, text, unit):
        nonlocal n
        line = Line(n, norm(text), unit, kind, len(sections) - 1)
        n += 1
        return line

    current_unit = object()
    for b in src.blocks:
        if b.kind in OWN_KINDS or b.kind == "table" or not b.words():
            continue
        new_unit = b.unit != current_unit
        current_unit = b.unit
        heading = b.kind in ("title", "heading") and norm(b.text) not in src.repeated   # a running header is none
        if not sections or (src.slides and new_unit) or (not src.slides and heading):
            sections.append(Section("", None, first=b.unit))
        s = sections[-1]
        s.last = b.unit
        if heading and s.heading is None and not s.lines:
            s.heading = add("heading", b.text, b.unit)
            continue
        if b.kind == "list":
            parts = [("bullet", i) for i in b.rows]
        elif b.kind == "ocr":
            parts = [("ocr", l) for l in b.text.split("\n")]
        elif b.kind == "notes":
            parts = [("note", l) for l in b.text.split("\n")]
        elif src.slides or heading:
            parts = [("bullet" if not heading else "heading", l) for l in b.text.split("\n")]
        else:
            parts = [("sentence", s_) for s_ in sentences(b.text)]
        s.lines += [add(k, t, b.unit) for k, t in parts if t.strip()]
    if not src.slides and len(sections) == 1 and sections[0].heading is None and sections[0].lines:
        sections = _ranges(sections[0].lines)
    for s in sections:
        s.label = _range_label(src.unit, s.first, s.last)
    return sections


def _repeated(src, text):
    """A header, footer or template line: not summary material."""
    return norm(text) in src.repeated or re.sub(r"\d", "#", norm(text)) in src.template \
        or (re.search(r"[0-9]", text) and _bare(text) in src.numbered)


def _ranges(lines):
    units = sorted({l.unit for l in lines})
    size = max(1, math.ceil(len(units) / SECTIONS_WITHOUT_HEADINGS))
    out = []
    for i, start in enumerate(range(0, len(units), size)):
        first, last = units[start], units[min(start + size, len(units)) - 1]
        out.append(Section("", None, [Line(l.id, l.text, l.unit, l.kind, i) for l in lines if first <= l.unit <= last],
                           first, last))
    return out


def _range_label(unit, first, last):
    name = {"page": "Page", "slide": "Slide", "paragraph": "Paragraph"}.get(unit, "Part")
    if unit == "block":
        return f"Part {first}" if first == last else f"Parts {first}-{last}"
    return f"{name} {first}" if first == last else f"{name}s {first}-{last}"


def candidates(sections, src):
    """Lines a summary may use: at least 3 words (2 for a bullet or title) with 2 that are words, not a header,
    footer or template line, and not an exact repeat of an earlier line."""
    seen, out = set(), []
    for s in sections:
        for l in ([s.heading] if s.heading else []) + s.lines:
            toks = l.text.split()
            alpha = sum(bool(re.search(r"[A-Za-z]{2}", t)) for t in toks)
            key = l.text.casefold()
            if alpha < 2 or len(toks) < (2 if l.kind in ("bullet", "heading") else 3) or key in seen \
                    or _repeated(src, l.text):
                continue
            seen.add(key)
            out.append(l)
    return out


# -- methods: each orders the candidate lines, best first -----------------------------------------------------
def baseline(sections, cands, src):
    """The opening lines: document order."""
    return [l for l in cands if l.kind != "heading" or src.slides]


def structure(sections, cands, src):
    """Slides by structure, not by ranking sentences (C12): the deck's title, then the bullets of summary slides,
    then the titles and bullets of agenda and overview slides and of slides an agenda names, then every other
    slide's title, then bullets slide by slide, first bullets first."""
    ok = {l.id for l in cands}
    title = lambda s: s.heading.text if s.heading else ""
    agenda = {l.text.casefold() for s in sections if GUIDE_SLIDE.search(title(s)) for l in s.lines}
    first, key, guide, titles, bullets = [], [], [], [], defaultdict(list)
    for i, s in enumerate(sections):
        mine = [l for l in s.lines if l.id in ok]
        if s.heading and s.heading.id in ok:
            (first if i == 0 else titles).append(s.heading)
        if i and KEY_SLIDE.search(title(s)):
            key += mine
        elif i and (GUIDE_SLIDE.search(title(s)) or title(s).casefold() in agenda):
            guide += ([s.heading] if s.heading in titles else []) + mine
        for r, l in enumerate(mine):
            bullets[r].append(l)
    order = first + key + guide + titles + [l for r in sorted(bullets) for l in bullets[r]]
    seen, out = set(), []
    for l in order:
        if l.id not in seen:
            seen.add(l.id)
            out.append(l)
    return out


def ranking(sections, cands, src):
    """Sentences scored by how central their words are to this document (TF-IDF over its own lines, cosine to the
    whole), OCR weighed less, near-duplicates of a better line removed. Headings are structure, not candidates."""
    lines = [l for l in cands if l.kind != "heading"]
    toks = [[w for w in re.findall(r"[a-z0-9]+", l.text.casefold()) if w not in STOPWORDS and len(w) > 1] for l in lines]
    df = Counter(w for t in toks for w in set(t))
    n = len(lines)
    idf = {w: math.log((1 + n) / (1 + c)) + 1 for w, c in df.items()}
    vecs = [{w: c * idf[w] for w, c in Counter(t).items()} for t in toks]
    centre = Counter()
    for v in vecs:
        centre.update(v)
    centre_norm = math.sqrt(sum(x * x for x in centre.values())) or 1

    def score(i):
        v = vecs[i]
        nv = math.sqrt(sum(x * x for x in v.values())) or 1
        s = sum(x * centre[w] for w, x in v.items()) / (nv * centre_norm)
        return s * (OCR_WEIGHT if lines[i].kind == "ocr" else 1)

    order = sorted(range(n), key=lambda i: (-round(score(i), 12), lines[i].id))
    kept, index, out = [], defaultdict(list), []
    for i in order:   # ponytail: overlap counted through an inverted index; fine for documents of a few 10k lines
        mine = set(toks[i])
        shared = Counter(k for w in mine for k in index[w])
        if any(c / len(mine | set(toks[k])) >= NEAR_DUPLICATE for k, c in shared.items()) if mine else False:
            continue
        for w in mine:
            index[w].append(i)
        out.append(lines[i])
    return out


# -- levels ---------------------------------------------------------------------------------------------------
def budget(level, total):
    floor, share = BUDGETS[level]
    return max(floor, int(share * total))


def build(src, level, method):
    """The summary of src at one level, from one method's order. Detailed is built first (each section's heading
    and up to 3 lines), Key points and Brief are chosen from it, and Comprehensive adds to it, so every level holds
    the lines of the level below (C12). A level never goes over its budget, headings included: a section that does
    not fit is left out and named in the summary (Q1, owner 2026-10-20)."""
    sections = sections_of(src)
    cands = candidates(sections, src)
    order = {"baseline": baseline, "structure": structure, "ranking": ranking}[method](sections, cands, src)
    rank = {l.id: i for i, l in enumerate(order)}
    total = sum(len(b.words()) for b in src.blocks if b.kind not in OWN_KINDS)
    native = any(l.kind != "ocr" for l in order)
    late = lambda l: l.kind == "note" or l.unit in src.hidden    # speaker notes and hidden slides: Comprehensive only
    is_head = lambda l: sections[l.section].heading is l

    def groups(keep):
        """{section: (heading still to show, its lines best first)} for the lines keep() accepts. A heading comes
        with its section's first line; a section with no such line may show its heading alone."""
        by_section = defaultdict(list)
        for l in order:
            if keep(l) and not is_head(l):
                by_section[l.section].append(l)
        out = {}
        for i, s in enumerate(sections):
            head = s.heading if s.heading and keep(s.heading) and (s.lines or src.slides) else None
            if by_section[i] or head:
                out[i] = (head, by_section[i] or [head])
        return out

    to_detail = groups(lambda l: not late(l))
    detailed = _rounds(to_detail, rank, budget("detailed", total), SECTION_LINES)
    chosen = {"detailed": detailed}
    pool = [l for l in order if l in detailed and (l.kind != "heading" or src.slides)]
    chosen["key"] = _greedy(pool, budget("key", total), KEY_LINES)
    pool = [l for l in order if l in chosen["key"] and (l.kind != "ocr" or not native)]
    chosen["brief"] = _greedy(pool, budget("brief", total), BRIEF_LINES)
    limit = budget(level, total)
    eligible = set(to_detail)
    if level == "comprehensive":
        # C12 (record 0.5): Comprehensive's budget is at least Detailed's, so it holds Detailed even below 375
        # words, where 40% of W is less than Detailed's floor.
        limit = max(limit, budget("detailed", total))
        to_add = groups(lambda l: l not in detailed)
        eligible |= set(to_add)
        chosen["comprehensive"] = detailed | _rounds(to_add, rank, limit - _words(detailed), None)
    shown = chosen[level]

    usable = {l for l in order if level == "comprehensive" or not late(l)}
    if level in ("detailed", "comprehensive"):
        usable |= {s.heading for i, s in enumerate(sections) if i in eligible and s.heading
                   and (level == "comprehensive" or not late(s.heading)) and (s.lines or src.slides)}
    else:
        usable = {l for l in usable if l.kind != "heading" or src.slides}
        if level == "brief" and native:
            usable = {l for l in usable if l.kind != "ocr"}
    gaps = next((b.rows for b in src.blocks if b.kind == "gaps"), [])
    labels = [s.heading.text if s.heading else s.label for s in sections]
    facts = dict(
        empty="" if shown else "no_text" if not total else "unusable" if not cands else "none_fit",
        whole=bool(shown) and total <= limit and usable <= shown,
        tables=sum(b.kind == "table" for b in src.blocks),
        omitted=[(i, sections[i].first) for i in sorted(eligible) if not any(l.section == i for l in shown)]
        if level in ("detailed", "comprehensive") else [],
    )
    done = lambda parts: Summary(level, method, parts, limit, total, gaps, src.hidden, src.unit, labels, **facts)
    if level in ("brief", "key"):
        flat = Section("", None, sorted(shown, key=lambda l: l.id))
        return done([(flat, flat.lines)] if shown else [])
    out = []
    for i, s in enumerate(sections):
        mine = sorted((l for l in shown if l.section == i and l is not s.heading), key=lambda l: l.id)
        if s.heading in shown or mine:
            out.append((s, ([s.heading] if s.heading in shown else []) + mine))
    return done(out)


def _words(lines):
    return sum(len(l.text.split()) for l in lines)


def _greedy(pool, room, most):
    """The best lines that fit the room, at most `most` of them."""
    out = set()
    for l in pool:
        if len(out) == most:
            break
        if len(l.text.split()) <= room:
            out.add(l)
            room -= len(l.text.split())
    return out


def _rounds(groups, rank, room, most):
    """Round by round, each section's next best line while it fits the room (at most `most` per section); within a
    round, the sections whose next line ranks best go first. groups: {section: (heading, lines)}; a heading not yet
    shown comes with its section's first line, and its words count against the room too."""
    out, nxt = set(), {s: 0 for s in groups}
    r = 0
    while nxt and (most is None or r < most):
        r += 1
        for s in sorted(nxt, key=lambda s: (rank.get(groups[s][1][nxt[s]].id, math.inf), s)):
            head, lines = groups[s]
            l = lines[nxt[s]]
            take = [l] + ([head] if head and head is not l and head not in out else [])
            if _words(take) <= room:
                out.update(take)
                room -= _words(take)
            nxt[s] += 1
        nxt = {s: i for s, i in nxt.items() if i < len(groups[s][1])}
    return out


def method_for(src):
    """What the app shows: slides by structure (C12); prose by central sentences (ranking), which reads as the
    document's point, not its opening lines. Still extractive, verbatim lines (C13); the baseline (opening lines)
    stays for comparison on the rubric (MILESTONES.md, M2)."""
    return "structure" if src.slides else "ranking"


def summarize(src, level, method=None):
    return build(src, level, method or method_for(src))


CAPTION = re.compile(r"(figure|fig\.?)\s*(\d|:)", re.I)   # "Figure 1.19 …", "Figure: …": a caption, not a point
CAPTION_WORDS = 12
SYMBOL = re.compile(r"^[•◦▪▫‣∙·○●■□➢➤►▶✓✔–—*¢-]+\s*")   # a list mark: the point is what follows
MARKS = {"ocr": "[OCR] ", "note": "[Speaker notes] "}
INLINE = re.compile(f"\\s*(?=[{MARK_CHARS}])")   # a list mark inside a line starts another point
NUMBERED = re.compile(r"\s+(?=\(?\d{1,2}\)\s)")           # "1) … 2) …": a numbered list run into one line
ENDED = (".", ":", ";", "!", "?")
LABEL_WORDS = 8         # a line ending in ":" this short is a label for the points under it
WRAPPED_WORDS = 2       # a lowercase line this short, after a line that hasn't ended, is its continuation
WRAPPING_WORDS = 5      # and so is any lowercase line after an unended line this long, or one ending in a word that
CONTINUES = frozenset("a an the of to and or in on for with by from as at that which is are be".split())  # can't end
TITLE = "## "           # an Exam line that titles the points under it, as a box's title on the page


TITLE_WORDS = 5        # a box's title is this short ("Drainage", "Beds over old lawns")
ABBREVIATION = re.compile(r"\([^()\s]{1,12}\)")   # "(PAN)" drawn under its title: part of it


def _titled(text):
    """Whether a line reads as a title: short, starting with a capital, not a sentence."""
    return len(text.split()) <= TITLE_WORDS and bool(re.match(r"(\(?\d{1,2}\)\s*)?[A-Z]", text)) \
        and not text.endswith((".", ";", "!", "?"))


SIDE = 8                # lines whose tops are this close, one beside the other: the page has columns
WRAP_GAP = 32           # a line this close under another, set in from it, carries it on (slide units: 540 high).
#                         ponytail: a fixed gap, not the font's line height; use the line's own size if it misfires


def _text_line(src, l):
    return l.kind != "ocr" and not _repeated(src, l.text) and re.search(r"[A-Za-z]{2}", l.text)


def _one_column(src, unit):
    """Whether a page's text is drawn in one column: no two of its lines side by side (header and footer aside)."""
    drawn = [(top, x0, x1) for k, x0, top, x1 in src.places.get(unit, ())
             if re.search(r"[A-Za-z]{2}", k) and not _repeated(src, k)]
    return not any(abs(a[0] - b[0]) < SIDE and (a[2] <= b[1] or b[2] <= a[1])
                   for i, a in enumerate(drawn) for b in drawn[i + 1:])


def _place(src, l):
    """Where a line is drawn on its page, (left, top, right), or None: the drawn line it starts with. A box's title
    with the same words as the page's heading is the lower one. ponytail: first match otherwise; count repeats if
    two boxes on a page ever share a title."""
    key, drawn = _plain(l.text), src.places.get(l.unit, ())
    for test in (lambda k: k == key, lambda k: key.startswith(k + " "), lambda k: k.startswith(key[:40])):
        hits = sorted((top, x0, x1) for k, x0, top, x1 in drawn if test(k))
        if hits:
            top, x0, x1 = hits[0] if l.kind == "heading" else hits[-1]
            return x0, top, x1
    return None


def _end(src, l, p):
    """Where a line that runs over several drawn lines ends, (top, left, right): the drawn line it ends with, at or
    below where it starts (p), else p's."""
    key = _plain(l.text)
    ends = [(t, x0, x1) for k, x0, t, x1 in src.places.get(l.unit, ()) if t >= p[1] and key.endswith(k)]
    return min(ends) if ends else (p[1], p[0], p[2])


def _carries(src, a, b, inside=False):
    """Whether line b is drawn just under where line a ends, across its width: one line carried onto the next
    ("The timer will" / "then open …"); inside: set in within a's width ("Drip" / "A/C" centred in a
    shape), not starting where it does, as a table's next cell would."""
    p = _place(src, a)
    if p is None or a.unit != b.unit:
        return False
    top, x0, x1 = _end(src, a, p)
    key = _plain(b.text)
    return any(0 < t - top < WRAP_GAP and (x0 + SIDE < left and right < x1 if inside else left < x1 and x0 < right)
               for k, left, t, right in src.places.get(b.unit, ()) if k == key or key.startswith(k + " "))


def _drawn(src, lines):
    """The lines in the order the page draws them, where its stored text differs (a PDF can store a box's title
    after its text, or boxes out of order). A page in one column: every line in the order drawn, and a short title
    drawn just above the text it heads (spanning it, starting near its left) is marked. A page in columns: only a
    title stored after its text moves, up to just above the nearest line drawn below it that it heads (a label off
    to one side, as in a diagram, is not a title). An abbreviation drawn under a title ("(LM)") goes just after it.
    Returns the lines, the ids of the titles, the ids of the abbreviations that join the line before them, and the
    pages put in drawn order."""
    spans = lambda p, q: q[0] < p[2] and p[0] < q[2]
    heads = lambda p, q: q[1] > p[1] and spans(p, q) and p[0] <= q[0] + (q[2] - q[0]) / 4
    titled = lambda l: l.kind != "heading" and _titled(_plain(l.text)) and not INLINE.search(l.text) \
        and not ABBREVIATION.fullmatch(_plain(l.text))
    described = lambda l: l.kind != "heading" and len(_plain(l.text).split()) > TITLE_WORDS \
        and not _plain(l.text)[:1].islower()            # a title's text: longer than a title, not a carried-on line
    out, moved, tails, ordered, i = [], set(), set(), set(), 0
    while i < len(lines):                               # each page's run of lines
        unit, j = lines[i].unit, i
        while j < len(lines) and lines[j].unit == unit:
            j += 1
        run, i = lines[i:j], j
        where = {l.id: _place(src, l) for l in run}
        if src.places.get(unit) and _one_column(src, unit) and all(where[l.id] for l in run if _text_line(src, l)):
            run = sorted(run, key=lambda l: where[l.id][1] if where[l.id] else math.inf)
            body = [l for l in run if _text_line(src, l) and not ABBREVIATION.fullmatch(_plain(l.text))]
            before = {b.id: (where[a.id][0], _end(src, a, where[a.id])[0]) for a, b in zip(body, body[1:])}
            wraps = lambda l: (p := before.get(l.id)) and 0 < where[l.id][1] - p[1] < WRAP_GAP \
                and where[l.id][0] > p[0] + SIDE        # just under the line before ends, set in: it carries on
            moved |= {a.id for a, b in zip(body, body[1:]) if titled(a) and not wraps(a) and described(b)
                      and heads(where[a.id], where[b.id])}
            ordered.add(unit)
        out += run
    lines = out
    for t in [l for l in lines if l.unit not in ordered and titled(l)]:
        p, i = _place(src, t), lines.index(t)
        if p is None:
            continue
        below = [(q[1], j) for j, l in enumerate(lines[:i]) if l.unit == t.unit and (q := _place(src, l))
                 and heads(p, q) and _text_line(src, l)]
        if below:
            lines.insert(min(below)[1], lines.pop(i))
            moved.add(t.id)
    for a in [l for l in lines if ABBREVIATION.fullmatch(_plain(l.text))]:
        p = _place(src, a)
        above = [(q[1], l) for l in lines if l is not a and l.unit == a.unit and l.id in moved
                 and (q := _place(src, l)) and q[1] < p[1] and spans(p, q)] if p else []
        if above:
            lines.remove(a)
            lines.insert(lines.index(max(above, key=lambda x: x[0])[1]) + 1, a)
            tails.add(a.id)
    return lines, moved, tails, ordered


def _leads(row):
    """An Exam row that heads the points after it: a box's title or a label."""
    return row.startswith(TITLE) or row.endswith(":") and len(row.split()) <= LABEL_WORDS


def exam_sections(src):
    """What Exam is written from (owner's choices, 2026-12-07): [(heading or None, [points])], the document's own
    lines, word for word: every point of the document, whatever level is shown (the AI condenses them, brief.py).
    A slide's sub-heading stays with its first line ("Drainage: water drains away …"); a slide's first heading heads
    its points; a word or two wrapped onto a line of their own go back on theirs; a table's term run into its
    definition ("Term Term is …") is set off ("Term: Term is …"). Left out: headers and footers, page numbers, figure
    captions, repeats, and picture text (OCR) on a slide or section that has its own text. OCR and speaker notes stay
    marked (C12)."""
    out, seen, last_head = [], set(), None          # out: [(heading, [points])]
    for s in sections_of(src):
        native = any(l.kind != "ocr" for l in s.lines)

        def clean(l, text=None):
            """The line (or a piece of it) without its list mark and a page number run into its end, with no space
            before a colon or comma ("tasks :" is "tasks:"); "" if it is not a point."""
            text = SYMBOL.sub("", l.text if text is None else text).strip()
            if src.unit in ("page", "slide"):
                text = re.sub(rf"\s+{l.unit}$", "", text)
            text = re.sub(r"\s+([:;,!?])", r"\1", text)
            if _repeated(src, l.text) or not re.search(r"[A-Za-z].*[A-Za-z]", text) or (l.kind == "ocr" and native) \
                    or (CAPTION.match(text) and len(text.split()) <= CAPTION_WORDS):
                return ""
            if text[:1].isupper():                      # a table's term run into its definition: "Term Term is …"
                text = re.sub(r"^([\w-]+) (?=\1\b)", r"\1: ", text, flags=re.I)
            return MARKS.get(l.kind, "") + text

        def pieces(l):
            """The points in one line: a list mark inside it ("… access ➢OS establishes …") or a numbered list run
            into it ("1) … 2) …") starts another. Each with whether it began a point of its own."""
            parts = [p for p in INLINE.split(l.text) if p.strip()]
            if len(re.findall(r"(?:^|\s)\(?\d{1,2}\)\s", l.text)) >= 2:
                parts = [q for p in parts for q in NUMBERED.split(p) if q.strip()]
            m = re.match(r"(.+?:)\s+(\S.*)", parts[0]) if parts else None
            split = bool(m) and _plain(m.group(1)) in {k for k, *_ in src.places.get(l.unit, ())}
            if split:                                   # "Some kinds are: Loam ➢…": the page breaks it at the colon
                parts[0:1] = [m.group(1), m.group(2)]
            out = [(p, i > 0 or bool(SYMBOL.match(p) or re.match(r"\s*\(?\d{1,2}\)\s", p)), False)
                   for i, p in enumerate(parts)]                # a list mark or a number: a point of its own
            if len(out) > 1 and not out[0][1] and _titled(out[0][0].strip()):
                out[0] = (out[0][0], False, True)           # "Framed beds ➢Boards …": a title, then its points
            if split and len(out) > 2 and _titled(out[1][0].strip()):
                out[1] = (out[1][0], True, True)            # "… are: Loam ➢…": a label, a title, its points
            return out

        head = s.heading
        if head is None:                                    # a slide whose title the reader found among its lines
            head = next((l for l in s.lines if l.kind == "heading" and clean(l)), None)
        lines, moved, tails, ordered = _drawn(src, s.lines)
        rows, units, label, prev = [], [], None, None
        for l in lines:
            if l is head:
                continue
            for piece, marked, titled in pieces(l) if l.kind != "heading" else [(l.text, True, False)]:
                text = clean(l, piece)
                if not text:
                    continue
                if (titled or l.id in moved) and not text.endswith(":"):
                    text = TITLE + text
                if l.id in tails and rows:
                    rows[-1] += " " + text                  # "Loam (LM)"
                elif l.kind == "heading":
                    if label:
                        rows.append(label)
                        units.append(l.unit)
                    label = text
                elif label:
                    rows.append(label + (" " if label.endswith((":", "-", "–")) else ": ") + text)
                    units.append(l.unit)
                    label = None
                elif rows and not marked and prev and units[-1] == l.unit and not rows[-1].startswith(TITLE) \
                        and not rows[-1].endswith(ENDED) and (text[0].islower() and _carries(src, prev, l) or
                                                              len(text.split()) <= WRAPPED_WORDS and
                                                              _carries(src, prev, l, inside=True)):
                    rows[-1] += " " + text                  # drawn just under the line before: it carries on
                elif rows and not marked and units[-1] == l.unit and (
                        text[0].islower() or not _titled(rows[-1]) and (
                            re.match(r"\d[\d.,–-]*\s+([a-z]|\S+$)", text) or   # "… of about" / "2 litres"
                            len(text.split()) <= WRAPPED_WORDS and re.search(r"\d\S*$", rows[-1]))) \
                        and not rows[-1].startswith(TITLE) and (
                            not rows[-1].endswith(ENDED) and (len(text.split()) <= WRAPPED_WORDS or
                                                              len(rows[-1].split()) >= WRAPPING_WORDS or
                                                              rows[-1].split()[-1].casefold() in CONTINUES)
                            or rows[-1].endswith(":") and len(rows[-1].split()) > LABEL_WORDS):
                    rows[-1] += " " + text                  # a point wrapped onto the next line (a sentence runs
                    #                                         on past its colon: "… two categories: guided …")
                else:
                    rows.append(text)
                    units.append(l.unit)
                prev = l
        if label:
            rows.append(label)
            units.append(None)
        # A label last on its page ("(5) Processing tasks:"), after points of that page and before the next page's:
        # the document drew it above them, its text came last. ponytail: a page ending with a label whose points
        # are on the next page also moves up; worth a position check if that shows.
        for u in dict.fromkeys(units):
            at = [i for i, v in enumerate(units) if v == u]
            last = at[-1]
            if u is not None and u not in ordered and len(at) > 1 and rows[last].endswith(":") \
                    and len(rows[last].split()) <= LABEL_WORDS and not rows[at[-2]].endswith(":"):
                rows.insert(at[0], rows.pop(last))
        title = head.text if head else \
            s.label if rows and last_head else None      # never under another section's heading: its own place
        if title and title.casefold() != last_head:
            out.append((title, []))
            last_head = title.casefold()
        elif title and rows and out and not _leads(rows[0]) and any(_leads(r) for r in out[-1][1]):
            out.append((title, []))     # the same heading on the next page: its first point isn't the last title's
        elif rows and not out:
            out.append((None, []))
        for text in rows:                               # a repeat within a heading's points is dropped; the same
            if (last_head, text.casefold()) not in seen:   # item under another heading is its own point
                seen.add((last_head, text.casefold()))
                out[-1][1].append(text)
    return out


BRIEF_INPUT_WORDS = 350    # the AI reads about 28 tokens a second on a typical CPU: this bounds its reading time


def brief_source(src, cap=BRIEF_INPUT_WORDS):
    """The lines the AI brief is written from, whatever the level (record 1.1): the Detailed summary's lines (on a
    document too short for Detailed, Comprehensive's); on a long document, its best-ranked lines that fit `cap`
    words. In document order. The level only sets how long the brief is."""
    lines = summarize(src, "detailed").lines or summarize(src, "comprehensive").lines
    if sum(len(l.text.split()) for l in lines) <= cap:
        return lines
    sections = sections_of(src)
    method = method_for(src)
    order = {"structure": structure, "ranking": ranking}[method](sections, candidates(sections, src), src)
    rank = {l.id: i for i, l in enumerate(order)}
    keep, room = [], cap
    for l in sorted(lines, key=lambda l: (rank.get(l.id, math.inf), l.id)):
        n = len(l.text.split())
        if n <= room:
            keep.append(l)
            room -= n
    return sorted(keep, key=lambda l: l.id)
