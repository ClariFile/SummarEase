"""Setup only (needs the internet once): fetch the AI-brief model into models/llm.

Downloads Phi-3.5-mini-instruct (cpu int4, MIT) from the public Hugging Face repo, then verifies each file's
SHA-256. The app gives the model to onnxruntime-genai by path, verifies the same SHA-256 again at load, and never
downloads (summarease/brief.py, record 1.0). About 2.6 GB.
Run: python -m tools.fetch_llm_model
"""
import sys
import urllib.request

from summarease.brief import FILES, MODELS, _ok, available

BASE = ("https://huggingface.co/microsoft/Phi-3.5-mini-instruct-onnx/resolve/main/"
        "cpu_and_mobile/cpu-int4-awq-block-128-acc-level-4/")


def main():
    if not available():
        MODELS.mkdir(parents=True, exist_ok=True)
        for name in FILES:
            if _ok(name):
                continue
            print(f"downloading {name} …")
            req = urllib.request.Request(BASE + name, headers={"User-Agent": "SummarEase-setup"})
            with urllib.request.urlopen(req) as r, open(MODELS / name, "wb") as f:   # noqa: S310 (fixed https URL)
                while block := r.read(1 << 20):
                    f.write(block)
    available.cache_clear()     # the files just changed
    bad = [name for name in FILES if not _ok(name)]
    print("missing or corrupt: " + ", ".join(bad) if bad else "AI-brief model ready and verified in models/llm")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
