"""The locked evaluation of Visual explanations (figures.py). Run: python -m tools.figure_eval

The gates below were written before the suite was first run and are not tuned to it. The suite is generated from a
fixed seed: 100 chart occurrences (30 ordinary bar/column, 30 ordinary line, 20 problematic data/cache cases, 20
unsupported chart/axis cases) and 20 negative-control slides, in three decks (a deck holds at most 50 figures). Its
datasets are its own: the development cases (tests/test_figures.py) share no dataset with it, and the variants of one
dataset (literal values, a cache with a workbook, a cache alone, ...) stay together here.

Ground truth is the specs themselves: expect() works out, from the spec's numbers alone, which facts a correct
analysis states (the record's rules: extremes with ties, range and its percentage over a positive base, a line's
change and percentage change over a positive start, a steady rise or fall), or that it must abstain. Nothing here
calls the parser's helpers to decide what is right. Everything is synthetic and invented; nothing is written outside
a temporary folder, which is removed. Prints a Markdown report."""
import ctypes
import hashlib
import logging
import os
import platform
import random
import socket
import statistics
import sys
import tempfile
import time
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.environ.setdefault("CLASSIFILE_OCR", "off")

from figure_fixtures import make_deck, text_shape  # noqa: E402
from summarease import figures  # noqa: E402
from summarease.reader import read_document  # noqa: E402
from summarease.worker import Job  # noqa: E402

SEED = 20261207
GATES = {                                   # frozen before the first run; never relaxed silently
    "supported detection precision": (">=", 0.98),
    "supported detection recall": (">=", 0.98),
    "supported type classification": (">=", 1.0),
    "series/category/value associations": (">=", 1.0),
    "emitted claim precision (supported, consistent)": (">=", 1.0),
    "claim coverage of applicable facts": (">=", 0.95),
    "slide/object anchors": (">=", 1.0),
    "claims where abstention was required": ("<=", 0),
    "cache conflicts resolved silently": ("<=", 0),
    "detections on negative-control slides": ("<=", 0),
    "warm per-chart p95 (ms)": ("<=", 300),
    "ordinary deck incremental worker peak (MiB)": ("<=", 128),
    "cancellation response (s)": ("<=", 2.0),
    "source files changed": ("<=", 0),
    "network attempts": ("<=", 0),
    "log records from the analysis": ("<=", 0),
}
WORDS = ["Alder", "Birch", "Cedar", "Dune", "Ember", "Fjord", "Grove", "Heath", "Inlet", "Juniper", "Kelp", "Loam"]
PERIODS = [["Q1", "Q2", "Q3", "Q4"], ["Jan", "Feb", "Mar", "Apr", "May", "Jun"], ["2019", "2020", "2021", "2022",
           "2023"], ["Week 1", "Week 2", "Week 3", "Week 4", "Week 5", "Week 6", "Week 7"], ["Morning", "Noon",
           "Evening"]]


# -- the suite --------------------------------------------------------------------------------------------------
def _values(rng, n, fmt):
    if fmt == "0%":
        return [f"{rng.randint(1, 99) / 100:.2f}" for _ in range(n)]
    pick = rng.random()
    if pick < 0.2:
        return [rng.randint(-40, 40) for _ in range(n)]
    if pick < 0.4:
        return [f"{rng.randint(10, 999) / 10:.1f}" for _ in range(n)]
    return [rng.randint(1, 120) for _ in range(n)]


