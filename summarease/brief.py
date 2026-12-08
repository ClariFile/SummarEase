"""An AI brief: the document's own lines rewritten into flowing prose, offline, by a small local model (Phi-3.5-mini
on ONNX Runtime, records 1.0 and 1.1, C16). It is written from the Detailed summary's lines (brief_source), whatever
level is chosen; the level only sets its length. It is told to add nothing that is not in those lines, which stay one
click away under it, with their references. It is marked as AI-written.

The model lives in its own process (Engine), started when a document opens: the model's files are checked against a
known SHA-256 once, it is loaded once, and it reads the document's lines in the background, so pressing Summarize
only adds a one-line instruction before the words start to come. Words are sent as they are written. A brief has a
time limit; past it, or on a crash, the process is stopped and started again next time. Like the picture-OCR models,
the model is fetched once at setup (python -m tools.fetch_llm_model) and given to the engine by path, so normal use
never downloads (C2). A tampered or swapped model is refused and summaries are shown as lines only. The model is
public (MIT): the check is for integrity, not secrecy. No document text is ever logged.
"""
import hashlib
import logging
import multiprocessing as mp
import re
import time
from functools import cache
from pathlib import Path

log = logging.getLogger(__name__)

MODELS = Path(__file__).resolve().parent.parent / "models" / "llm"
# Phi-3.5-mini-instruct, cpu int4 (MIT), from microsoft/Phi-3.5-mini-instruct-onnx. The custom configuration_phi3.py
# modeling file is not fetched: onnxruntime-genai reads genai_config.json and does not need (or run) it.
DIGESTS = {
    "config.json":
        "224de4f6a15b9d2a89695ec04b7f7ab2dd93a008a506979925e5a88cb5804974",
    "genai_config.json":
        "d1036a44e904c816c864931b961483eccf18e985dbd6797eecb33e01b626f580",
    "phi-3.5-mini-instruct-cpu-int4-awq-block-128-acc-level-4.onnx":
        "c4f05e6ef52f2588df181e566afbf5e8eeba097fece2fc8246770473a10225fd",
    "phi-3.5-mini-instruct-cpu-int4-awq-block-128-acc-level-4.onnx.data":
        "3351fe9cc669eba43e07fb3cec436078629d5145531a28bc36fe6d5ad7683eb8",
    "special_tokens_map.json":
        "474d699677e264edd3851559548cbbb61801ad8da6b249c81455007602313c34",
    "tokenizer.json":
        "d0f067e1e15cd0a36ebef3668024882cb67a80b86fb4b7b4b128481f0d474db7",
    "tokenizer_config.json":
        "a12badd3fb56adb29bc7cfe03cf6fa7e3e19dd3d7602b85ce6ed63d424f5f222",
}
FILES = tuple(DIGESTS)
SYSTEM = ("You are a careful summarizer. Use ONLY the information in the points: do not add facts, numbers, names, "
          "dates or conclusions that are not there. Do not mention 'the document', 'the points' or 'the text'.")
# How a Casual brief is written (read with the level, after the document's lines). Exam: EXAM_ASK below.
STYLES = {"casual": "in your own words and sentences, in plain, clear English"}
LENGTH = {"brief": "one or two sentences", "key": "a short paragraph of 3 to 4 sentences",
          "detailed": "a few short paragraphs, one per section", "comprehensive": "a thorough summary of several "
          "paragraphs that covers every section"}
MAX_NEW = {"brief": 100, "key": 220, "detailed": 420, "comprehensive": 640}   # tokens per level, then the
TAIL = 80               # sentence under way is finished, within this many more; past that, it is cut (whole_sentences)
SUFFIX_ROOM = 192       # tokens for the level and style instruction after the lines
CHUNK = 64              # the lines are read in chunks, so a new document can interrupt the reading
PREPARE_LIMIT = 180     # seconds to check and load the model and read a document's lines
WRITE_LIMIT = 240       # seconds from Summarize to the brief's last word (it may wait for the reading first)
TIMED_OUT = "it took longer than the time limit"
STOPPED = "the AI process stopped unexpectedly"


