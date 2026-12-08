# Decision Record — SummarEase

Version 1.4 · 2026-12-08

**Status:** authoritative. Only the owner can change it. Every change goes in the changelog at the end.
Confirmed entries come from ClassiFile's decision record (A11) and the owner's decisions. Proposals are kept apart
and are not rules until the owner confirms them. **[Default]** marks a starting value that changes only with
evidence (`EVALUATION.md`) and the owner's approval.

## Confirmed

**C1 A separate project.**
- Own folder, environment and repository. Usable on its own.
- ClassiFile may use SummarEase only after asking the user each time. It finds an installed SummarEase through a
  registration file in `%LOCALAPPDATA%\ClariFile`. Each app works without the other.

**C2 Offline.** Documents are processed on the computer. No paid API. Installation and model downloads may use
the internet; normal use does not.

**C3 User-facing.** It accepts documents (PDF, PPTX, DOCX, ODT), pasted text, and (since 0.6) camera photos and
scans (JPG, PNG, HEIC/HEIF).
- A photo is read by OCR, offline, as one page: its text is OCR text everywhere (C12) and what couldn't be read is
  said (C8). The photo is only read; any straightening or cleaning happens in memory.
- Nothing is claimed about how well real phone photos read until the owner's own photos are measured
  (`EVALUATION.md`).

**C4 At least three summary levels.** Four, since 0.2 (C12).

**C5 A readable text view.** Formatting may change layout only (line breaks, headings, lists, spacing), never the
words.

**C6 Copy and Export.**
- Copy puts the text on the clipboard.
- Export creates a searchable PDF or a Word file.
- Exports are new files, made only on request and saved where the user chooses. Originals are never changed.
- What is exported: C14.

**C7 Content only.** Summaries come from the document's content, never from its file name.

**C8 Gaps are disclosed.** Parts that couldn't be read (for example, where OCR found no text) are said in the
summary.

**C9 Pasted text** is not stored unless the user chooses to store it.

**C10 English first.** Other languages come later.