def ordinary(rng, kind, i):
    """An ordinary chart of kind ("bar", "column" or "line"), with its placement varied."""
    cats = rng.choice(PERIODS) if kind == "line" else rng.sample(WORDS, rng.randint(3, 7))
    fmt = rng.choice(["General"] * 6 + ["0%", "$#,##0", "0.0"])
    series = []
    for j in range(rng.randint(1, 3)):
        vals = _values(rng, len(cats), fmt)
        if kind != "line" and rng.random() < 0.3:
            vals[-1] = vals[0]                          # a tie
        if kind == "line" and rng.random() < 0.3:
            vals = sorted(vals, key=Decimal, reverse=rng.random() < 0.5)    # a steady rise or fall (ties possible)
        if kind == "line" and rng.random() < 0.1:
            vals[0] = 0                                 # no percentage change from zero
        series.append((f"{rng.choice(['Plot', 'Site', 'Trial', 'Group'])} {chr(65 + j)}", vals))
    spec = dict(kind=kind, cats=cats, series=series, fmt=fmt, title=f"Invented chart {i}" if rng.random() < 0.7
                else None, data=rng.choice(["cache+workbook"] * 4 + ["literal"]))
    place = rng.random()
    if place < 0.15:
        spec.update(in_group=True)
    elif place < 0.25:
        spec.update(cx=500000, cy=300000)               # a small chart
    elif place < 0.32:
        spec.update(rot=rng.choice([5400000, 900000]))
    elif place < 0.38:
        spec.update(harmless_ext=True)
    return spec


def problematic(rng):
    """(spec, expected outcome) for the 20 data/cache cases."""
    base = lambda kind="column": ordinary(random.Random(rng.random()), kind, 0) | dict(data="cache+workbook", rot=0,
                                                                                        fmt="General")
    cases = []
    for kind in ("column", "line"):
        cases += [(base(kind) | dict(data="cache"), "qualified"), (base(kind) | dict(data="workbook"), "qualified"),
                  (base(kind) | dict(data="external"), "qualified")]
    b = base()
    cases.append((b | dict(conflict={"B2": 12345}), "conflict"))
    b = base("line")
    cases.append((b | dict(conflict={"B1": 777}), "conflict"))             # the series name disagrees
    b = base("line")
    b["series"] = [(n, [None] + v[1:]) for n, v in b["series"]]
    cases.append((b, "abstain"))                                              # a missing first point
    b = base()
    cases.append((b | dict(raw_pts={0: '<c:pt idx="0"><c:v>1</c:v></c:pt><c:pt idx="0"><c:v>2</c:v></c:pt>'}),
                  "abstain"))
    cases.append((base() | dict(raw_pts={0: '<c:pt idx="0"><c:v>n/a</c:v></c:pt>'}), "abstain"))
    cases.append((base() | dict(raw_pts={0: '<c:pt idx="99"><c:v>3</c:v></c:pt>'}), "abstain"))
    cases.append((base() | dict(hidden_row=2), "abstain"))
    cases.append((base() | dict(formula=True), "claims"))                      # stored results, said not recalculated
    cases.append((base() | dict(no_chart_part=True), "failed"))
    cases.append((base() | dict(chart_xml="<c:chartSpace><c:chart>"), "failed"))
    cases.append((base() | dict(dtd=True), "failed"))
    cases.append((base() | dict(big=True), "skipped"))
    cases.append((base() | dict(big_book=True), "qualified"))
    cases.append((base() | dict(cat_mismatch=True, series=base()["series"][:1] * 2), "abstain"))
    assert len(cases) == 20
    return cases


UNSUPPORTED = [dict(grouping="stacked"), dict(grouping="percentStacked"), dict(kind="line", grouping="stacked"),
               dict(kind="line", grouping="percentStacked"), dict(group="bar3DChart"), dict(group="pieChart"),
               dict(group="doughnutChart"), dict(group="areaChart"), dict(group="scatterChart"),
               dict(group="radarChart"), dict(combo=True), dict(secondary=True), dict(log=True), dict(pivot=True),
               dict(date_axis=True), dict(multi_level=True), dict(filtered=True), dict(unknown_ext=True),
               dict(disp_units=True), dict(chartex=True)]