def _ok(name):
    """A model file is present and its bytes match the known SHA-256."""
    path = MODELS / name
    if not path.is_file():
        return False
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    if h.hexdigest() == DIGESTS[name]:
        return True
    log.warning("AI-brief model failed its integrity check and will not be used: %s", name)   # name only, no secrets
    return False


@cache
def available():
    """Every model file is present and intact (about 7 s for 2.6 GB: done once, in the model's process). Cached: the
    files do not change during a run (clear it after a fetch)."""
    return all(_ok(name) for name in FILES)


def installed():
    """Every model file is present: a quick look for the window (the full check runs in the model's process)."""
    return all((MODELS / name).is_file() for name in FILES)


@cache
def engine():
    import onnxruntime_genai as og

    model = og.Model(str(MODELS))
    return model, og.Tokenizer(model)


ENDS = (".", "!", "?", ".\"", "!\"", "?\"", ".)", ".”")


def whole_sentences(text):
    """The brief without an unfinished last sentence (one cut by the hard limit), unless that is all there is."""
    text = text.rstrip()
    if text.endswith(ENDS):
        return text
    cut = max(text.rfind(e + " ") for e in (".", "!", "?"))
    cut = max(cut, text.rfind(chr(10)))
    return text[:cut + 1].rstrip() if cut > 0 else text


# Exam (owner's choices, 2026-12-07 and 12-08): every point of the document (summarize.exam_sections), written by the
# model a few points at a time as near-exact notes: the point's own wording, shorter, a hard word swapped for a simpler
# one ("fundamental" for "basic"), under strict control (settle): a note stands only if it keeps the point's term,
# label, names, numbers and "not"/"can"/"must" words, adds none of those, keeps half its meaningful words and brings in
# few new ones, and is no longer than the point (_keeps); else the point is shown word for word. So every point is
# shown, once, in order, close to the document's words.
EXAM_ASK = ("Rewrite each point as a short exam note in simple words. Keep the point's own wording where you can: "
            "only cut filler, shorten, and swap a hard word for a simpler one. Keep every term, name, number and "
            "'not' exactly, and every technical term exactly as the point writes it. Use everyday words "
            "(use, not utilize; help, not assist), never short forms such as info or apps. Leave a blank (___) "
            "blank: never fill it in. Add nothing that is not in the point.\n"   # invented examples: no document's words
            "Example point: Scalability: the fundamental ability of a system to handle a growing amount of work by "
            "adding resources.\n"
            "Note: Scalability: the basic ability of a system to handle more work by adding resources.\n"
            "Example point: The garden was exquisite, and visitors frequently remarked that it could not be "
            "improved upon.\n"
            "Note: The garden was amazing; visitors often said it could not be improved.\n"
            "Write one note per line, in the same order.")
EXAM_LINES = 4          # points given to the model at a time: few enough that it keeps to them
EXAM_SHORT = 5          # a point of this many words or fewer (a title, a term) is shown as it is, never sent
EXAM_LIMIT = 900        # seconds for a whole Exam: every section is written in turn
STOP = frozenset("a an the and or but of to in on at by for with from into as is are was were be been being it its "
                 "this that these those which who whom whose when where while than then so such also very has have "
                 "had do does did".split())
MUST = frozenset("not no nor never without cannot can could may might will would should must all any each every both "
                 "only none".split())    # meaning words: a shortened point that drops one of its own is refused
COVER = 0.5             # a note keeps this share of its point's meaningful words (word stems: "drains" is "drain")
NEW = 0.4               # and at most this share of its own meaningful words are new (one, in a short note)
SHORT_FORMS = frozenset("info app apps approx govt dept tech stats".split())   # never in a note unless in its point


def _content(text):
    """The words that carry meaning, exactly as written (case aside)."""
    return [w for w in re.findall(r"\w+", text.casefold()) if w not in STOP]


def _label(point):
    """"term:" for a point written "Term: …" (a label of at most four words), else ""."""
    head, sep, _ = point.partition(": ")
    return head.casefold() + ":" if sep and len(head.split()) <= 4 else ""


def _stems(text):
    """Its meaningful words, each cut to five letters, so "drains", "drained" and "drainage" count as one word.
    ponytail: a crude stem, no dictionary; a real stemmer if it lets a different word through."""
    return {w[:5] for w in _content(text)}