**C11 Look.** The SummarEase colour is violet (#6C47FF), and it uses the SummarEase icon.

**C12 Four levels** (confirmed in 0.2, was P1): Minimum, Key points, By section, Maximum.
- **Names shown to users** (since 0.4), each with a one-line explanation; the definitions and budgets below are
  unchanged:
  - *Brief* (Minimum): the main takeaway.
  - *Key points* (the default level): the main points.
  - *Detailed* (By section): section by section.
  - *Comprehensive* (Maximum): the fullest useful summary, never a copy of the document.
- **What a line is.** Every summary line is a sentence, a bullet or a line taken from the document, word for word,
  with a correct link to its page, slide or section. Nothing is reworded, joined or invented (C13).
- **What each level contains.**
  - *Minimum:* the gist, in 1 to 3 lines.
  - *Key points:* the document's main points, in document order.
  - *By section:* each section's heading (a heading, a slide title, or a page range when there are no headings),
    with up to 3 lines under it. Every section that has readable text appears.
  - *Maximum:* every section, with more lines each; the most a summary shows short of the readable text (C5).
- **Length budgets [Default]**, in words of the document's readable text (W). A level never goes over its budget.

  | Level | Budget | Lines |
  |---|---|---|
  | Minimum | the larger of 30 words and 3% of W | 1 to 3 |
  | Key points | the larger of 80 words and 10% of W | at most 12 |
  | By section | the larger of 150 words and 20% of W | at most 3 per section |
  | Maximum | 40% of W | no fixed limit |

  The owner accepted these budgets in 0.3 as starting defaults; they are tuned in M2 with the rubric
  (`EVALUATION.md`).

  Comprehensive's budget is at least Detailed's (confirmed in 0.5), so the levels stay nested: below 375 words,
  40% of W is less than Detailed's floor of 150 words.

  A document shorter than a level's floor may be shown whole at that level, still as linked source lines.
- **Each higher level includes the sources of the level below:** every line of Minimum is in Key points, every
  line of Key points is in By section, and every line of By section is in Maximum. A line appears once per level.
- **Slides** are summarized by their structure, not by ranking sentences: a slide contributes its title and its
  top-level bullets, in slide order. Sub-bullets appear only at Maximum. Speaker notes appear only at Maximum,
  marked as notes. Which slides reach the lower levels is the method's choice (`MILESTONES.md`, M2).
- **OCR text** is marked wherever it appears and is trusted less: it never stands alone at Minimum when the
  document has native text.

**C13 Extractive first** (confirmed in 0.2, was P2): summaries are made of sentences, bullets and lines taken from
the document. Later rewriting into prose is the AI brief (C16, confirmed in 1.0): an added view built only from
these lines; the extractive summary stays the base and is unchanged.

**C14 What Export exports** (confirmed in 0.3, was P6):
- The summary (the level on screen, each line with its page, slide or section) and the readable text (C5), each
  as a new PDF with real, searchable text or as a Word file.
- The Word file is built with the standard library (no new dependency); the PDF with PyMuPDF, already installed.
- A searchable copy of a scanned document (its pages with the OCR text laid under them) is not in v1. It stays a
  possible later feature: it would be a new file made on request, so it is allowed.

**C15 OCR engine for pictures** (confirmed in 0.7): photos, scans as pictures and pasted or dropped pictures are read
by RapidOCR (PaddleOCR's detector and English recogniser, PP-OCRv5, on ONNX Runtime), offline.
- Allowed as an ML library under the project rules: rapidocr, onnxruntime and opencv-python-headless, with their
  own requirements. Licences: Apache 2.0, MIT and BSD, compatible with AGPL-3.0.
- The models are fetched once at setup and given to the engine by path; normal use never downloads (C2).
- The models are public, not secret (Apache 2.0): they are not hidden or obfuscated, which a desktop app cannot
  do and which would fight the AGPL. Their bytes are checked against a known SHA-256 at load (integrity, not
  secrecy): a tampered or swapped model is refused and pictures are then said to be unread (C8).
- Its text is OCR text everywhere (C12). Lines it is unsure of, or that the junk filter drops, are not shown and
  are said to be unread (C8).
- Scanned PDFs keep Tesseract through the copied reader. Using RapidOCR there would be a proposal upstream to
  ClassiFile's reader.
- Chosen on evidence from a trial (2026-12-06): on the owner's own photo of a screen, and on made-up headlines,
  photos and screenshots (80/80 each, against Tesseract's 71, 78 and 80). That is not an accuracy claim (C3).

**C16 AI brief** (confirmed in 1.0, was P3): the on-screen summary may be rewritten into flowing prose by a small
local model (Phi-3.5-mini, int4, on ONNX Runtime through onnxruntime-genai), offline. A setting turns it on; it is
on when a model is installed, and the summary is shown as its lines only when it is off or no model is installed.
- It rewrites only extractive summary lines and adds no content: its instructions forbid new facts, numbers,
  names, dates or conclusions. A Casual brief is written from the Detailed level's lines (at most 350 words)
  whatever level is shown, so it works on short documents too; the level sets only its length (since 1.1). An Exam
  brief is written from the shown level's own lines (since 1.2). The lines a brief was written from are shown with
  their references (on request for Casual; Exam's are the level's lines), and the shown level's lines stay on
  screen with theirs, so every claim can be checked. The brief is marked as AI-written (C8-style disclosure). The extractive summary is the base
  and is unchanged (C13); the brief is an added view.
- Two styles, chosen beside the level and kept (since 1.1): *Casual*, in the model's own plain words (the default),
  and *Exam*, for revision, which keeps the lines' own wording, terms and definitions and only joins sentences and
  drops repetition and filler. Neither adds content.
- *Exam* is written section by section, a few lines at a time, under the section's heading (since 1.2). Each
  sentence is checked against those lines: one that brings in more than one meaningful word in ten that is not in
  them is replaced by the document's own lines it was made from, word for word, and one that matches no line is
  dropped; a line the model leaves out is given back word for word. So Exam keeps the document's wording, but it is
  still condensed by the model, not word for word, and is marked so.
- Allowed as an ML library under the project rules: onnxruntime-genai (MIT), with onnxruntime already present. The
  model is public and MIT-licensed, compatible with AGPL-3.0.
- The model is fetched once at setup (`python -m tools.fetch_llm_model`, about 2.6 GB) and given to the engine by
  path; normal use never downloads (C2).
- Its files are checked against a known SHA-256 at load (integrity, not secrecy, as C15): a tampered or swapped
  model is refused and the summary is shown as its lines only.
- No document text is logged: the brief and the lines are never written to logs, tracked files or messages (rule
  8). A brief that fails never loses the summary; the lines are always shown.
- The brief's box has its own Copy (since 1.1): it puts the finished brief on the clipboard, headed as written by
  AI from the document's lines. The summary's Copy and Export stay the extractive lines with their references (C14),
  because the brief has no per-line reference; exporting the brief is a later decision.
- It is in the model's words, not the document's, and can occasionally rephrase something inexactly. Nothing is
  claimed about its faithfulness beyond the owner's trial (2026-12-06): on two invented documents the brief kept to
  the source at every level but for one small embellishment, offline, at tens of seconds per summary on the owner's
  CPU. That is not an accuracy claim (C3, C12), and the meaning rubric (P4) is still to confirm its quality.

**C17 Figure understanding** (confirmed in 1.4): evidence-grounded figure understanding is a project capability.
- Its first prototype reads native, editable PPTX charts: clustered bar and column charts and ordinary line charts,
  with one category axis and a single linear value axis. Any other chart is found, named as not analysed and given
  no numbers.
- Charts are found through the presentation's slide order, each slide's shapes and their chart relationships; each
  occurrence keeps its own slide and object reference.
- Values come from the chart's own data, or its stored copy checked against its embedded workbook's stored cells.
  Formulas are never run and outside links never opened. A missing point stays missing, never zero.

**C18 Visual Explanations view** (confirmed in 1.4): a separate view, run only on request (never part of opening a
file), showing for each figure a Takeaway, an Exam note, its source reference (slide and figure, with a way to show
it in the Original view) and the evidence behind them (its values as stored and what it can't say).
- Native structure and fixed, deterministic rules come first: takeaways and exam notes are worked out by rules with
  exact decimal arithmetic, not by a model, and each claim names the values it rests on.
- Exact values (as stored), derived observations (worked out from them, with any rounding said), estimates and
  unavailable information are told apart. The prototype makes no estimates. Missing or withheld values are said,
  never guessed; no cause is inferred. When any series of a chart is conflicting or malformed, the whole chart gives
  no takeaway (owner, 2026-12-07).
- Unsupported, conflicting and unanalysed figures are shown and named, never dropped.

**C19 What figure understanding leaves unchanged** (confirmed in 1.4):
- The extractive summaries (C12, C13), OCR behaviour (C12, C15), the AI brief's inputs (C16), and Copy and Export
  (C6, C14) are unchanged; no figure result enters them.
- ClassiFile's copied reader (`reader-v7`, P5) is unchanged; figures are read by SummarEase's own code and evaluated
  on their own.
- No new dependencies, AI models, persistent figure storage or external services. Results last only while their
  document is open, in a bounded worker with fixed limits; logs hold counts, times and fixed reasons only (rule 8).

**C20 Evidence-based evaluation** (confirmed in 1.4, was P4, carried over from ClassiFile's record, B6): page
references do not prove that a summary or an explanation keeps the meaning; kept meaning and qualifications must be
checked.
- Quality is claimed only from recorded evidence: fixtures whose ground truth is worked out independently of the
  code, acceptance gates frozen before the first run and never relaxed silently, and counts with their denominators,
  including wrong answers and abstentions. A gate that was not measured stays pending, never passed. Nothing is
  claimed as accuracy beyond what was measured (C3).
- The figure prototype's locked suite and frozen gates are in `tools/figure_eval.py`; its fixtures, resource limits,
  gates and results are documented in the project's evaluation plan.

## Proposals (not confirmed)

- **P5 The reader:** see `READER.md` (option (a) was taken in M0; the copy is ClassiFile's tag `reader-v7`, first `reader-v6`).
- **P7 Further visual understanding** (deferred by the owner in 1.4; not confirmed): broader visual understanding
  (pictures of charts, PDF vector charts, charts in DOCX or ODT, diagrams, maps, SmartArt), specialist chart or
  layout models, multimodal AI, and putting figure results into the existing summaries, the AI brief, Copy or
  Export. Each needs the owner's separate approval.

## Changelog

- **0.1 (2026-10-14):** first record, from ClassiFile's A11 and the owner's earlier decisions. Authorized by the
  owner.
- **0.2 (2026-10-15):** C12 four levels (was P1) and C13 extractive first (was P2) confirmed by the owner, with
  testable level definitions: what each level contains, length budgets [Default] relative to document length,
  nesting of sources, slides by structure, OCR trusted less. P3 stays a proposal. P6 (what Export exports) added
  as an open decision. Authorized by the owner.
- **0.3 (2026-10-15):** C14 what Export exports (was P6): the summary and the readable text, as PDF or Word, Word
  built with the standard library; a searchable copy of a scanned document is allowed later, not in v1. C12's
  length budgets accepted as starting defaults, tuned in M2 with the rubric. Authorized by the owner.
- **0.4 (2026-10-15):** C12's levels are shown to users as Brief, Key points (the default), Detailed and
  Comprehensive, each with a one-line explanation; their definitions and length budgets are unchanged. Authorized
  by the owner.
- **0.5 (2026-10-15):** C12: Comprehensive's budget is at least Detailed's, so the levels stay nested on short
  documents. Authorized by the owner.
- **0.6 (2026-12-06):** C3: camera photos and scans (JPG, PNG, HEIC/HEIF) are accepted, read by OCR offline as one
  page each, their text marked as OCR and gaps said. New dependencies Pillow and pillow-heif approved. Written by
  the agent at the owner's explicit request; authorized by the owner.
- **0.7 (2026-12-06):** C15: pictures are read by RapidOCR (PaddleOCR's English models on ONNX Runtime), offline,
  with the models fetched once at setup; scanned PDFs keep Tesseract. New dependencies rapidocr, onnxruntime and
  opencv-python-headless approved after a trial. Written by the agent at the owner's explicit request; authorized
  by the owner.
- **0.8 (2026-12-06):** C15: the picture-OCR models are checked against a known SHA-256 at load; a tampered or
  swapped model is refused and pictures are said to be unread. Recorded that the models are public, not hidden
  (obfuscation is not possible on a desktop app and would fight the AGPL). Written by the agent at the owner's
  explicit request; authorized by the owner.
- **0.9 (2026-12-06):** The app summarizes prose by the sentence-ranking method (sentences central to the whole
  document, near-duplicates removed) instead of the opening-lines baseline; summaries now read as the document's
  point, not its first lines. Still extractive, verbatim lines, in document order (C12, C13 unchanged); slides
  still by structure. An M2 method-default decision (MILESTONES.md); the baseline stays for comparison, and the
  full meaning rubric (P4) is still to confirm it. Chosen by the owner after the agent showed ranking catches the
  finding and the recommendation where the baseline showed the opening. Written by the agent at the owner's
  explicit request; authorized by the owner.
- **1.0 (2026-12-06):** C16 AI brief (was P3): the on-screen summary may be rewritten into prose by a small local
  model (Phi-3.5-mini, int4, on ONNX Runtime), offline, fetched once at setup and checked against a known SHA-256
  at load. It rewrites only the summary's own lines and adds no content; the lines stay on screen with their
  references and the brief is marked AI-written; the extractive summary (C13) is unchanged; Copy and Export stay
  the lines (C14). New dependency onnxruntime-genai approved after a trial. C13 updated to point to C16. Chosen by
  the owner after the agent showed a grounded offline trial (fluent, mostly faithful, one small embellishment, tens
  of seconds per summary). Written by the agent at the owner's explicit request; authorized by the owner.
- **1.1 (2026-12-06):** C16: the brief is written from the Detailed level's lines whatever level is shown (the
  level sets its length), so Brief works on short documents; the lines it used are one click away. Two brief styles,
  Casual (own words, the default) and Exam (the lines' own wording, only joined and trimmed, for revision), neither
  adding content. The brief's box gets its own Copy, headed as AI-written; the summary's Copy and Export stay the
  lines (C14). Chosen by the owner after the agent showed Exam on an invented text keeping the source's wording.
  Written by the agent at the owner's explicit request; authorized by the owner.
- **1.2 (2026-12-06):** C16 Exam: written from the shown level's own lines (Casual stays on the Detailed lines),
  section by section a few lines at a time, each sentence checked against those lines and replaced by the
  document's own lines if it rewords them, and a line left out given back word for word. Chosen by the owner after
  Exam drifted into the model's own words on a long document written in one pass from 350 words; the agent showed
  the checked version on an invented text keeping the source's wording. Written by the agent at the owner's
  explicit request; authorized by the owner.
- **1.3 (2026-12-07):** P5 corrected: the copied reader is ClassiFile's tag `reader-v7` (since 2026-10-26), not
  `reader-v6`, as `READER.md` and `summarease/reader/SOURCE.md` already said. No rule changed. Written by the agent at
  the owner's explicit request; authorized by the owner.
- **1.4 (2026-12-08):** Owner-authorized decisions on figure understanding: C17, the capability, with a first
  prototype for native PPTX clustered bar, column and ordinary line charts on a single linear value axis; C18, a
  separate, on-demand Visual Explanations view (Takeaway, Exam note, source references, supporting evidence), native
  structure and deterministic rules first, telling exact values, derived observations, estimates and unavailable
  information apart; C19, the extractive summaries, OCR, the AI brief's inputs, Copy, Export and the copied reader
  unchanged, with no new dependencies, models, stored figures or services; C20, P4 confirmed as the evidence-based
  evaluation policy. Broader visual understanding, specialist models, multimodal AI and integration with the
  summaries or exports kept as proposal P7. P5 unchanged; no other entry changed. The prototype was built and
  evaluated on 2026-12-07, before this entry (all 16 frozen gates passed; re-run on 2026-12-08 with the same result);
  the view's introduction now names the four kinds of information. Written by the agent at the owner's explicit
  request; authorized by the owner.
