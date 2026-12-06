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
import re
import multiprocessing as mp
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
# How a brief is written, chosen per brief (read with the level, after the document's lines): casual, in the model's
# own plain words; exam, the document's own wording kept and only joined and trimmed, for revision.
STYLES = {"casual": "in your own words and sentences, in plain, clear English",
          "exam": "for exam revision. Keep the points' own wording: copy their words, terms and definitions exactly. "
                  "Do not paraphrase and do not replace any word with a synonym. Only join related sentences "
                  "(with 'and' or a comma) and drop repeated words and filler such as 'also' and 'as well'. "
                  "Example: 'X is a fundamental concept for Y. It is also used in building Z as well.' becomes "
                  "'X is a fundamental concept for Y and used in building Z.'"}
LENGTH = {"brief": "one or two sentences", "key": "a short paragraph of 3 to 4 sentences",
          "detailed": "a few short paragraphs, one per section", "comprehensive": "a thorough summary of several "
          "paragraphs that covers every section"}
MAX_NEW = {"brief": 100, "key": 220, "detailed": 420, "comprehensive": 640}   # tokens per level, then the
TAIL = 80               # sentence under way is finished, within this many more; past that, it is cut (whole_sentences)
SUFFIX_ROOM = 192       # tokens for the level and style instruction after the lines (exam: 125, measured)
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


# Exam (record 1.2): written from the shown level's lines one section at a time, so the model only ever sees a few
# lines and copies them; each sentence it writes is then checked against them (faithful).
EXAM_ASK = f"Rewrite these points as one short paragraph {STYLES['exam']} Keep every point."
EXAM_LINES = 4          # lines given to the model at a time: few enough that it copies them
EXAM_LIMIT = 900        # seconds for a whole Exam brief: every section is written in turn
STOP = frozenset("a an the and or but nor of to in on at by for with from into as is are was were be been being it its "
                 "this that these those which who whom whose when where while than then so such not no can may might "
                 "will would should must has have had do does did also very each both all any".split())


def _stem(word):
    for end in ("ing", "ed", "es", "s", "ly"):
        if len(word) > len(end) + 3 and word.endswith(end):
            return word[:-len(end)]
    return word


def _content(text):
    """The words that carry meaning, roughly stemmed: what a sentence must take from the document."""
    return [_stem(w) for w in re.findall(r"\w+", text.casefold()) if w not in STOP]


def faithful(sentence, lines, used):
    """The sentence if (nearly) all its meaningful words are the section's own; otherwise the document's own lines it
    was made from, word for word, in their order (each line once: `used` holds the ones given back already). A
    sentence that matches no line is dropped. Allows one new word in ten, for a joined or trimmed sentence."""
    words = _content(sentence)
    if not words:
        return ""
    source = [set(_content(l)) for l in lines]
    if sum(w not in set().union(*source) for w in words) <= len(words) // 10:
        used.update(i for i, ws in enumerate(source) if ws and len(ws & set(words)) >= 0.6 * len(ws))
        return sentence
    taken = [i for i, ws in enumerate(source) if i not in used and ws and len(ws & set(words)) >= 0.4 * len(ws)]
    if not taken:
        best = max(((len(ws & set(words)), i) for i, ws in enumerate(source) if i not in used), default=(0, -1))
        taken = [best[1]] if best[0] else []
    used.update(taken)
    return " ".join(lines[i] for i in taken)


EXAM_HEAD = f"<|system|>\n{SYSTEM}<|end|>\n<|user|>\n{EXAM_ASK}\n\nPoints:\n"   # read once per Exam brief


def exam_points(lines):
    """What is read for each chunk, after EXAM_HEAD: the chunk's lines (the document's words: never logged)."""
    return "\n".join(f"- {l}" for l in lines) + "<|end|>\n<|assistant|>\n"


def _write_exam(conn, og, model, tok, rid, sections, interrupted):
    """An Exam brief: for each (heading, lines), the heading as "# heading", then one paragraph of the section's
    sentences. The model is given EXAM_LINES lines at a time, so it copies rather than retells; each sentence is sent
    once it has been checked (faithful), and a line the model left out is given back word for word after its chunk,
    so no point is lost. False if a new message interrupted it."""
    first, gen, room, head = True, None, 0, tok.encode(EXAM_HEAD)
    for heading, section in sections:
        if not section:
            continue
        conn.send(("chunk", rid, ("" if first else "\n") + (f"# {heading}\n" if heading else "")))
        first, said = False, False

        def emit(text, lines, used):
            nonlocal said
            kept = faithful(text.strip().lstrip("-*• ").strip(), lines, used)
            if kept:
                conn.send(("chunk", rid, (" " if said else "") + kept))
                said = True
            return kept

        for k in range(0, len(section), EXAM_LINES):
            lines, used, out = section[k:k + EXAM_LINES], set(), []
            ids = tok.encode(exam_points(lines))
            limit = len(tok.encode(" ".join(lines))) + 40        # condensed: never longer than the lines themselves
            if gen is None or len(ids) + limit + TAIL > room:    # one generator, its instructions read once
                room = max(2048, 2 * (len(ids) + limit + TAIL))
                params = og.GeneratorParams(model)
                params.set_search_options(max_length=len(head) + room, do_sample=False)
                gen = og.Generator(model, params)
                gen.append_tokens(head)
            else:
                gen.rewind_to(len(head))
            gen.append_tokens(ids)
            stream, n, sentence = tok.create_stream(), 0, ""
            while not gen.is_done() and n < limit + TAIL:
                gen.generate_next_token()
                n += 1
                piece = stream.decode(gen.get_next_tokens()[0])
                if piece[:1].isspace() and sentence.rstrip().endswith(ENDS):
                    out.append(emit(sentence, lines, used))
                    sentence = ""
                    if n > limit:
                        break
                sentence += piece
                if interrupted(("prepare", "write", "exam", "cancel", "stop")):
                    return False
            if sentence.strip().endswith(ENDS):      # a sentence cut by the limit is dropped, not shown half
                out.append(emit(sentence, lines, used))
            given = set(_content(" ".join(out)))
            for i, line in enumerate(lines):         # a point the model left out comes back as the document has it
                words = set(_content(line))
                if i not in used and words and len(words & given) < 0.5 * len(words):
                    conn.send(("chunk", rid, (" " if said else "") + line))
                    said = True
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
    ("exam", request, [(heading, [line texts])]), ("cancel",),
    ("stop",). Out: ("lines", doc, lines), ("prepared", doc), ("chunk", request, text), ("done", request),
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
            conn.send(("failed", msg[1] if kind in ("write", "exam") else None, f"error in the AI ({type(e).__name__})"))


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
        """An Exam brief from [(heading, [line texts])]: needs no reading of the document first."""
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