NEGATIVE = [
    text_shape("Revenue rose 12% to 340 in 2023; costs fell from 80 to 60."),
    text_shape("Figure 3: growth by week (cm)"),
    '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="40" name="Table"/><p:cNvGraphicFramePr/><p:nvPr/>'
    '</p:nvGraphicFramePr><p:xfrm><a:off x="0" y="0"/><a:ext cx="100" cy="100"/></p:xfrm><a:graphic>'
    '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table"><a:tbl><a:tr><a:tc><a:txBody>'
    '<a:bodyPr/><a:p><a:r><a:t>12</a:t></a:r></a:p></a:txBody></a:tc></a:tr></a:tbl></a:graphicData></a:graphic>'
    '</p:graphicFrame>',
    '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="41" name="Diagram"/><p:cNvGraphicFramePr/><p:nvPr/>'
    '</p:nvGraphicFramePr><p:xfrm><a:off x="0" y="0"/><a:ext cx="100" cy="100"/></p:xfrm><a:graphic>'
    '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/diagram"/></a:graphic></p:graphicFrame>',
    '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="42" name="Object"/><p:cNvGraphicFramePr/><p:nvPr/>'
    '</p:nvGraphicFramePr><p:xfrm><a:off x="0" y="0"/><a:ext cx="100" cy="100"/></p:xfrm><a:graphic>'
    '<a:graphicData uri="http://schemas.openxmlformats.org/presentationml/2006/ole"/></a:graphic></p:graphicFrame>',
    '<p:pic><p:nvPicPr><p:cNvPr id="43" name="Picture of a chart"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
    '<p:blipFill><a:blip r:embed="rIdMissing"/></p:blipFill><p:spPr/></p:pic>',
    '<p:grpSp><p:nvGrpSpPr><p:cNvPr id="44" name="Group"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
    + text_shape("Axis 0 10 20 30", 45) + text_shape("Legend: Plot A", 46) + '</p:grpSp>',
    "",
]


def suite():
    """[(deck slides, [(group, expected outcome)] per chart in order)] for three decks, plus the negative slides."""
    rng = random.Random(SEED)
    items = [(ordinary(rng, rng.choice(["bar", "column"]), i), "bar/column", "claims") for i in range(30)]
    items += [(ordinary(rng, "line", 30 + i), "line", "claims") for i in range(30)]
    items += [(s, "problematic", o) for s, o in problematic(rng)]
    for i, u in enumerate(UNSUPPORTED):
        spec = ordinary(rng, u.get("kind", "column"), 80 + i) | dict(rot=0, data="cache+workbook", fmt="General") | u
        items.append((spec, "unsupported", "abstain" if any(k in u for k in ("filtered", "unknown_ext", "disp_units"))
                      else "unsupported"))
    rng.shuffle(items)
    repeat = next(i for i, (s, g, o) in enumerate(items) if g == "bar/column" and not s.get("rot"))
    negatives = [NEGATIVE[i % len(NEGATIVE)] for i in range(20)]
    decks, k = [], 0
    for d in range(3):
        slides, meta = [], []
        take = items[k:k + (34 if d < 2 else len(items))]
        k += len(take)
        for n in range(0, len(take), 3):
            slides.append([spec for spec, _, _ in take[n:n + 3]])
            meta += [(g, o) for _, g, o in take[n:n + 3]]
            if negatives and n % 6 == 0:
                slides.append([negatives.pop()])
        decks.append((slides, meta))
    return decks, items[repeat]


# -- the oracle -------------------------------------------------------------------------------------------------
def _d(v):
    return Decimal(str(v))


