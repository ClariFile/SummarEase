<p align="center"><img src="assets/readme/banner.svg" alt="SummarEase: short summaries of long documents, made on your own computer" width="100%"></p>

SummarEase is a Windows app that summarizes documents, pasted text and photos. It works offline: nothing you open or
paste is sent anywhere by SummarEase. Every summary line is taken word for word from the document and links back to
its page, slide or section, so you can check it.

## Four levels of detail

<p align="center"><img src="assets/readme/levels.svg" alt="Four levels: Brief, Key points, Detailed and Comprehensive" width="100%"></p>

Each level includes the lines of the one before it.

## What it does

| | |
|---|---|
| **Reads** | PDF, PPTX, DOCX, ODT, JPG, PNG and HEIC files, pasted text and pasted pictures |
| **Shows the source** | The original and its summary side by side: click a reference to see its place in the original |
| **Writes a brief** | An optional local language model puts the lines into flowing prose (Casual) or revision notes (Exam), marked as AI-written |
| **Explains charts** | Bar, column and line charts in PowerPoint files, from the chart's own stored values |
| **Copies and exports** | To the clipboard, a searchable PDF or a Word file |
| **Says what it missed** | Text read from pictures is marked, and anything that could not be read is listed |

Your documents are only read, never changed. An export is always a new file, saved where you choose.

## Run it

You need Windows and Python 3.12. Setup uses the internet to fetch packages and models; normal use does not.

```
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m tools.fetch_ocr_models
.venv\Scripts\python -m tools.fetch_llm_model
.venv\Scripts\python -m summarease.app
```

- `fetch_ocr_models` gets the models that read text in photos and pictures.
- `fetch_llm_model` gets the model for the written brief (about 2.6 GB). Skip it and summaries are shown as lines only.
- Scanned PDFs also need [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) with its English data.
- Word, PowerPoint and ODT pages are drawn by your installed Microsoft Office, which may go online itself.

## Build the installer

With [Inno Setup 6](https://jrsoftware.org/isinfo.php) installed and both models fetched:

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
installer\build.cmd
```

The setup is written to `dist\installer`. Keep its `.exe` and `.bin` files together.

## Run the tests

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -m "not ocr"
```

Leave out `-m "not ocr"` to include the slower tests that run real text recognition.

## Good to know

- English documents only, for now.
- The written brief can occasionally rephrase something inexactly. The lines it was written from are one click away.
- Pasted text is kept in memory only and is never stored.

## Licence

[GNU Affero General Public License, version 3](LICENSE). The libraries and models SummarEase uses, with their
licences, are listed in the app under Help.