def _names(point):
    """Words that must come through as written: numbers, acronyms ("NPK"), a blank to fill in ("___") and capitalised
    words inside a sentence."""
    out = set()
    for m in re.finditer(r"\w+", point):
        w, before = m.group(), point[:m.start()].rstrip()
        if any(c.isdigit() for c in w) or (len(w) > 1 and w.isupper()) or set(w) == {"_"} or \
                (w[0].isupper() and before and before[-1] not in ".!?:;"):
            out.add(w.casefold())
    return out


def _keeps(note, point):
    """Whether a note may stand for its point: it is no longer, starts with the point's label, keeps every MUST word
    and name (_names) of the point and adds none, keeps COVER of its meaningful words, and at most NEW of its own
    meaningful words (one, in a short note) are not the point's."""
    words, said = set(re.findall(r"\w+", note.casefold())), set(re.findall(r"\w+", point.casefold()))
    must = {w for w in said if w in MUST} | _names(point)
    added = {w for w in words - said if w in MUST or w in SHORT_FORMS or any(c.isdigit() for c in w)}
    have, mine = _stems(point), _stems(note)
    return bool(have) and len(note.split()) <= len(point.split()) and not added and must <= words \
        and note.casefold().startswith(_label(point)) and len(have & mine) >= COVER * len(have) \
        and len(mine - have) <= max(1, NEW * len(mine))


def settle(points, lines):
    """What is shown for a chunk of points, in their order: for each point, the note the model wrote for it (in order
    when it wrote one per point, else each line goes to the point it shares most words with), if it keeps the point
    (_keeps): of the lines it wrote for a point (it sometimes writes the point back first) and their joining, the
    shortest that keeps it; otherwise the point, word for word. Every point is shown once."""
    if len(lines) == len(points):
        mine = {i: [line] for i, line in enumerate(lines)}
    else:
        source, mine = [_stems(p) for p in points], {i: [] for i in range(len(points))}
        for line in lines:
            best = max(range(len(points)), key=lambda i: (len(source[i] & _stems(line)), -i))
            if source[best] & _stems(line):
                mine[best].append(line)
    def ended(note, point):                         # the point's full stop, if the note left it off; a colon only
        note = note if point.endswith(":") else note.rstrip(":").rstrip()          # if the point is a label
        return note + point[-1] if point[-1] in ".!?" and note[-1:].isalnum() else note

    out = []
    for i, point in enumerate(points):
        tries = mine.get(i, []) + ([" ".join(mine[i])] if len(mine.get(i, [])) > 1 else [])
        fit = [n for n in (ended(t, point) for t in tries) if n and _keeps(n, point)]
        out.append(min(fit, key=len) if fit else point)
    return out


EXAM_HEAD = f"<|system|>\n{SYSTEM}<|end|>\n<|user|>\n{EXAM_ASK}\n\nPoints:\n"   # read once per Exam


def exam_points(points):
    """What is read for each chunk, after EXAM_HEAD: the chunk's points (the document's words: never logged)."""
    return "\n".join(f"- {p}" for p in points) + "<|end|>\n<|assistant|>\n"


