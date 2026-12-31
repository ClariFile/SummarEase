"""Figures: native PowerPoint charts read as data, for the Figures card (owner's task, 2026-12-07; prototype 0.1).

SummarEase's own code: the copied reader (reader/) is unchanged and still skips charts. Only ordinary 2-D clustered
bar/column charts and line charts on one linear value axis are analysed; every other chart is found, named and said
to be unsupported, never guessed at. Every number shown comes from the chart's own XML (its literal values or its
stored copy, the cache) or its embedded workbook's stored cells, and says which; a sum is never computed in a
workbook, formulas are never run, and an external link is never followed. Takeaways and exam notes are rules over
those numbers (Decimal arithmetic), each citing the values it used.

Bounded: the package is read from bytes in memory, read-only, entry by entry, with caps on entries, inflated bytes
(the whole package, each part, a nested workbook), XML depth, points and time, enforced while reading (declared ZIP
sizes are not trusted). Nothing is extracted or written. Nothing about the document is logged: figure() catches
everything and keeps only a fixed reason code.
"""
import io
import posixpath
import re
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


VERSION = "figures-0.1"
MAX_FIGURES = 50
MAX_ENTRIES = 10_000
MAX_INFLATED = 256 * 2**20          # the whole package, inflated
MAX_PART = 8 * 2**20                # one XML part
MAX_WORKBOOK = 32 * 2**20           # a nested workbook, inflated, all its parts together
MAX_DEPTH = 128
MAX_POINTS = 10_000                 # per figure
FIGURE_SECONDS = 2.0
TOTAL_SECONDS = 15.0                # the window's Job ends the worker at this (plus its 2 s exit allowance)
MEMORY = 256 * 2**20                # the worker's committed memory, where Windows can cap it

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
CHART_URI = "http://schemas.openxmlformats.org/drawingml/2006/chart"
CHARTEX_URI = "http://schemas.microsoft.com/office/drawing/2014/chartex"
CHART_TYPES = {
    "barChart": "bar or column chart", "bar3DChart": "3-D bar or column chart", "lineChart": "line chart",
    "line3DChart": "3-D line chart", "pieChart": "pie chart", "pie3DChart": "3-D pie chart",
    "doughnutChart": "doughnut chart", "ofPieChart": "pie-of-pie chart", "areaChart": "area chart",
    "area3DChart": "3-D area chart", "scatterChart": "scatter chart", "bubbleChart": "bubble chart",
    "radarChart": "radar chart", "stockChart": "stock chart", "surfaceChart": "surface chart",
    "surface3DChart": "3-D surface chart",
}
# extensions known to change nothing about which values are drawn (series IDs, label formatting, #N/A display)
HARMLESS_EXT = {"{C3380CC4-5D6E-409C-BE32-E72D297353CC}", "{CE6537A1-D6FC-4F65-9D91-7224C49458BB}",
                "{56B9EC1D-385E-4148-901F-78D8002777C0}", "{02D57815-91ED-43CB-92C2-25804820EDAC}"}
NOT_CAUSE = "The chart shows values, not their causes: nothing here says why they differ."


class Stop(Exception):
    """A limit or a refusal, with a fixed code (never document text)."""


class Limit(Stop):
    pass


# -- the record -------------------------------------------------------------------------------------------------
@dataclass
class Evidence:
    id: str
    what: str           # "title", "series name", "category", "value"
    text: str           # the native label verbatim, or the value as stored
    locator: str        # where it is: chart XML path, and the workbook cell when it was checked there
    origin: str         # "literal", "cache", "workbook", "cache+workbook", "external cache"
    precision: str = "exact"     # "exact" | "approximate" | "unavailable"


@dataclass
class Claim:
    role: str           # "takeaway" | "exam"
    text: str
    evidence: list      # Evidence ids it rests on
    support: str        # "verified" | "partial" (exact values, but their freshness or display is unchecked)
    derivation: str = ""
    fact: tuple = ()    # the claim as data, for checking: (operation, series order, operands..., result)


@dataclass
class Series:
    order: int
    idx: int
    name: str | None
    values: dict        # {point index: Decimal}
    count: int          # ptCount: how many points the chart has room for
    missing: list       # point indices with no value (never zero)
    state: str          # literal | corroborated | cache_only | workbook_only | external | conflicting | malformed
                        # | unavailable
    percent: bool = False
    prefix: str = ""    # what the number format shows before the number (a currency sign) ...
    suffix: str = ""    # ... and after it (a unit written into the format, such as " mm")
    problems: list = field(default_factory=list)
    cells: dict = field(default_factory=dict)   # {point index: workbook cell}, where checked


@dataclass
class Figure:
    id: str
    session: int        # the window's document session: results of another are dropped
    revision: str       # the file's SHA-256 prefix
    version: str
    slide: int          # the slide's ordinal, as the reader numbers slides
    number: int         # figure number on its slide (1, 2, ...)
    slide_part: str
    shape_id: str
    shape_name: str
    chart_part: str | None
    occurrence: int     # this chart part's occurrence in the deck (1 for the first)
    bounds: tuple | None        # (x, y, cx, cy) in slide EMU, when resolved
    slide_size: tuple | None    # (cx, cy) EMU
    transform: str      # "plain" | "grouped" | "rotated" | "flipped" | "unresolved"
    hidden: bool = False
    kind: str = "unknown"       # "bar" | "column" | "line" | an unsupported kind's name
    status: str = "failed"      # supported | partial | conflicting | unsupported | failed | skipped
    title: str | None = None
    value_axis: str | None = None
    category_axis: str | None = None
    categories: list = field(default_factory=list)      # [(index, label)]
    series: list = field(default_factory=list)
    evidence: list = field(default_factory=list)
    claims: list = field(default_factory=list)
    limitations: list = field(default_factory=list)
    reason: str = ""            # a fixed code for failed / skipped


# -- bounded package reading ------------------------------------------------------------------------------------
class Budget:
    """Inflated bytes left; a nested budget also draws on its parent's."""

    def __init__(self, total, parent=None):
        self.left, self.parent = total, parent

    def room(self):
        return min(self.left, self.parent.room()) if self.parent else self.left

    def take(self, n, code):
        if n > self.room():
            raise Limit(code)
        self.left -= n
        if self.parent:
            self.parent.take(n, code)