def expect(spec, outcome):
    """The facts a correct analysis states for this spec ([] when it must abstain), worked out from its numbers."""
    if outcome not in ("claims", "qualified"):
        return set()
    out, line, percent = set(), spec["kind"] == "line", "%" in spec.get("fmt", "General")
    for j, (_, vals) in enumerate(spec["series"]):
        if any(v is None for v in vals) or len(vals) < 2:
            continue
        v = [_d(x) for x in vals]
        hi, lo = max(v), min(v)
        steady = ""
        if line:
            change = v[-1] - v[0]
            ups = [b > a for a, b in zip(v, v[1:])]
            downs = [b < a for a, b in zip(v, v[1:])]
            steady = ("rising" if all(ups) else "falling" if all(downs) else "") if len(v) >= 3 else ""
            out.add(("change", j, v[0], v[-1], change, steady))
            pct = None if percent or v[0] <= 0 else (change / v[0] * 100).quantize(Decimal("0.1"), ROUND_HALF_UP)
            out.add(("pct_change", j, v[0], v[-1], change, pct))
        if hi == lo:
            out.add(("equal", j, hi))
            continue
        if line and steady:
            continue
        out.add(("extremes", j, tuple(spec["cats"][i] for i in range(len(v)) if v[i] == hi), hi,
                 tuple(spec["cats"][i] for i in range(len(v)) if v[i] == lo), lo))
        if not line:
            pct = None if percent or lo <= 0 else ((hi - lo) / lo * 100).quantize(Decimal("0.1"), ROUND_HALF_UP)
            out.add(("range", j, hi, lo, hi - lo, pct))
    return out


def triples(spec):
    return {(name, spec["cats"][i], _d(v))
            for name, vals in spec["series"] for i, v in enumerate(vals) if v is not None}


def got_triples(fig):
    labels = dict(fig.categories)
    return {(s.name, labels.get(i), v) for s in fig.series for i, v in s.values.items()}


# -- running it -------------------------------------------------------------------------------------------------
def run_worker(path):
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    started, job, n = time.perf_counter(), Job(figures.run, str(path), sha, 1, time_limit=figures.TOTAL_SECONDS), 0
    while (res := job.poll()) is None or res[0] == "figure":
        n += res is not None
        time.sleep(0.005)
    return res, time.perf_counter() - started, n


def machine():
    class Mem(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in (
            "total", "avail", "tpf", "apf", "tv", "av", "aev")]
    ram = "unknown"
    if sys.platform == "win32":
        m = Mem()
        m.len = ctypes.sizeof(m)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        ram = f"{m.total / 2**30:.1f} GiB"
    return f"{platform.platform()}; {platform.processor()}; {os.cpu_count()} logical CPUs; RAM {ram}; " \
           f"Python {platform.python_version()}"


