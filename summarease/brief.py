"""An AI brief: the extractive summary rewritten into flowing prose, offline, by a small local model (Phi-3.5-mini
on ONNX Runtime). Record 1.0 (P3 confirmed): the model only rewrites the summary's own lines, never adds content.
It is grounded on those lines and told not to invent facts, numbers, names or dates; the lines stay on screen with
their page and section links so every claim can be checked. The brief is marked as AI-written (C8-style disclosure).

Like the picture-OCR models, the model is fetched once at setup into MODELS (python -m tools.fetch_llm_model) and
given to the engine by path, so normal use never downloads (C2). Each file's bytes are checked against a known
SHA-256 (DIGESTS) before use: a tampered or swapped model is refused and the summary is shown as its lines only, with
no brief. The model is public (MIT); the check is for integrity, not secrecy. No document text is ever logged.
"""
import hashlib
import logging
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
MAX_NEW_TOKENS = 400    # caps generation time whatever the level; the input is already budget-limited (C12)

SYSTEM = ("You are a careful summarizer. Rewrite the given points into a brief in your own words and sentences. "
          "Use ONLY the information in the points: do not add facts, numbers, names, dates or conclusions that are "
          "not there. Do not mention 'the document', 'the points' or 'the text'. Plain, clear English.")
LENGTH = {"brief": "one or two sentences", "key": "a short paragraph of 3 to 4 sentences",
          "detailed": "a few short paragraphs", "comprehensive": "a thorough summary of several paragraphs"}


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
    """Every model file is present and intact. Cached: the files do not change during a run (clear it after a fetch)."""
    return all(_ok(name) for name in FILES)


@cache
def engine():
    import onnxruntime_genai as og

    model = og.Model(str(MODELS))
    return model, og.Tokenizer(model)


def prompt_for(summary):
    """The grounded prompt: the summary's lines as points, with the instruction to rewrite only them and invent
    nothing. The lines are the document's words; this string is never logged."""
    points = "\n".join(f"- {l.text}" for l in summary.lines)
    return (f"<|system|>\n{SYSTEM}<|end|>\n<|user|>\nPoints:\n{points}\n\n"
            f"Write {LENGTH.get(summary.level, LENGTH['key'])} that captures these points.<|end|>\n<|assistant|>\n")


def _run(model, tok, prompt):
    import onnxruntime_genai as og

    ids = tok.encode(prompt)
    params = og.GeneratorParams(model)
    params.set_search_options(max_length=len(ids) + MAX_NEW_TOKENS, temperature=0.2, do_sample=True)
    gen = og.Generator(model, params)
    gen.append_tokens(ids)
    stream = tok.create_stream()
    out = []
    while not gen.is_done():
        gen.generate_next_token()
        out.append(stream.decode(gen.get_next_tokens()[0]))
    return "".join(out).strip()


def write(summary):
    """The summary's lines rewritten into prose, or "" when the model is missing/intact-check fails or there is
    nothing to rewrite. Grounded on the lines only; never logs the brief or the lines (document text)."""
    if not available() or not summary.lines:
        return ""
    model, tok = engine()
    return _run(model, tok, prompt_for(summary))


def summarize_with_brief(src, level, on):
    """Worker target: the extractive summary (summarize), plus an AI brief when `on` and the model is available. A
    brief failure never loses the summary: the lines are always returned."""
    from .summarize import summarize

    s = summarize(src, level)
    if on:
        try:
            s.brief_text = write(s)
        except Exception as e:      # the reason is the error's type only: no document text
            log.info("AI brief failed: %s", type(e).__name__)
    return s