def _write_exam(conn, og, model, tok, rid, sections, interrupted):
    """Exam: for each (heading, points), the heading as "# heading", then one line per point, as settle() decides. The
    model is given EXAM_LINES points at a time; what it writes for them is checked once the chunk is done, and a chunk
    cut short still shows each of its points. False if a new message interrupted it."""
    first, gen, room, head = True, None, 0, tok.encode(EXAM_HEAD)

    def say(text):
        nonlocal first
        conn.send(("chunk", rid, ("" if first else "\n") + text))
        first = False

    for heading, section in sections:
        if heading:
            say(f"# {heading}")
        for k in range(0, len(section), EXAM_LINES):
            chunk = section[k:k + EXAM_LINES]
            points = [p for p in chunk if len(p.split()) > EXAM_SHORT]   # a title or a term: nothing to shorten,
            if not points:                                               # and the model would add to it
                for point in chunk:
                    say(point)
                continue
            ids = tok.encode(exam_points(points))
            limit = len(tok.encode(" ".join(points))) + 40      # condensed: never longer than the points themselves
            if gen is None or len(ids) + limit + TAIL > room:    # one generator, its instructions read once
                room = max(2048, 2 * (len(ids) + limit + TAIL))
                params = og.GeneratorParams(model)
                params.set_search_options(max_length=len(head) + room, do_sample=False)
                gen = og.Generator(model, params)
                gen.append_tokens(head)
            else:
                gen.rewind_to(len(head))
            gen.append_tokens(ids)
            stream, n, written = tok.create_stream(), 0, ""
            while not gen.is_done() and n < limit + TAIL:
                gen.generate_next_token()
                n += 1
                written += stream.decode(gen.get_next_tokens()[0])
                if written.endswith("\n") and (n > limit or       # past the length, where a line has ended, or a
                                               sum(1 for l in written.split("\n") if l.strip()) > len(points)):
                    break                                        # line per point and one spare: it rambles after
                if interrupted(("prepare", "write", "exam", "cancel", "stop")):
                    return False
            lines = [re.sub(r"^(note|copy)\s*\d*\s*:\s*", "", l.strip().lstrip("-*• ").strip(), flags=re.I)
                     for l in written.split("\n")]                  # "Note:" as in the examples is not the note's
            if not gen.is_done() and not written.endswith("\n"):
                lines = lines[:-1]                               # a line cut by the limit is not used half
            notes = iter(settle(points, [l for l in lines if l]))
            for point in chunk:
                say(next(notes) if point in points else point)
    return True


def prefix_for(lines):
    """The model's instructions and the document's lines: read once per document. Headings mark sections. These are
    the document's words: never logged."""
    points = "\n".join(f"Section: {l.text}" if l.kind == "heading" else f"- {l.text}" for l in lines)
    return f"<|system|>\n{SYSTEM}<|end|>\n<|user|>\nPoints:\n{points}\n\n"


def suffix_for(level, style="casual"):
    """The level's and the style's instruction: all that is read for each brief."""
    return (f"Write {LENGTH.get(level, LENGTH['key'])} that captures these points, "
            f"{STYLES.get(style, STYLES['casual'])}.<|end|>\n<|assistant|>\n")


def serve(conn):
    """The model's process. Messages in: ("prepare", doc, source), ("write", request, doc, level[, style]),
    ("exam", request, [(heading, [points])]), ("cancel",), ("stop",). Out: ("lines", doc, lines), ("prepared", doc),
    ("chunk", request, text), ("done", request),
    ("failed", request, reason), ("missing",). A new document stops the reading or writing in progress; a write or a
    cancel waits for the reading of its document to finish."""
    import onnxruntime_genai as og

    from .summarize import brief_source

    model = tok = gen = None
    doc, size = None, 0
    queued = []

    def interrupted(by):
        """A message of a kind in `by` has arrived (it is kept for after); others wait their turn."""
        while conn.poll():
            queued.append(conn.recv())
        return any(m[0] in by for m in queued)

    while True:
        msg = queued.pop(0) if queued else conn.recv()
        kind = msg[0]
        if kind == "stop":
            return
        if kind == "cancel":
            continue
        try:
            if model is None:
                if not available():
                    conn.send(("missing",))
                    continue
                model, tok = engine()
            if kind == "prepare":
                _, doc_id, src = msg
                gen, doc = None, None
                lines = brief_source(src)
                conn.send(("lines", doc_id, lines))
                ids = tok.encode(prefix_for(lines)) if lines else []
                params = og.GeneratorParams(model)
                params.set_search_options(max_length=len(ids) + SUFFIX_ROOM + max(MAX_NEW.values()) + TAIL,
                                          do_sample=False)
                g = og.Generator(model, params)
                for i in range(0, len(ids), CHUNK):
                    g.append_tokens(ids[i:i + CHUNK])
                    if interrupted(("prepare", "stop")):
                        break
                else:
                    gen, doc, size = g, doc_id, len(ids)
                    conn.send(("prepared", doc_id))
            elif kind == "exam":
                _write_exam(conn, og, model, tok, msg[1], msg[2], interrupted)
                conn.send(("done", msg[1]))
            elif kind == "write":
                _, rid, doc_id, level, *style = msg
                if doc != doc_id or gen is None or not size:
                    conn.send(("failed", rid, "the document's lines aren't ready"))
                    continue
                gen.rewind_to(size)
                gen.append_tokens(tok.encode(suffix_for(level, *style)))
                stream, n, last = tok.create_stream(), 0, ""
                limit = MAX_NEW.get(level, MAX_NEW["key"])
                while not gen.is_done() and n < limit + TAIL:
                    gen.generate_next_token()
                    n += 1
                    piece = stream.decode(gen.get_next_tokens()[0])
                    if n > limit and piece[:1].isspace() and last.rstrip().endswith(ENDS):
                        break               # past the level's length: stop where a sentence has ended
                    if piece:
                        conn.send(("chunk", rid, piece))
                        last = (last + piece)[-8:]
                    if interrupted(("prepare", "write", "exam", "cancel", "stop")):
                        break
                conn.send(("done", rid))
        except Exception as e:      # the reason is the error's type only: no document text
            log.info("AI brief failed: %s", type(e).__name__)
            gen, doc = None, None
            rid = msg[1] if kind in ("write", "exam") else None
            conn.send(("failed", rid, f"error in the AI ({type(e).__name__})"))