def main():
    decks, (ordinary_spec, _, _) = suite()
    counts, outcomes, timings, records, network = {}, {}, [], [], []

    def tally(key, right, out_of=1):
        """counts[key] = [right, out of]."""
        c = counts.setdefault(key, [0, 0])
        c[0] += int(right)
        c[1] += out_of

    def outcome_of(group, state):
        outcomes.setdefault(group, {}).setdefault(state, 0)
        outcomes[group][state] += 1

    with tempfile.TemporaryDirectory(prefix="summarease-figeval-") as tmp:
        tmp = Path(tmp)
        paths, metas = [], []
        for n, (slides, meta) in enumerate(decks, 1):
            if n == 1:                              # a repeated occurrence of the deck's first chart, on slide 1
                k = len(slides[0])
                slides[0].append(dict(reuse=1, x=3000000))
                meta = meta[:k] + [meta[0]] + meta[k:]
            path = tmp / f"locked{n}.pptx"
            paths.append(path)
            metas.append((make_deck(path, slides), meta))
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}

        # in-process: the analysis's answers, its timing, and that it neither logs nor touches the network
        class Catch(logging.Handler):
            def emit(self, record):
                records.append(record)
        catcher, real_socket = Catch(), socket.socket
        logging.getLogger().addHandler(catcher)
        socket.socket = lambda *a, **k: network.append(1) or real_socket(*a, **k)
        try:
            results = []
            for p in paths:
                for rep in range(4):        # the first run is cold in this process; the rest are warm
                    stamps = [time.perf_counter()]
                    figs = figures.analyse(p.read_bytes(), send=lambda f: stamps.append(time.perf_counter()))
                    if rep:
                        timings += [(b - a) * 1000 for a, b in zip(stamps, stamps[1:])]
                results.append(figs)
        finally:
            socket.socket = real_socket
            logging.getLogger().removeHandler(catcher)

        negatives = 0
        for (anchors, meta), figs in zip(metas, results):
            found = {(f.slide, f.shape_id): f for f in figs}
            expected = {(s, i): (spec, m) for (s, i, spec), m in zip(anchors, meta)}
            negatives += len(set(found) - set(expected))
            for f in figs:                          # every detection must be an expected occurrence
                tally("detect_precision", (f.slide, f.shape_id) in expected)
            for key, (spec, (group, outcome)) in expected.items():
                f = found.get(key)
                supported = group in ("bar/column", "line")
                tally("anchor", f is not None)
                if supported:
                    tally("detect_recall", f is not None)
                if f is None:
                    outcome_of(group, "missed")
                    continue
                want, have = expect(spec, outcome), {cl.fact for cl in f.claims}
                if supported:
                    tally("type", f.kind == spec["kind"])
                    tally("assoc", got_triples(f) == triples(spec))
                    tally("emitted", len(have & want), len(have))
                if want:
                    tally("coverage", len(have & want), len(want))
                else:
                    tally("abstain_violations", bool(have))
                if outcome == "qualified":
                    tally("qualified support", bool(f.claims) and all(cl.support == "partial" for cl in f.claims))
                if outcome == "conflict":
                    tally("conflict", f.status == "conflicting" and not f.claims)
                if outcome in ("failed", "skipped", "unsupported"):
                    state = "correct" if f.status == outcome and not have else "wrong"
                elif have - want or (supported and f.kind != spec["kind"]):
                    state = "wrong"
                elif want and f.status in ("skipped", "failed"):
                    state = "skipped"
                elif want and not have:
                    state = "abstained"
                else:
                    state = "correct"
                outcome_of(group, state)

        # the text path (the reader, as SummarEase reads a PPTX today), on the same supported charts
        text_values = [0, 0]
        for p, (anchors, meta) in zip(paths, metas):
            units = {u.index: u.text for u in read_document(p).record.units}
            for (s, _, spec), (group, _) in zip(anchors, meta):
                if group in ("bar/column", "line"):
                    for _, cat, v in triples(spec):
                        text_values[1] += 1
                        text_values[0] += cat in units[s] and str(v) in units[s]

        # resources, through the real worker: a fresh process per run (cold), its memory capped and measured there
        small = tmp / "ordinary.pptx"
        make_deck(small, [[ordinary_spec]])
        res, cold_small, _ = run_worker(small)
        peak = lambda r: (r[1]["peak"] - r[1]["base"]) / 2**20 if r[0] == "ok" and r[1]["peak"] else None
        res_big, cold_big, n_big = run_worker(paths[0])
        # cancellation mid-analysis: a heavy deck (50 charts of 2 x 2,000 points), cancelled once a figure is in
        heavy = tmp / "heavy.pptx"
        cats = [f"P{i}" for i in range(2000)]
        make_deck(heavy, [[dict(kind="line", cats=cats, series=[("A", list(range(2000))), ("B", [7] * 2000)])]] * 50)
        job = Job(figures.run, str(heavy), hashlib.sha256(heavy.read_bytes()).hexdigest(), 1,
                  time_limit=figures.TOTAL_SECONDS)
        while (msg := job.poll()) is None:
            time.sleep(0.005)
        mid = msg[0] == "figure" and job._proc.is_alive()
        t0 = time.perf_counter()
        job.cancel()
        cancel_s = time.perf_counter() - t0
        assert not job._proc.is_alive()
        changed = sum(hashlib.sha256(p.read_bytes()).hexdigest() != h for p, h in before.items())

    ratio = lambda k: counts[k][0] / counts[k][1] if counts.get(k, [0, 0])[1] else float("nan")
    p95 = statistics.quantiles(timings, n=20)[18]
    measured = {
        "supported detection precision": ("detect_precision", ratio("detect_precision")),
        "supported detection recall": ("detect_recall", ratio("detect_recall")),
        "supported type classification": ("type", ratio("type")),
        "series/category/value associations": ("assoc", ratio("assoc")),
        "emitted claim precision (supported, consistent)": ("emitted", ratio("emitted")),
        "claim coverage of applicable facts": ("coverage", ratio("coverage")),
        "slide/object anchors": ("anchor", ratio("anchor")),
        "claims where abstention was required": ("abstain_violations", counts["abstain_violations"][0]),
        "cache conflicts resolved silently": ("conflict", counts["conflict"][1] - counts["conflict"][0]),
        "detections on negative-control slides": (None, negatives),
        "warm per-chart p95 (ms)": (None, p95),
        "ordinary deck incremental worker peak (MiB)": (None, peak(res)),
        "cancellation response (s)": (None, cancel_s if mid else None),
        "source files changed": (None, changed),
        "network attempts": (None, len(network)),
        "log records from the analysis": (None, len(records)),
    }
    print("# Visual explanations: locked evaluation\n")
    print(f"Seed {SEED}; analysis {figures.VERSION}; {time.strftime('%Y-%m-%d')}. Machine: {machine()}.\n")
    print("| Gate | Target | Measured | Count | Result |\n|---|---|---|---|---|")
    failed = 0
    for name, (op, target) in GATES.items():
        key, v = measured[name]
        ok = v is not None and (v >= target if op == ">=" else v <= target)
        failed += not ok
        n = counts.get(key)
        shown = "unavailable" if v is None else f"{v:.3f}" if isinstance(v, float) else str(v)
        print(f"| {name} | {op} {target} | {shown} | {f'{n[0]}/{n[1]}' if n else ''} | {'pass' if ok else 'FAIL'} |")
    print("\n## Outcomes by group (occurrences)\n\n| Group | correct | wrong | abstained | skipped | missed |\n"
          "|---|---|---|---|---|---|")
    for g in ("bar/column", "line", "problematic", "unsupported"):
        o = outcomes.get(g, {})
        print(f"| {g} | {o.get('correct', 0)} | {o.get('wrong', 0)} | {o.get('abstained', 0)} | "
              f"{o.get('skipped', 0)} | {o.get('missed', 0)} |")
    print(f"\nQualified (unchecked) values carried 'partial' support: {counts['qualified support'][0]}/"
          f"{counts['qualified support'][1]}. Conflicts reported as conflicting with no claims: "
          f"{counts['conflict'][0]}/{counts['conflict'][1]}.")
    print(f"\nBaseline, the existing text path (reader and its OCR labels): it states none of the "
          f"{counts['coverage'][1]} applicable facts, because the reader skips charts; a supported value appears "
          f"with its category in the slide's extracted text for {text_values[0]}/{text_values[1]} values.")
    print(f"\nTimings: {len(timings)} warm per-chart times in-process (time between finished figures, after the file "
          f"is read): median {statistics.median(timings):.1f} ms, p95 {p95:.1f} ms, max {max(timings):.1f} ms. Cold, "
          f"through a fresh worker process (spawn and imports included): a 1-chart deck {cold_small:.2f} s; the "
          f"first locked deck {cold_big:.2f} s ({n_big} figures).")
    capped = res[1].get("capped") if res[0] == "ok" else None
    big = peak(res_big)
    print(f"\nMemory: the worker's committed bytes, its job object's peak minus its level before analysis (Windows; "
          f"cap {figures.MEMORY // 2**20} MiB, set: {capped}): 1-chart deck "
          f"{'unavailable' if peak(res) is None else f'{peak(res):.1f} MiB'}; first locked deck "
          f"{'unavailable' if big is None else f'{big:.1f} MiB'}. "
          f"Cancellation: {cancel_s * 1000:.1f} ms from cancel() to "
          f"the worker gone, cancelled mid-analysis of a 50-chart heavy deck: {mid}.")
    print(f"\n{'All gates pass.' if not failed else f'{failed} gate(s) FAILED.'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