class Package:
    """A ZIP package read from bytes, one entry at a time, within a Budget. Names are looked up, never trusted as
    paths: nothing is extracted."""

    def __init__(self, data, budget, code="package"):
        try:
            self.zf = zipfile.ZipFile(io.BytesIO(data))
            infos = self.zf.infolist()
        except (zipfile.BadZipFile, OSError, ValueError):
            raise Stop(f"{code}_corrupt") from None
        if len(infos) > MAX_ENTRIES:
            raise Limit(f"{code}_entries")
        self.entries = {i.filename: i for i in infos}
        self.budget, self.code = budget, code

    def read(self, name, cap=MAX_PART):
        info = self.entries.get(name)
        if info is None:
            raise Stop("missing_part")
        cap = min(cap, self.budget.room())
        try:
            with self.zf.open(info) as f:
                data = f.read(cap + 1)      # inflated as it is read: a false declared size changes nothing
        except (zipfile.BadZipFile, OSError, ValueError, RuntimeError, EOFError):
            raise Stop("part_corrupt") from None
        if len(data) > cap:
            raise Limit("part_size" if cap == MAX_PART else f"{self.code}_size")
        self.budget.take(len(data), f"{self.code}_size")
        return data

    def xml(self, name):
        return parse(self.read(name))

    def has(self, name):
        return name in self.entries

    def rels(self, name):
        """{rId: (type, target part, external)} of a part; a target leaving the package is refused (None)."""
        d, base = posixpath.split(name)
        rels_name = posixpath.join(d, "_rels", base + ".rels")
        out = {}
        if not self.has(rels_name):
            return out
        for r in self.xml(rels_name).iter(REL):
            target, external = r.get("Target", ""), r.get("TargetMode") == "External"
            out[r.get("Id")] = (r.get("Type", "").rsplit("/", 1)[-1], None if external else inside(d, target), external)
        return out


def inside(base, target):
    """The package part a relationship's target names, or None if it is not a safe internal path."""
    if not target or "\\" in target or ":" in target or "\x00" in target:
        return None
    path = target[1:] if target.startswith("/") else posixpath.join(base, target)
    path = posixpath.normpath(path)
    return None if path.startswith(("../", "/")) or path in (".", "..") else path


def parse(data):
    """XML without DTDs or entities, at most MAX_DEPTH deep, checked as it is parsed."""
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise Stop("xml_dtd")
    parser, depth, root = ET.XMLPullParser(("start", "end")), 0, None
    try:
        for i in range(0, len(data), 65536):
            parser.feed(data[i:i + 65536])
            for event, el in parser.read_events():
                if root is None:
                    root = el
                depth += 1 if event == "start" else -1
                if depth > MAX_DEPTH:
                    raise Limit("xml_depth")
        parser.close()
    except ET.ParseError:
        raise Stop("xml_malformed") from None
    if root is None:
        raise Stop("xml_malformed")
    return root


# -- finding the charts, in slide order -------------------------------------------------------------------------
def occurrences(pkg):
    """[(slide ordinal, slide part, hidden, frame element, transform, rels)] for every graphic frame holding a chart,
    in the presentation's slide order and each slide's drawing order, through groups and mc:AlternateContent."""
    pres_name = "ppt/presentation.xml"
    pres, prels = pkg.xml(pres_name), pkg.rels(pres_name)
    size = pres.find(P + "sldSz")
    slide_size = (int(size.get("cx")), int(size.get("cy"))) if size is not None else None
    out, ordinal = [], 0
    for s in pres.iter(P + "sldId"):
        rel = prels.get(s.get(R + "id"))
        if rel is None:           # the reader numbers only the slides it can find: so do we
            continue
        ordinal += 1
        if rel[0] != "slide" or rel[1] is None or not pkg.has(rel[1]):
            continue
        root = pkg.xml(rel[1])
        srels = pkg.rels(rel[1])
        tree = root.find(f"{P}cSld/{P}spTree")
        for el, tf, how in _frames(tree if tree is not None else (), IDENTITY, "plain"):
            out.append((ordinal, rel[1], root.get("show") == "0", el, tf, how, srels))
    return out, slide_size


IDENTITY = (0.0, 0.0, 1.0, 1.0)  # child-to-slide transform: X = tx + sx * x, Y = ty + sy * y (EMU)


def _group_tf(xf, tf):
    """A group's children's transform: their chOff/chExt space mapped onto the group's off/ext box. The same rule as
    the reader's (reader/ooxml.py), kept here so the figure worker loads neither the reader nor PyMuPDF."""
    if xf is None:
        return tf
    off, ext, choff, chext = (xf.find(A + n) for n in ("off", "ext", "chOff", "chExt"))
    if None in (off, ext, choff, chext) or not int(chext.get("cx", 0)) or not int(chext.get("cy", 0)):
        return tf
    tx, ty, sx, sy = tf
    kx, ky = int(ext.get("cx")) / int(chext.get("cx")), int(ext.get("cy")) / int(chext.get("cy"))
    return (tx + sx * (int(off.get("x", 0)) - int(choff.get("x", 0)) * kx),
            ty + sy * (int(off.get("y", 0)) - int(choff.get("y", 0)) * ky), sx * kx, sy * ky)


def _frames(tree, tf, how):
    for el in tree:
        if el.tag == P + "grpSp":
            xf = el.find(f"{P}grpSpPr/{A}xfrm")
            inner = how
            if xf is not None and (xf.get("rot", "0") != "0" or xf.get("flipH") in ("1", "true")
                                   or xf.get("flipV") in ("1", "true")):
                inner = "rotated"
            elif inner == "plain":
                inner = "grouped"
            yield from _frames(el, _group_tf(xf, tf), inner)
        elif el.tag == MC + "AlternateContent":
            choice = el.find(MC + "Choice")
            if choice is not None:
                yield from _frames(choice, tf, how)
        elif el.tag == P + "graphicFrame":
            gd = el.find(f"{A}graphic/{A}graphicData")
            if gd is not None and gd.get("uri") in (CHART_URI, CHARTEX_URI):
                yield el, tf, how


def _placement(el, tf, how):
    """(bounds in slide EMU or None, transform)."""
    xf = el.find(P + "xfrm")
    off, ext = (xf.find(A + "off"), xf.find(A + "ext")) if xf is not None else (None, None)
    if off is None or ext is None:
        return None, "unresolved"
    if xf.get("rot", "0") != "0":
        how = "rotated"
    elif xf.get("flipH") in ("1", "true") or xf.get("flipV") in ("1", "true"):
        how = "flipped" if how != "rotated" else how
    try:
        tx, ty, sx, sy = tf
        x, y, cx, cy = (int(off.get("x", 0)), int(off.get("y", 0)), int(ext.get("cx", 0)), int(ext.get("cy", 0)))
    except ValueError:
        return None, "unresolved"
    return (round(tx + sx * x), round(ty + sy * y), round(sx * cx), round(sy * cy)), how


