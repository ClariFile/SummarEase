# PyInstaller build of SummarEase: one folder, dist/SummarEase, with only what the app runs on.
# Build: installer\build.cmd (or: pyinstaller installer\summarease.spec --noconfirm, from the project folder).
# Ships: the summarease package and its imports, the icon, models/ (picture OCR and, when fetched, the AI brief's
# model) and Tesseract's English data for scanned PDFs. Not: tests, tools, docs, data/, or RapidOCR's own models
# (the app gives it its own by path, so it never downloads).
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

ROOT = Path(SPECPATH).parent
TESSDATA = Path(r"C:\Program Files\Tesseract-OCR\tessdata\eng.traineddata")   # Apache 2.0
ICON = ROOT / "assets" / "icons" / "summarease" / "summarease.ico"

datas = [(str(ICON), "assets/icons/summarease"),
         (str(ROOT / "models" / "ocr"), "models/ocr"),
         (str(ROOT / "LICENSE"), ".")]
if (ROOT / "models" / "llm").is_dir():
    datas.append((str(ROOT / "models" / "llm"), "models/llm"))
if TESSDATA.is_file():
    datas.append((str(TESSDATA), "tessdata"))      # where reader/ocr.py's bundled_tessdata() looks
datas += collect_data_files("rapidocr", excludes=["models/*"]) + copy_metadata("rapidocr")

a = Analysis(
    [str(ROOT / "installer" / "launch.py")],
    pathex=[str(ROOT)],
    binaries=collect_dynamic_libs("onnxruntime_genai") + collect_dynamic_libs("onnxruntime"),
    datas=datas,
    hiddenimports=["rapidocr", "onnxruntime_genai", "pillow_heif"],     # imported inside functions
    excludes=["tkinter", "pytest", "tools", "tests", "torch", "paddle", "openvino", "tensorrt", "MNN",
              "matplotlib", "IPython"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SummarEase", icon=str(ICON), console=False,
          upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="SummarEase", upx=False)