class Engine:
    """The window's handle on the model's process (serve). prepare() when a document opens; write() on Summarize;
    poll() from the window's timer returns what came back since. Bounded: a reading or a brief past its time limit, or
    a process that dies, is reported and the process is stopped; the next prepare() starts a new one."""

    def __init__(self, target=serve):
        self.target = target
        self.proc = self.conn = None
        self.rid = 0
        self.reading = None     # (doc, deadline) while the lines are read
        self.writing = None     # (request, deadline) while a brief is written

    @property
    def active(self):
        return bool(self.reading or self.writing)

    def _send(self, msg):
        if self.proc is None:
            ctx = mp.get_context("spawn")
            self.conn, child = ctx.Pipe()
            self.proc = ctx.Process(target=self.target, args=(child,), daemon=True)
            self.proc.start()
            child.close()
        self.conn.send(msg)

    def prepare(self, doc, src):
        self._send(("prepare", doc, src))
        self.reading = (doc, time.monotonic() + PREPARE_LIMIT)
        self.writing = None

    def write(self, doc, level, style="casual"):
        self.rid += 1
        self._send(("write", self.rid, doc, level, style))
        self.writing = (self.rid, time.monotonic() + WRITE_LIMIT)
        return self.rid

    def exam(self, sections):
        """Exam from [(heading, [points])]: needs no reading of the document first."""
        self.rid += 1
        self._send(("exam", self.rid, sections))
        self.writing = (self.rid, time.monotonic() + EXAM_LIMIT)
        return self.rid

    def cancel(self):
        if self.writing and self.proc is not None:
            self.conn.send(("cancel",))
        self.writing = None

    def poll(self):
        out = []
        if self.proc is None:
            return out
        try:
            while self.conn.poll():
                msg = self.conn.recv()
                out.append(msg)
                if msg[0] in ("prepared", "missing") or (msg[0] == "failed" and msg[1] is None):
                    self.reading = None
                if msg[0] in ("done", "failed") and self.writing and msg[1] == self.writing[0]:
                    self.writing = None
                if msg[0] == "missing":
                    self.close()
                    return out
        except (EOFError, OSError):
            return out + self._lost(STOPPED)
        now = time.monotonic()
        if any(job and now > job[1] for job in (self.reading, self.writing)):
            return out + self._lost(TIMED_OUT)
        return out

    def _lost(self, reason):
        """The process is stopped: what it was doing is reported failed."""
        out = [("failed", self.writing[0] if self.writing else None, reason)]
        self.close()
        return out

    def close(self):
        if self.proc is not None:
            try:
                self.conn.send(("stop",))
            except (OSError, ValueError):
                pass
            self.proc.join(1)
            if self.proc.is_alive():
                self.proc.kill()
                self.proc.join(1)
            self.conn.close()
        self.proc = self.conn = None
        self.reading = self.writing = None