# -- one chart --------------------------------------------------------------------------------------------------
def _local(el):
    return el.tag.rsplit("}", 1)[-1]


def _rich(tx):
    """A title or label's own text: rich text paragraphs, or a reference's cached string, verbatim."""
    if tx is None:
        return None
    rich = tx.find(C + "rich")
    if rich is not None:
        paras = ["".join(t.text or "" for t in p.iter(A + "t")) for p in rich.findall(A + "p")]
        return "\n".join(paras).strip() or None
    pts = [p.findtext(C + "v") or "" for p in tx.iter(C + "pt")]
    return " ".join(pts).strip() or (tx.findtext(C + "v") or "").strip() or None


def _points(data, numeric):
    """(ptCount, {idx: text}, problems) of a cache or literal (strCache, numCache, strLit, numLit)."""
    problems, pts = [], {}
    try:
        count = int(data.find(C + "ptCount").get("val"))
    except (AttributeError, TypeError, ValueError):
        count, problems = None, ["no point count"]
    for pt in data.findall(C + "pt"):
        try:
            i = int(pt.get("idx"))
        except (TypeError, ValueError):
            problems.append("a point without a valid index")
            continue
        if i in pts:
            problems.append("a point index used twice")
            pts[i] = None
            continue
        if i < 0 or (count is not None and i >= count):
            problems.append("a point index outside the chart's range")
            continue
        v = pt.findtext(C + "v")
        if v is None:
            problems.append("a point without a value")
            continue
        if numeric:
            try:
                d = Decimal(v.strip())
                if not d.is_finite():
                    raise InvalidOperation
            except InvalidOperation:
                problems.append("a value that is not a number")
                pts[i] = None
                continue
            pts[i] = d
        else:
            pts[i] = v
    if len(pts) > MAX_POINTS:
        raise Limit("points")
    return count, pts, problems


def _source(el, numeric):
    """(kind, formula, cache element or None) of a c:tx / c:cat / c:val element's data source."""
    if el is None:
        return None, None, None
    for tag, kind in (("numRef", "ref"), ("strRef", "ref"), ("numLit", "lit"), ("strLit", "lit"),
                      ("multiLvlStrRef", "multi")):
        src = el.find(C + tag)
        if src is not None:
            if kind == "lit":
                return "lit", None, src
            if kind == "multi":
                return "multi", None, None
            cache = src.find(C + ("numCache" if tag == "numRef" else "strCache"))
            return "ref", (src.findtext(C + "f") or "").strip(), cache
    if el.find(C + "v") is not None:      # c:tx with a literal name
        return "v", None, el
    return None, None, None


PLAIN = (False, "", "")
_FMT_TOKEN = re.compile(r'"[^"]*"|\\.|\[[^\]]*\]|[_*].|.', re.S)


def _format(cache):
    """(percent, prefix, suffix) of a cache's number format, as the chart shows it around a positive number: "0%" is a
    percentage, "$#,##0" has the prefix "$", '0.0" mm"' the suffix " mm". Locale and colour tags add nothing."""
    code = (cache.findtext(C + "formatCode") or "General") if cache is not None else "General"
    percent, pre, post, number = False, [], [], False
    for t in _FMT_TOKEN.findall(code):
        if t == ";" :
            break                                   # the first section is the one for positive numbers
        if t[0] == '"':
            text = t[1:-1]
        elif t[0] == "\\":
            text = t[1:]
        elif t[0] == "[":
            m = re.match(r"\[\$([^-\]]+)", t)        # [$€-407] shows €; [$-409] and [Red] show nothing
            text = m.group(1) if m else ""
        elif t[0] in "_*":
            text = " " if t[0] == "_" else ""       # padding the width of a character; fill
        elif t in "0#?.,":
            number = True
            continue
        elif t == "%":
            percent = True
            continue
        else:
            text = t if t in "$€£¥-+()/: " else ""
        (post if number else pre).append(text)
    return percent, "".join(pre).lstrip(), "".join(post).rstrip()


class Workbook:
    """An embedded workbook's stored cells, read without calculating anything."""

    def __init__(self, data, outer_budget):
        self.pkg = Package(data, Budget(MAX_WORKBOOK, outer_budget), "workbook")
        wb = self.pkg.xml("xl/workbook.xml")
        rels = self.pkg.rels("xl/workbook.xml")
        self.sheets = {}
        for s in wb.iter(X + "sheet"):
            rel = rels.get(s.get(R + "id"))
            if rel and rel[1]:
                self.sheets[s.get("name")] = rel[1]
        self.strings = []
        if self.pkg.has("xl/sharedStrings.xml"):
            self.strings = ["".join(t.text or "" for t in si.iter(X + "t"))
                            for si in self.pkg.xml("xl/sharedStrings.xml").findall(X + "si")]
        if len(self.sheets) > 16:
            raise Limit("workbook_sheets")
        self._cells = {name: self._read(part) for name, part in self.sheets.items()}   # every limit hits here

    def sheet(self, name):
        """({ref: (type, text, has formula)}, hidden rows, hidden column ranges) of a sheet."""
        if name not in self._cells:
            raise Stop("sheet_missing")
        return self._cells[name]

    def _read(self, part):
        root = self.pkg.xml(part)
        cells, rows, cols = {}, set(), []
        for row in root.iter(X + "row"):
            if row.get("hidden") in ("1", "true"):
                rows.add(int(row.get("r", 0)))
            for c in row.findall(X + "c"):
                t = c.get("t", "n")
                v = ("".join(x.text or "" for x in c.iter(X + "t")) if t == "inlineStr" else c.findtext(X + "v"))
                if t == "s" and v is not None:
                    try:
                        v = self.strings[int(v)]
                    except (ValueError, IndexError):
                        t, v = "e", None
                cells[c.get("r")] = (t, v, c.find(X + "f") is not None)
        for col in root.iter(X + "col"):
            if col.get("hidden") in ("1", "true"):
                cols.append((int(col.get("min", 0)), int(col.get("max", 0))))
        return cells, rows, cols


_REF = re.compile(r"^(?:'((?:[^']|'')+)'|([^!'\s(),]+))!\$?([A-Z]{1,3})\$?(\d+)(?::\$?([A-Z]{1,3})\$?(\d+))?$")


def _col(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def _letters(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def cells_of(formula):
    """(sheet, [cell refs in order]) of a one-row or one-column range, or None for anything else."""
    m = _REF.match(formula or "")
    if not m:
        return None
    sheet = (m.group(1) or "").replace("''", "'") or m.group(2)
    c1, r1 = _col(m.group(3)), int(m.group(4))
    c2, r2 = (_col(m.group(5)), int(m.group(6))) if m.group(5) else (c1, r1)
    if c1 != c2 and r1 != r2 or c2 < c1 or r2 < r1 or (c2 - c1 + 1) * (r2 - r1 + 1) > MAX_POINTS:
        return None
    return sheet, [f"{_letters(c)}{r}" for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]


def _workbook_values(book, formula, numeric):
    """({position: value}, hidden, formula) for a reference, or None when it can't be checked there."""
    ref = cells_of(formula)
    if book is None or ref is None:
        return None
    sheet, refs = ref
    cells, hidden_rows, hidden_cols = book.sheet(sheet)
    out, hidden, formulas = {}, False, False
    for i, r in enumerate(refs):
        col, row = _col(re.match(r"[A-Z]+", r).group()), int(re.search(r"\d+", r).group())
        hidden |= row in hidden_rows or any(a <= col <= b for a, b in hidden_cols)
        t, v, f = cells.get(r, ("n", None, False))
        formulas |= f
        if v is None or t == "e":
            continue
        if numeric:
            try:
                out[i] = Decimal(v) if t in ("n", "str") else "not a number"
            except InvalidOperation:
                out[i] = "not a number"
        else:
            out[i] = v
    return out, hidden, formulas, refs


def _same(a, b):
    return a == b if not isinstance(a, Decimal) or not isinstance(b, Decimal) else a.compare(b) == 0


def _data(el, numeric, book, external):
    """Read one data source (a series' name, categories or values): (values {idx: v}, count, state, problems, cells,
    format of the cache). States as Series.state."""
    kind, formula, cache = _source(el, numeric)
    if kind is None:
        return {}, 0, "unavailable", [], {}, PLAIN
    if kind == "multi":
        return {}, 0, "unsupported", ["multi-level categories"], {}, PLAIN
    if kind == "v":
        return {0: el.findtext(C + "v")}, 1, "literal", [], {}, PLAIN
    fmt = _format(cache)
    if cache is not None:
        count, pts, problems = _points(cache, numeric)
    else:
        count, pts, problems = None, {}, []
    if kind == "lit":
        return pts, count or 0, "malformed" if problems else "literal", problems, {}, fmt
    if external:
        return pts, count or 0, "malformed" if problems else "external", problems, {}, fmt
    checked = _workbook_values(book, formula, numeric)
    if checked is None:
        if cache is None:
            return {}, 0, "unavailable", ["no stored values and no workbook cells to read"], {}, fmt
        return pts, count or 0, "malformed" if problems else "cache_only", problems, {}, fmt
    stored, hidden, formulas, refs = checked
    cells = dict(enumerate(refs))
    notes = (["workbook cells are hidden, so the chart may leave them out"] if hidden else []) + \
            (["some workbook cells hold formulas: their stored results were not recalculated"] if formulas else [])
    if any(v == "not a number" for v in stored.values()):
        return pts, count or 0, "conflicting", problems + ["a workbook cell is not a number"], cells, fmt
    if cache is None:
        return stored, len(refs), "workbook_only", problems + notes, cells, fmt
    if problems:
        return pts, count or 0, "malformed", problems, cells, fmt
    if count != len(refs) or set(pts) != set(stored) or not all(_same(pts[i], stored[i]) for i in pts):
        return pts, count, "conflicting", ["the chart's stored values and its workbook disagree"], cells, fmt
    return pts, count, "hidden" if hidden else "corroborated", notes, cells, fmt


ORIGIN = {"literal": "literal", "corroborated": "cache+workbook", "cache_only": "cache", "hidden": "cache+workbook",
          "workbook_only": "workbook", "external": "external cache"}
VERIFIED = {"literal", "corroborated"}
QUALIFY = {
    "cache_only": "Values are the chart's stored copy; it could not be checked against an embedded workbook, so it "
                  "may be out of date.",
    "workbook_only": "The chart stores no copy of its values: they come from its embedded workbook's stored cells, "
                     "so what the chart displays is unverified.",
    "external": "The chart is linked to an outside workbook, which SummarEase never opens; the values are the "
                "chart's stored copy and may be out of date.",
}


def chart(fig, pkg, part, deadline):
    """Fill fig from the chart part: its kind, labels, data, evidence, claims and limitations."""
    root = pkg.xml(part)
    crels = pkg.rels(part)
    node = root.find(C + "chart")
    if node is None:
        raise Stop("not_a_chart")
    t = node.find(C + "title")
    deleted = (node.find(C + "autoTitleDeleted") is not None
               and node.find(C + "autoTitleDeleted").get("val", "1") in ("1", "true"))
    fig.title = None if t is None or deleted else _rich(t.find(C + "tx"))
    plot = node.find(C + "plotArea")
    if plot is None:
        raise Stop("no_plot_area")
    groups = [el for el in plot if el.tag.startswith(C) and _local(el) in CHART_TYPES]
    if root.find(C + "pivotSource") is not None:
        return _unsupported(fig, "pivot chart", "It is a pivot chart, whose shown data depends on filters "
                                                "SummarEase does not apply.")
    if len(groups) != 1:
        return _unsupported(fig, "combination chart" if groups else "empty chart",
                            "It combines several chart types." if groups else "It has no chart data.")
    g = groups[0]
    name = _local(g)
    if name == "barChart":
        direction = g.find(C + "barDir")
        fig.kind = "bar" if direction is not None and direction.get("val") == "bar" else "column"
        grouping = (g.find(C + "grouping").get("val") if g.find(C + "grouping") is not None else "clustered")
        if grouping != "clustered":
            return _unsupported(fig, f"{grouping} {fig.kind} chart",
                                "Stacked bars add their series together; only side-by-side bars are analysed.")
    elif name == "lineChart":
        fig.kind = "line"
        grouping = (g.find(C + "grouping").get("val") if g.find(C + "grouping") is not None else "standard")
        if grouping != "standard":
            return _unsupported(fig, f"{grouping} line chart", "Stacked lines add their series together.")
    else:
        return _unsupported(fig, CHART_TYPES[name], "Only bar, column and line charts are analysed for now.")

    # axes, by their IDs, never by position
    axes = {a.find(C + "axId").get("val"): a for a in plot
            if _local(a) in ("catAx", "valAx", "dateAx", "serAx") and a.find(C + "axId") is not None}
    mine = [axes.get(a.get("val")) for a in g.findall(C + "axId")]
    if sum(_local(a) == "valAx" for a in plot if a.tag.startswith(C)) > 1:
        return _unsupported(fig, f"{fig.kind} chart with a secondary axis", "It has more than one value axis.")
    if None in mine or sorted(_local(a) for a in mine) != ["catAx", "valAx"]:
        kinds = sorted(_local(a) for a in mine if a is not None)
        return _unsupported(fig, f"{fig.kind} chart", "Its category axis is a date axis." if "dateAx" in kinds
                            else "Its axes could not be matched to its data.")
    cat_ax, val_ax = sorted(mine, key=_local)
    scaling = val_ax.find(C + "scaling")
    if scaling is not None and scaling.find(C + "logBase") is not None:
        return _unsupported(fig, f"{fig.kind} chart with a logarithmic axis",
                            "Its value axis is logarithmic; differences on it are not read off as plain ones.")
    fig.value_axis = _rich(val_ax.find(f"{C}title/{C}tx"))
    fig.category_axis = _rich(cat_ax.find(f"{C}title/{C}tx"))
    withhold = []
    if val_ax.find(C + "dispUnits") is not None:
        withhold.append("Its value axis shows the numbers in display units (such as thousands), which SummarEase "
                        "doesn't apply; the table shows the stored numbers.")
    if any(_local(e).startswith("filtered") for e in plot.iter() if e.tag.startswith("{")):
        withhold.append("Some of its series or categories are filtered out of view; the hidden data isn't used.")
    unknown = {ext.get("uri", "").upper() for ext in plot.iter(C + "ext")} - HARMLESS_EXT
    if unknown:
        withhold.append("It uses a chart extension SummarEase doesn't read, which may change what is shown.")
    if val_ax.find(C + "delete") is not None and val_ax.find(C + "delete").get("val") in ("1", "true"):
        fig.limitations.append("The chart hides its value axis.")

    # data: the chart's own copy, checked against its embedded workbook where there is one
    ext = root.find(C + "externalData")
    rel = crels.get(ext.get(R + "id")) if ext is not None else None
    external = bool(rel and rel[2])
    book = None
    if rel and not external and rel[1]:
        try:
            book = Workbook(pkg.read(rel[1], cap=MAX_WORKBOOK), pkg.budget)
        except Limit as e:
            if not str(e).startswith(("workbook", "part")):
                raise           # the package's own budget is spent: nothing more can be read
            fig.limitations.append("Its embedded workbook is larger than the safety limits allow, so its values "
                                   "weren't checked there.")
        except (Stop, ValueError):
            fig.limitations.append("Its embedded workbook couldn't be read, so its values weren't checked there.")
    elif ext is not None and rel is None:
        fig.limitations.append("Its link to an embedded workbook is broken, so its values weren't checked there.")
    _tick(deadline)

    cats, cat_origin, points, first = None, "literal", 0, True
    for n, ser in enumerate(sorted(g.findall(C + "ser"), key=lambda s: _int(s.find(C + "order"), 0))):
        idx, order = _int(ser.find(C + "idx"), n), _int(ser.find(C + "order"), n)
        names, _, nstate, _, _, _ = _data(ser.find(C + "tx"), False, book, external)
        name_ = names.get(0) if nstate not in ("conflicting", "malformed") else None
        values, count, state, problems, cells, (percent, prefix, suffix) = _data(ser.find(C + "val"), True, book,
                                                                                 external)
        cvals, _, cstate, cproblems, _, _ = _data(ser.find(C + "cat"), False, book, external)
        if nstate == "conflicting":
            problems.append("its name differs between the chart and its workbook")
            state = "conflicting"
        if cstate == "unsupported":
            return _unsupported(fig, f"{fig.kind} chart with multi-level categories",
                                "Its categories have several levels.")
        if cstate in ("conflicting", "malformed"):
            problems += cproblems or ["its categories are inconsistent"]
            state = cstate
        good = {i: v for i, v in values.items() if isinstance(v, Decimal)}
        points += len(values)
        if points > MAX_POINTS:
            raise Limit("points")
        fig.series.append(Series(order, idx, name_, good, count or 0, [i for i in range(count or 0) if i not in good],
                                 state, percent, prefix, suffix, problems, cells))
        labels = None if cstate == "unavailable" else {i: v for i, v in cvals.items() if v is not None}
        if first:
            cats, cat_origin, first = labels, ORIGIN.get(cstate, cstate), False
        elif cats != labels:
            withhold.append("Its series don't share the same categories, so they aren't compared.")
        _tick(deadline)
    if not fig.series:
        raise Stop("no_series")
    if cats is None:
        withhold.append("Its categories aren't stored, so its points have no names to compare.")
    fig.categories = sorted((cats or {}).items())
    _evidence(fig, cat_origin)
    _claims(fig, list(dict.fromkeys(withhold)))


def _int(el, default):
    try:
        return int(el.get("val")) if el is not None else default
    except (TypeError, ValueError):
        return default


def _tick(deadline):
    if time.monotonic() > deadline:
        raise Limit("figure_time")


def _unsupported(fig, kind, why):
    fig.kind, fig.status = kind, "unsupported"
    fig.limitations.append(why + " No numbers are read from it.")


# -- evidence and claims ----------------------------------------------------------------------------------------
def show(s, v):
    """A stored value as the chart's number format would show its unit: 0.25 with a % format is 25%."""
    if s.percent:
        return f"{s.prefix}{_plain(v * 100)}%{s.suffix}"
    return f"{'-' if v < 0 else ''}{s.prefix}{_plain(abs(v))}{s.suffix}"


def _plain(d):
    out = format(d, "f")
    return out.rstrip("0").rstrip(".") if "." in out else out


def _diff(s, d):
    return f"{_plain(d * 100)} percentage points" if s.percent else show(s, d)


def _evidence(fig, cat_origin):
    f = fig.id
    if fig.title:
        fig.evidence.append(Evidence(f"{f}.title", "title", fig.title, "c:chart/c:title", "literal"))
    for i, label in fig.categories:
        fig.evidence.append(Evidence(f"{f}.c{i}", "category", label, f"c:cat/c:pt[@idx={i}]", cat_origin))
    for s in fig.series:
        origin = ORIGIN.get(s.state, s.state)
        if s.name is not None:
            fig.evidence.append(Evidence(f"{f}.s{s.order}", "series name", s.name, f"c:ser[c:idx={s.idx}]/c:tx",
                                         origin))
        for i in range(s.count):
            where = f"c:ser[c:idx={s.idx}]/c:val/c:pt[@idx={i}]" + (f" · cell {s.cells[i]}" if i in s.cells else "")
            v = s.values.get(i)
            fig.evidence.append(Evidence(f"{f}.s{s.order}.p{i}", "value", show(s, v) if v is not None else "missing",
                                         where, origin, "exact" if v is not None else "unavailable"))


def _name(fig, s):
    if s.name:
        return s.name
    return fig.title if len(fig.series) == 1 and fig.title else f"Unnamed series {s.order + 1}"


def percent_of(change, base):
    """(change ÷ base × 100 rounded half up to 1 decimal place, whether rounding changed it)."""
    exact = change / base * 100
    rounded = exact.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return rounded, exact != rounded


ROUNDED = " (rounded to 1 decimal place)"


def _usable(fig, s, labels):
    """Whether a series can carry claims; if not, the reason is added to the figure's limitations."""
    name = _name(fig, s)
    if s.state in ("conflicting", "malformed", "unavailable", "hidden"):
        why = s.problems or ["its values are unavailable"]
        fig.limitations.append(f"{name}: " + "; ".join(dict.fromkeys(why)) + ". No takeaway is given for it.")
    elif s.missing:
        fig.limitations.append(f"{name}: {len(s.missing)} point{'s' * (len(s.missing) != 1)} with no value (not "
                               "zero). No takeaway is given for it.")
    elif s.count < 2 or set(range(s.count)) - set(labels):
        fig.limitations.append(f"{name}: too few named points to compare.")
    else:
        return True
    return False


def _claims(fig, withhold):
    """Takeaways and exam notes from the supported numbers, each with the evidence it rests on; or none, and why."""
    if withhold:
        fig.status = "partial"
        fig.limitations[:0] = withhold + ["No takeaway is given while any of this is unresolved."]
        return
    labels = dict(fig.categories)
    broken = [s for s in fig.series if s.state in ("conflicting", "malformed")]
    if broken:      # its data can't be trusted as a whole: a chart refreshed from a stale or broken copy says nothing
        for s in broken:
            _usable(fig, s, labels)
        fig.status = "conflicting" if any(s.state == "conflicting" for s in broken) else "partial"
        fig.limitations.append("Because some of its data are inconsistent, no takeaway is given for any of its "
                               "series.")
        return
    for s in fig.series:
        if not _usable(fig, s, labels):
            continue
        name = _name(fig, s)
        support = "verified" if s.state in VERIFIED else "partial"
        if support == "partial":
            fig.limitations.append(f"{name}: {QUALIFY[s.state]}")
        fig.limitations += [f"{name}: {p}." for p in s.problems]
        ev = lambda idx: ([f"{fig.id}.s{s.order}"] if s.name else []) + \
            [f"{fig.id}.s{s.order}.p{i}" for i in idx] + [f"{fig.id}.c{i}" for i in idx]
        add = lambda role, text, idx, fact, derivation="": fig.claims.append(
            Claim(role, text, ev(idx), support, derivation, fact))
        vals = [s.values[i] for i in range(s.count)]
        hi, lo, last, steady = max(vals), min(vals), s.count - 1, ""
        top = [i for i in range(s.count) if vals[i] == hi]
        bottom = [i for i in range(s.count) if vals[i] == lo]
        cat = lambda idx: " and ".join(labels[i] for i in idx)
        if fig.kind == "line":
            change = vals[-1] - vals[0]
            steps = [b - a for a, b in zip(vals, vals[1:])]
            steady = ("rising" if all(d > 0 for d in steps) else "falling" if all(d < 0 for d in steps) else "") \
                if len(vals) >= 3 else ""
            verb = "rose" if change > 0 else "fell" if change < 0 else "ended where it started"
            add("takeaway", f"{name} {verb} from {show(s, vals[0])} in {labels[0]} to {show(s, vals[-1])} in "
                f"{labels[last]}{f', {steady} at every step' if steady else ''}.", [0, last],
                ("change", s.order, vals[0], vals[-1], change, steady))
            text = f"{name}: change = {show(s, vals[-1])} − {show(s, vals[0])} = {_diff(s, change)}"
            derivation = f"{_plain(vals[-1])} − {_plain(vals[0])} = {_plain(change)}"
            pct = None
            if s.percent:
                text += "; no percentage change is given for values that are themselves percentages"
            elif vals[0] > 0:
                pct, rounded = percent_of(change, vals[0])
                text += (f"; percentage change = {_diff(s, change)} ÷ {show(s, vals[0])} × 100 = "
                         f"{'+' if pct > 0 else ''}{_plain(pct)}%{ROUNDED if rounded else ''}")
                derivation += f"; {_plain(change)} ÷ {_plain(vals[0])} × 100 = {_plain(pct)}"
            else:
                start = 'zero' if vals[0] == 0 else 'negative'
                text += f"; no percentage change, because the starting value is {start}"
            add("exam", text + ".", [0, last], ("pct_change", s.order, vals[0], vals[-1], change, pct), derivation)
        if hi == lo:
            add("takeaway", f"{name} is {show(s, hi)} in every category.", top, ("equal", s.order, hi))
            continue
        if fig.kind == "line" and steady:      # its ends are its extremes, already said
            continue
        add("takeaway", f"{name}: highest in {cat(top)} ({show(s, hi)}), lowest in {cat(bottom)} ({show(s, lo)}).",
            top + bottom,
            ("extremes", s.order, tuple(labels[i] for i in top), hi, tuple(labels[i] for i in bottom), lo))
        if fig.kind != "line":
            gap, pct = hi - lo, None
            text = f"{name}: highest − lowest = {show(s, hi)} − {show(s, lo)} = {_diff(s, gap)}"
            derivation = f"{_plain(hi)} − {_plain(lo)} = {_plain(gap)}"
            if lo > 0 and not s.percent:
                pct, rounded = percent_of(gap, lo)
                text += (f"; {cat(top)} {'are' if len(top) > 1 else 'is'} {_plain(pct)}% higher than {cat(bottom)}"
                         f"{ROUNDED if rounded else ''}")
                derivation += f"; {_plain(gap)} ÷ {_plain(lo)} × 100 = {_plain(pct)}"
            add("exam", text + ".", top + bottom, ("range", s.order, hi, lo, gap, pct), derivation)
    if any(s.state == "conflicting" for s in fig.series):
        fig.status = "conflicting"
    elif fig.claims and all(c.support == "verified" for c in fig.claims) and \
            {c.fact[1] for c in fig.claims} == {s.order for s in fig.series}:
        fig.status = "supported"
    else:
        fig.status = "partial"
    if fig.claims:
        fig.limitations.append(NOT_CAUSE)


# -- the whole deck ---------------------------------------------------------------------------------------------
def analyse(data, session=0, revision="", send=None, started=None):
    """[Figure] for a PPTX's bytes, in slide order. send(figure) is called as each is done (the worker sends it on),
    so a deck stopped by the time limit keeps the figures finished before it. Raises Stop for a deck that can't be
    read at all."""
    started = time.monotonic() if started is None else started
    pkg = Package(data, Budget(MAX_INFLATED))
    found, slide_size = occurrences(pkg)
    out, seen, per_slide = [], {}, {}
    for n, (slide, slide_part, hidden, el, tf, how, srels) in enumerate(found, 1):
        nv = el.find(f"{P}nvGraphicFramePr/{P}cNvPr")
        per_slide[slide] = per_slide.get(slide, 0) + 1
        bounds, transform = _placement(el, tf, how)
        fig = Figure(f"f{n}", session, revision[:12], VERSION, slide, per_slide[slide], slide_part,
                     nv.get("id", "?") if nv is not None else "?", nv.get("name", "") if nv is not None else "",
                     None, 1, bounds, slide_size, transform, hidden)
        if n > MAX_FIGURES:
            fig.status, fig.reason = "skipped", "figure_limit"
            fig.limitations.append(f"Not analysed: at most {MAX_FIGURES} figures are analysed in one document.")
        elif time.monotonic() - started > TOTAL_SECONDS - 1:
            fig.status, fig.reason = "skipped", "document_time"
            fig.limitations.append("Not analysed: the document's time limit was reached.")
        else:
            figure(fig, pkg, el, srels, seen)
        out.append(fig)
        if send:
            send(fig)
    return out


def figure(fig, pkg, el, srels, seen):
    """Analyse one occurrence in place. Never raises: a problem becomes its status and a fixed reason code."""
    try:
        gd = el.find(f"{A}graphic/{A}graphicData")
        if gd.get("uri") == CHARTEX_URI:
            return _unsupported(fig, "chart of a newer kind (such as a waterfall or histogram)",
                                "It is one of PowerPoint's newer chart kinds, which aren't analysed.")
        ref = gd.find(C + "chart")
        rel = srels.get(ref.get(R + "id")) if ref is not None else None
        if rel is None or rel[1] is None or not pkg.has(rel[1]):
            raise Stop("chart_missing")
        fig.chart_part = rel[1]
        seen[rel[1]] = seen.get(rel[1], 0) + 1
        fig.occurrence = seen[rel[1]]
        chart(fig, pkg, rel[1], time.monotonic() + FIGURE_SECONDS)
    except Limit as e:
        _reset(fig, "skipped", str(e), "Not analysed: it is larger than SummarEase's safety limits allow.")
    except Stop as e:
        _reset(fig, "failed", str(e), "It couldn't be read: its chart data is missing, broken or refused.")
    except Exception as e:      # the reason is the error's type only: never document text
        _reset(fig, "failed", type(e).__name__, "It couldn't be read.")


def _reset(fig, status, reason, why):
    fig.status, fig.reason = status, reason
    fig.series, fig.claims, fig.evidence, fig.categories = [], [], [], []
    fig.limitations = [why]
    if reason == "figure_time":
        fig.limitations = ["Not analysed: it took longer than the time allowed for one figure."]


# -- the worker -------------------------------------------------------------------------------------------------
def cap_memory(limit=MEMORY):
    """Windows: put this process in a job object that caps its committed memory. Returns (capped, read_peak), where
    read_peak() gives the job's peak committed bytes so far (or None)."""
    if sys.platform != "win32":
        return False, lambda: None
    import ctypes
    from ctypes import wintypes as w

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", w.DWORD), ("minws", ctypes.c_size_t),
                    ("maxws", ctypes.c_size_t), ("procs", w.DWORD), ("affinity", ctypes.c_size_t),
                    ("prio", w.DWORD), ("sched", w.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("process", ctypes.c_size_t),
                    ("job", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = w.HANDLE
    k.GetCurrentProcess.restype = w.HANDLE
    job = k.CreateJobObjectW(None, None)
    info = Extended()
    info.basic.flags = 0x100                    # JOB_OBJECT_LIMIT_PROCESS_MEMORY
    info.process = limit
    ok = job and k.SetInformationJobObject(w.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info)) and \
        k.AssignProcessToJobObject(w.HANDLE(job), w.HANDLE(k.GetCurrentProcess()))

    def peak():
        q = Extended()
        if job and k.QueryInformationJobObject(w.HANDLE(job), 9, ctypes.byref(q), ctypes.sizeof(q), None):
            return q.peak_process
        return None
    return bool(ok), peak


def committed():
    """This process's committed (private) bytes now, on Windows; else None."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes as w

    class Counters(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("faults", w.DWORD)] + [(n, ctypes.c_size_t) for n in (
            "peak_ws", "ws", "qpp", "qp", "qnpp", "qnp", "pagefile", "peak_pagefile", "private")]

    k, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    k.GetCurrentProcess.restype = w.HANDLE          # a 64-bit pseudo-handle: as a plain int it would be cut short
    psapi.GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD]
    c = Counters()
    c.cb = ctypes.sizeof(c)
    return c.private if psapi.GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(c), c.cb) else None


def run(conn, path, sha256, session):
    """Worker target: ("figure", Figure) as each is done, then ("ok", stats) or ("failed", reason code). The file is
    opened read-only and checked against the hash it was read with. stats: {"figures", "capped", "base", "peak",
    "seconds"} (counts, bytes and time only)."""
    import hashlib

    started = time.monotonic()
    capped, peak = cap_memory()
    base = committed()
    try:
        with open(path, "rb") as f:
            data = f.read()
        if hashlib.sha256(data).hexdigest() != sha256:
            conn.send(("failed", "the file changed after it was read; open it again"))
            return
        figs = analyse(data, session, sha256, lambda fig: conn.send(("figure", fig)), started)
        conn.send(("ok", {"figures": len(figs), "capped": capped, "base": base, "peak": peak(),
                          "seconds": round(time.monotonic() - started, 3)}))
    except Limit:
        conn.send(("failed", "it is larger than the safety limits for figures allow"))
    except Stop:
        conn.send(("failed", "its slides couldn't be read for figures"))
    except MemoryError:
        conn.send(("failed", "it needed more memory than figures are allowed"))
    except Exception as e:      # the reason is the error's type only
        conn.send(("failed", f"error while reading figures ({type(e).__name__})"))
    finally:
        conn.close()


# -- the Figures card -------------------------------------------------------------------------------------------
STATUS = {
    "supported": "Exact values",
    "partial": "Partly analysed: see the notes",
    "conflicting": "Its stored data disagree: no numbers are compared",
    "unsupported": "Not analysed",
    "failed": "Couldn't be read",
    "skipped": "Not analysed: a limit was reached",
}
SOURCE = {
    "literal": "stored in the chart itself",
    "corroborated": "the chart's stored copy, matched with its embedded workbook",
    "cache_only": "the chart's stored copy, unchecked",
    "workbook_only": "its embedded workbook (what the chart displays is unverified)",
    "external": "the chart's stored copy of an outside workbook, unchecked",
    "hidden": "the chart's stored copy; some workbook cells are hidden",
}
WITHHELD = {"conflicting", "malformed", "unavailable"}
INTRO = ("Charts read from the slides' own chart data, never from pictures. Exact values: each table shows the "
         "numbers as stored in the file. Derived observations: takeaways and exam notes are worked out from those "
         "values by fixed rules, not by AI, with any rounding said. Unavailable: a value that is missing or withheld "
         "is said, never guessed. Nothing here is an estimate.")
SCOPE = ("Only native bar, column and line charts in PowerPoint files are analysed for now. Pictures of charts, "
         "diagrams and charts in PDF, Word and ODT files are not.")
LINK = "#fig-"


def heading(fig):
    title = f": {fig.title}" if fig.title else ""
    hidden = " (hidden slide)" if fig.hidden else ""
    return f"Slide {fig.slide}{hidden} · Figure {fig.number}{title}"


def to_html(figs, t, intro=INTRO, problem=""):
    """The Figures card: each figure's heading, status, takeaways, exam notes, its values and what it can't say."""
    from html import escape

    from . import tokens as tk

    small = f'color:{t["secondary"]}; font-size:{tk.TEXT_SECONDARY}px;'
    para = lambda text, style="", top=0, bottom=tk.RELATED: (f'<p style="margin-top:{top}px; margin-bottom:{bottom}px; '
                                                             f'{style}">{text}</p>')
    # a row per line, the bullet in its own column, so a wrapped line lines up with its first word (as the summary)
    bullet = lambda text, style="": (f'<table cellspacing="0" cellpadding="0" style="margin-top:0; margin-bottom:'
                                     f'{tk.TIGHT}px; {style}"><tr><td width="{tk.GROUP}">•</td><td>{text}</td></tr>'
                                     '</table>')
    out = [f'<body style="font-family:\'{tk.FONT}\'; font-size:{tk.TEXT_READING}px; color:{t["text"]};">',
           para(escape(intro), small)]
    if problem:
        out.append(para(escape(problem), f'color:{t["amber"]}; font-size:{tk.TEXT_SECONDARY}px;'))
    for f in figs:
        kind = f.kind if f.status == "unsupported" else f"{f.kind} chart" if f.kind != "unknown" else "chart"
        out.append(para(escape(heading(f)), f"font-weight:{tk.WEIGHT_STRONG};", tk.PAD))
        status = f"{kind[:1].upper()}{kind[1:]} · {STATUS[f.status]}"
        out.append(para(f'{escape(status)} · <a href="{LINK}{f.id}" style="color:{t["link"]}; '
                        f'text-decoration:none;">Show&nbsp;on&nbsp;slide&nbsp;{f.slide}</a>', small))
        for role, label in (("takeaway", "Takeaway"), ("exam", "Exam note")):
            texts = [escape(c.text) for c in f.claims if c.role == role]
            strong = f'<span style="font-weight:{tk.WEIGHT_STRONG};">{label}{"s" * (len(texts) > 1)}:</span>'
            if len(texts) == 1:
                out.append(para(f"{strong} {texts[0]}"))
            elif texts:                             # one label, then a row per series
                out += [para(strong, bottom=tk.TIGHT)] + [bullet(x) for x in texts]
        if f.series and f.categories:
            out.append(_table(f, t, tk, escape))
        if f.value_axis or f.category_axis:
            axes = "; ".join(f"{n} axis: {escape(v)}" for n, v in (("Value", f.value_axis),
                                                                   ("Category", f.category_axis)) if v)
            out.append(para(axes + " (the chart's own words; units are not assumed).", small))
        out += [bullet(escape(l), small) for l in dict.fromkeys(f.limitations)]
    out.append(para(escape(SCOPE), small, tk.PAD))
    return "".join(out) + "</body>"


def _table(f, t, tk, escape):
    """The figure's values as stored: a row per category, a column per series; withheld or missing ones said."""
    cell = f'style="padding:{tk.TIGHT}px {tk.RELATED}px; border-bottom:{tk.HAIR}px solid {t["divider"]};"'
    head = "".join(f'<th align="right" {cell}>{escape(s.name or f"Unnamed series {s.order + 1}")}'
                   + (" (withheld)" if s.state in WITHHELD else "") + "</th>" for s in f.series)
    rows = []
    for i, label in f.categories:
        vals = "".join(f'<td align="right" {cell}>'
                       + ("withheld" if s.state in WITHHELD else escape(show(s, s.values[i])) if i in s.values else "missing")
                       + "</td>" for s in f.series)
        rows.append(f'<tr><td {cell}>{escape(label)}</td>{vals}</tr>')
    sources = sorted({SOURCE[s.state] for s in f.series if s.state in SOURCE})
    caption = ("Values: " + "; ".join(sources) + ".") if sources else "Values withheld: see below."
    return (f'<table cellspacing="0" style="margin-top:{tk.TIGHT}px; margin-bottom:{tk.TIGHT}px; '
            f'font-size:{tk.TEXT_SECONDARY}px;"><tr><th align="left" {cell}></th>{head}</tr>{"".join(rows)}</table>'
            f'<p style="margin-top:0; margin-bottom:{tk.RELATED}px; color:{t["secondary"]}; '
            f'font-size:{tk.TEXT_CAPTION}px;">{escape(caption)}</p>')
