# SummarEase status

2026-12-08 · decision record 1.3

## Project files combined (2026-12-08, latest)

- **Asked:** fewer markdown files: delete the finished ones, combine what is still open into one.
- `PROJECT.md` now holds what was open in `START_HERE.md`, `DOS_AND_DONTS.md`, `MILESTONES.md`, `EVALUATION.md`,
  `INTEGRATION.md`, `READER.md` and `docs/FROM_CLASSIFILE*.md` (commands, open work, the M2–M4 acceptance, the
  evaluation plan and rubric, the reader's sync rule and limits, the M4 draft, standing guidance); they were removed
  (still in git history). Older sections below name them as they were. `DECISION_RECORD.md` still points to
  `EVALUATION.md`, `MILESTONES.md` and `READER.md`: a record update (1.4) is proposed, not written.

## Taskbar icon; an installer for another computer (2026-12-08)

- **Asked:** the taskbar showed Python's icon; an installer with only what the app needs, to try it on another laptop.
- **Icon:** `app.main` sets the process's Windows app id (`APP_ID`, "ClariFile.SummarEase") before Qt starts and the
  icon on the whole application, so the taskbar shows and groups SummarEase as itself, not as python.exe. The
  installer's shortcuts carry the same id.
- **Installer** (owner's choices: PyInstaller and Inno Setup, the AI model included): `installer\build.cmd` builds
  `dist\SummarEase` with PyInstaller (`installer\summarease.spec`, entry `installer\launch.py`), then
  `dist\installer\SummarEase-Setup.exe` with Inno Setup 6 (`installer\summarease.iss`): per user, no administrator,
  Start-menu and optional desktop shortcut with the SummarEase icon, an uninstaller. It ships the package and its
  imports, the icon, `models/` (picture OCR and the AI model, still hash-checked at load) and Tesseract's English data
  for scanned PDFs (found by `reader/ocr.bundled_tessdata`); not tests, tools, docs, `data/` or RapidOCR's own models
  (given ours by path, so it never downloads). About 3.1 GB, 2.7 GB of it models; past 2 GB the setup comes in parts
  (`.exe` plus `.bin`): copy the whole `dist\installer` folder. New dev-only dependency: `pyinstaller==6.22.3`
  (owner approved, 2026-12-08); nothing new in the app.
- **Check an installed copy:** `SummarEase.exe --check REPORT.txt` opens no window and writes one line per check: the
  window builds with its icon, the OCR models are intact, an invented picture and PDF read in worker processes, the
  Tesseract data is found, the AI model is intact and loads. All six passed on the built folder here, with this
  computer's own Tesseract hidden. The setup was then built (`SummarEase-Setup.exe`, 2 MB, plus `SummarEase-Setup-1.bin`,
  2.2 GB; about 7 minutes to build, 3 to install), installed silently into a scratch folder, passed all six checks there
  (its own Tesseract data, the C++ runtime bundled) and was uninstalled without a trace.

## Exam: a line carried on under the one before stays with it (2026-12-08)

- **Asked:** a short word under a shape's label was missing (taken for OCR; it was native text).
- **Cause:** a shape's label drawn on two lines ("Drip" / "A/C") came as two lines, and "A/C" was dropped as
  letterless (the check wanted two letters side by side). A sentence wrapped after a short first line ("The timer
  will" / "then open …") stayed split.
- **What it does:** a point needs two letters anywhere ("A/C"). `summarize._carries`: a line drawn just under
  where the line before ends (`_end`, `WRAP_GAP`) carries it on when it starts lowercase and overlaps it, or when it
  is a word or two set in inside its width (centred in a shape); a table's next cell, starting where the one above
  does, stays its own point.
- **Checked** on five development lectures before and after: only joins of split shapes and wrapped sentences
  changed; a table column stays one point per cell. Full suite (262).

## Exam: one-column pages in the order drawn (2026-12-08)

- **Asked:** descriptions seemed skipped. They were there, under the wrong titles: a PDF stored a page's boxes out of
  order (the last box first), and a page with the same heading as the one before ran on under that page's last
  title.
- **What it does:** `summarize._drawn`: a page whose text is in one column (no two lines side by side, header and
  footer aside: `_one_column`) is read in the order its lines are drawn; a short line there is a box's title when the
  line drawn under it is a description (longer than a title, not carried on in lowercase) that it spans and starts
  near the left of, and it isn't itself a line carried on from the one above (just under where that one ends, set
  in: `_last_top`, `WRAP_GAP`). Pages in columns keep the title-only move. A line the page breaks after a colon
  ("Some kinds are:" / "Loam ➢…") splits into its label and its title. A page whose heading repeats the last one's
  gets the heading again when its first point is not a title or label, so it isn't read as the last title's. A line
  starting with a number carries on the one above only as "30 feet using …" or "2 litres", never after a title.
- **Checked** on the owner's development lectures: the screenshot lecture's boxes all in drawn order with their
  titles; three others compared before and after (definitions now in drawn order, no title invented, one header no
  longer taken for a title, one wrong joining undone). Every development file still reads. Full suite (261).

## Exam: box titles above their text, as the page draws them (2026-12-08)

- **Asked:** a slide of titled boxes came out with each title under its description, some out of order; titles and
  descriptions should read as in the file.
- **Cause:** a PDF can store a box's title after its text. The reader's layout knows where each line is drawn.
- **What it does:** `Source.places` keeps each page's drawn lines and positions (`summarize._places`). In Exam,
  `_drawn` moves a short title (5 words or fewer, a capital, not a sentence) up to just above the nearest line drawn
  below it that it spans and starts near the left of (not a header or footer); a diagram's label off to one side
  doesn't move. An abbreviation drawn under a title ("(LM)") joins it. A title and its points on one line
  ("Title ➢point") split the same way. Titles are Exam lines marked "## ": never sent to the AI, shown bold with their
  text set in under them, copied without the mark. A box title with a page heading's words takes the lower position.
  A sentence running on past its colon joins its wrapped line; "… of about" + "2 litres" joins too. Without a layout
  (Word, PowerPoint, pasted text) the stored order is kept.
- **Checked** on the owner's development lecture from the screenshot (every titled box in order) and two others
  (no titles invented); all development files still read (one fails with a KeyError before and after this change:
  not looked into). Full suite (260), offscreen render, privacy audit.

## Exam: points split and joined as drawn, labels with their points, muted levels crossed out (2026-12-08, later)

- **Asked:** muted levels didn't look muted; a slide's "(5) … :" label came after its own points (so it looked
  unfinished); bullets run into one line, and lines a bullet wrapped onto, were shown as they were stored; the
  wording needed more work.
- **What it does:** `Segmented` draws a muted choice struck through, with a "not allowed" cursor over it.
  `summarize.exam_sections` splits a line where a list mark (➢ ▪ ✓ …) or a numbered list ("1) … 2) …") starts
  another point, joins a lowercase line onto the unended point before it when that looks like a wrap (it has 5 or
  more words, ends on a word such as "a" or "of", or the line is 1 or 2 words), moves a label last on its page above
  that page's points, writes "tasks :" as "tasks:", drops "Figure: …" captions, and drops a repeat only under the
  same heading (an item under two headings stays under both). The Exam box shows a label ("Mulching:") as a
  bold line with its points set in under it; while notes come in, each new line is drawn whole (before, it was typed
  into the line above, so lines lost their bullet and headings showed "# "). `brief`: a blank ("___") must stay
  blank, short forms (info, apps …) are refused, the note is the shortest of what the model wrote for a point that
  passes the check (it sometimes writes the point back first), a note never ends in ":" unless its point does, and
  generation stops one line after a line per point (it rambled on with invented lines). The prompt asks for every
  technical term as written and everyday words, with no example terms it could copy.
- **Measured** on two of the owner's development lectures (whole documents; not a claim beyond them), offline on
  the owner's CPU: 104 points, 36 sent, 11 rewritten, 552 to 521 words, 265 s; 63 points, 42 sent, 14 rewritten, 969
  to 899 words, 194 s. Before the fix the model filled in a quiz blank; now refused. Notes can still trade a word for
  a less plain one ("unsolicited") or blur a phrase slightly; the check keeps terms, names, numbers and "not".
- **Checked:** full suite (259), offscreen render of the crossed-out levels and labelled Exam notes, privacy audit.

## Exam: near-exact notes, Detailed only; a gap under the summary controls (2026-12-08, owner's choices)

- **Asked:** Exam gave the document's exact lines; the owner wants near-exact notes: shorter, simpler words
  ("fundamental" to "basic"), still close to the document's wording. Exam only at Detailed, the other levels muted.
  The summary box touched the controls above it. A footer with its page number before it on some pages and after it
  on others ("5 Footer", "Footer 6") was shown as a point.
- **What it does:** `brief.EXAM_ASK` asks for short notes in simple words that keep the point's wording, terms,
  names, numbers and "not", without abbreviating (invented examples). Points of 5 words or fewer (titles, terms) are
  shown as they are and never sent (the model was inventing definitions for them). `brief.settle` pairs notes with
  points in order and `_keeps` takes a note only if it is no longer than its point, starts with its label, keeps every
  not/can/must word, number, acronym and capitalised name and adds none, keeps half its point's meaningful words
  (five-letter stems) and at most 2 in 5 of its own are new (one, in a short note); otherwise the point word for word.
  `project` (delete-only) is gone. In the window, choosing Exam moves the level to Detailed and mutes the others
  (`Segmented.set_muted`: greyed, no hover, not clickable or keyable, a tooltip says why); Casual or the brief off
  brings the level back. `card()` ends its controls with a 16 px space and a hairline, as its header does. A footer
  is matched with its numbers set aside wherever they are (`summarize._bare`).
- **Measured** on two of the owner's development lectures, first 30 points each (not a claim beyond them), offline on
  the owner's CPU: 122 s with 4 rewritten (216 to 215 words); 161 s with 8 rewritten (459 to 407 words). Refused
  notes had invented definitions, abbreviations ("Info & Org") or lost words; those points stay word for word.
- **Record:** C16 still describes the record-1.2 Exam (one new word in ten); an update is proposed to the owner, not
  written.
- **Checked:** full suite (258), offscreen render of the gap and the muted levels, privacy audit.

## Exam: every point, shortened by AI only in the document's own words (2026-12-07, owner's choices)

- **Asked:** Exam must keep the document's wording, stay concise and miss no point. First the AI reworded lines and
  two of a slide's four listed points never reached it (Comprehensive keeps 40% of the words). Exam then went without
  AI (the document's lines word for word); the owner found that neither complete nor concise at Detailed and asked for
  the model back "with strict controls".
- **Owner's choices:** Exam takes every point of the document whatever level is shown; the model shortens it under
  strict checks.
- **What it does:** `summarize.exam_sections` gives the points, word for word: a slide's first heading heads its
  points, a sub-heading joins its first line ("Label: point"), a table's term run into its definition is set off
  ("Term: Term is …"), a word or two wrapped onto their own line go back on theirs; headers and footers (now also
  ones whose page number changes, "#/# …", at every level), page numbers, figure captions, repeats and picture text on
  slides with their own text are left out. `brief._write_exam` gives the model 4 points at a time and asks it only to
  delete words (invented examples in the prompt). `brief.settle` lays what it wrote back onto each point's own words
  in their order (`project`), so a word it changed or added is never shown, and keeps the result only if it starts as
  the point starts and keeps its label, numbers, not/can/must and 75% of its meaningful words; otherwise the point is
  shown word for word. Every point is shown once, in order. The box is headed *AI exam notes* and says how it was
  checked; its Copy is headed the same way.
- **Measured** on two of the owner's development lectures (not a claim beyond them), offline on the owner's CPU: 55
  points in 167 s, 9 shortened; 65 points in 213 s, 4 shortened. This model mostly paraphrases, and every paraphrase is
  refused, so most points stay word for word; the notes are shorter mainly through the cleaning above.
- **Limits:** a table's header row can still label its first item; a shortened
  point can start a sentence in lower case where the document had words before it; longer lines a diagram wrapped stay
  split as the document has them.
- **Record:** C16 describes the record-1.2 Exam; an update is proposed to the owner, not written.
- **Checked:** full suite.

## Visual explanations: native PowerPoint charts read as data (2026-12-07, owner's task file; prototype 0.1)

- **Asked:** the owner's task file at the root (`SummarEase_Figure_Understanding_Agent_Prompt.md`): an offline,
  evidence-grounded prototype for native editable PPTX bar/column and line charts, with deterministic takeaways and
  exam notes, source navigation, a bounded worker and a locked evaluation; stop after it.
- **Not in the record yet:** the record has no entry for figure analysis. It adds no dependency, model or network use
  and leaves Copy, Export and the AI brief unchanged; an entry is proposed to the owner, not written.
- **What it does:** a **Figures** button opens a *Visual explanations* card beside the Summary (a tab on a narrow
  window). Off by default and not remembered: analysis runs only when asked, in a worker, for the open file. Each
  chart: slide and figure number, title, type, status, takeaways, exam notes, its values as stored (a table), the
  axis titles quoted, and notes on what it can't say. "Show on slide" goes to the slide in the Original card and marks
  the chart only where the place is known (drawn by PowerPoint, the slide's proportions, not rotated or flipped);
  otherwise the slide is shown unmarked, or, with no pages drawn, the place is named.
- **How (`summarease/figures.py`, SummarEase's own; the copied reader is unchanged):** charts are found through
  `presentation.xml`'s slide order, each slide's shape tree (groups and `mc:AlternateContent` included) and the
  graphic frames' chart relationships, never by listing chart parts; a repeated chart keeps each occurrence's
  anchor. Supported: one 2-D clustered bar/column or standard line group, one category axis and one linear value
  axis, matched by axis IDs. Unsupported and named, with no numbers: stacked, 100%, 3-D, pie, doughnut, area,
  scatter, radar, combinations, secondary or logarithmic axes, date axes, multi-level categories, pivot charts and
  the newer chartex kinds. Withheld (values shown, no takeaway): display units, filtered series, unknown chart
  extensions, series with differing categories. Points are matched by `c:pt idx`, never by position; a missing point
  stays missing, never zero.
- **Data:** literal values, or the chart's stored copy checked against its embedded workbook's stored cells (a
  one-row or one-column reference; formulas never run, said "not recalculated"). Cache alone, workbook alone or an
  external link (never opened) give takeaways marked *partial*, with the reason. A disagreement, or broken data in
  any series, withholds every takeaway of that chart (`conflicting`); hidden workbook cells withhold that series.
- **Claims:** fixed rules with `Decimal`: highest/lowest (ties named), range and "x% higher" over a positive base;
  a line's change, percentage change over a positive start, and a steady rise or fall. Percent-formatted values give
  differences in percentage points and no percentage change. Rounding (1 decimal place, half up) is said. Units come
  only from the number format (`$`, `€`, `0" mm"`); axis titles are quoted, never turned into units. Each claim
  lists its evidence IDs (series/point indices, XML locators, workbook cells) and its derivation. Every analysed
  chart notes that it shows values, not causes.
- **Bounds:** 50 figures per request, 10,000 package entries, 256 MiB inflated package, 8 MiB per XML part, 32 MiB
  per nested workbook, XML depth 128, 10,000 points per figure, read while inflating (declared sizes not trusted);
  no DTDs or entities; relationship targets outside the package refused; nothing extracted or written. 2 s per
  figure (checked between steps), 15 s per document (the worker's hard limit), committed memory capped at 256 MiB by
  a Windows job object (a test shows an over-cap allocation fails). Each figure is sent as it finishes, so a stopped
  or timed-out run keeps only finished ones and says the rest weren't analysed. A result for another file is dropped
  (session numbers). Logs: counts, times and fixed reasons only.
- **Locked evaluation** (`python -m tools.figure_eval`; seed 20261207; gates frozen in the file before the first
  run; 101 occurrences in 3 decks: 30 bar/column, 30 line, 20 problematic, 20 unsupported, plus a repeated
  occurrence; and 20 negative-control slides). All synthetic, hand-built XML; ground truth worked out from the specs
  alone. All 16 gates pass on this machine (Windows 11, Intel 6th-gen family 6 model 158, 12 logical CPUs, 15.8 GiB):
  detection 101/101 (precision) and 60/60 supported (recall); type 60/60; associations 60/60; emitted claims 267/267
  correct; coverage 296/296 applicable facts; anchors 101/101; 0 claims in the 33 cases needing abstention; conflicts
  2/2 reported; 0 detections on negative slides; warm per-chart p95 5.4 ms (303 timings); incremental worker peak
  1.1 MiB (1-chart deck), 17.2 MiB (35-chart deck); cancellation 0.2 ms, mid-analysis; 0 source changes, network
  attempts or log records. Outcomes: bar/column 30 correct; line 30; problematic 21 (20 + the repeat); unsupported
  20; nothing wrong, abstained in error, skipped or missed.
- **Wrong answers found and fixed:** the first locked run failed 2 gates: a conflict or broken data in one series
  withheld only that series, so 4 charts still gave takeaways for their other series. Fixed in the code (the whole
  chart now abstains); the gates and ground truth were not changed. Also fixed: the memory reading measured the whole
  process (a handle passed as a 32-bit integer), now checked against a known 30 MiB allocation; the worker no longer
  loads the reader and PyMuPDF.
- **Baseline:** the existing text path states none of the 296 facts (the reader skips charts); 0 of 546 supported
  values appear with their category in the extracted slide text. One run straight after the window tests (PowerPoint
  conversions still running) measured p95 56 ms and a 3.5 s cold start; a quiet re-run gave the numbers above.
- **Regressions checked:** reader records, readable text, all four levels and Copy/Export paragraphs of the
  synthetic DOCX/PPTX/ODT are identical before and after (hashed); the reader copy check passes; the AI brief's
  inputs and Copy/Export code are untouched, and a test checks no figure fact reaches the summary or its source.
- **Pending (not claimed):** real decks saved by PowerPoint (the fixtures are hand-built XML; openly licensed public
  decks or the owner's own would be the next check); the mark's position on slides actually drawn by PowerPoint
  (tested with stand-in pages of the slide's proportions; not run against Office here, to avoid launching it
  unasked); timings on other machines.
- **Owner's answers (2026-12-07):** the whole chart abstains when any series is conflicting or malformed (accuracy
  first); record 1.3 corrects P5 to `reader-v7`; a record entry for figure analysis was proposed, waiting for the
  owner's confirmation; the research prompt was deleted, unanswered, at the owner's request; nothing pushed.
- **Checked:** full suite (256 passing, 208 before; new: `tests/test_figures.py`, `tests/test_figures_app.py`).

## Summarize button back; Exam briefs checked against the document (2026-12-06, record 1.2, owner's choices)

- **Asked:** a Summarize / Re-summarize button between the level's meaning and the brief style, so changing an
  option no longer interrupts the brief being written and there is time to choose; Exam drifted into the model's
  own words after the first lines of a long document.
- **Button:** a new file or pasted text is still summarized at once; after that, choosing a level or a style
  changes nothing until Summarize is pressed. It reads "Re-summarize" when the summary shown already matches the
  level and style chosen, "Summarize" otherwise, and is off while the lines are being made.
- **Why Exam drifted:** it was written from at most 350 words (the Detailed lines), in one pass. A long pass is
  where the small model stops copying and starts retelling.
- **Exam now (record 1.2):** written from the shown level's own lines, section by section, 4 lines at a time, with
  the instructions read once and the model rewound for each chunk. Each finished sentence is checked against its
  lines before it is shown (`brief.faithful`): more than one meaningful word in ten that is not in them, and the
  document's own lines it was made from are shown instead; a sentence matching no line is dropped; a line the model
  left out is given back word for word. Sections keep their headings in the brief.
- **Trial** (offline, an invented 12-line study text at Comprehensive): every sentence kept the source's wording
  (154 words from 149), 67 s on the owner's CPU (79 s before the generator was reused, 50 s unchecked in one pass,
  which also dropped two points). One invented text: not an accuracy claim. A long document's Comprehensive Exam
  brief takes minutes (limit 15 min); its lines are on screen meanwhile.
- **Checked:** full suite (208 passing; new tests for the check, the section-by-section writing, and the button).

## Wider summary, Copy on the AI box, Casual and Exam briefs (2026-12-06, record 1.1, owner's choices)

- **Asked:** the summary left an empty strip on the right of a wide window; a Copy button on the AI box; a second
  brief style for exams that keeps the document's wording and only condenses it.
- **Width:** the summary uses its card's width, up to about 120 characters a line (`SUMMARY_CHARS`); the extracted
  text keeps 80.
- **AI box:** its caption row holds the style switch (Casual · Exam, the shown one plain) and Copy, which puts the
  finished brief on the clipboard headed "AI brief (style, level), written by AI from the document's own lines";
  "Copied" shows for 1.5 s. Nothing is copied while the brief is still being written.
- **Exam style:** the shared instructions now only forbid adding content; each brief's instruction adds the style.
  Exam tells the model to copy the lines' words, terms and definitions, never use synonyms, and only join sentences
  and drop filler, with the owner's own example. Trial offline on an invented text (Key points): the first prompt
  still paraphrased ("underpins", "upkeep"); the stricter one kept the wording ("Software engineering is a
  fundamental concept for application engineering and used in building application infrastructures"), 14 s. One
  invented text: not an accuracy claim. Switching style rewrites the brief shown; the choice is kept.
- **Record 1.1** written at the owner's request: C16 now records the brief from the Detailed lines (proposed
  earlier), the two styles, and the AI box's Copy. Still open: an entry for the Original card's Office conversion.
- **Checked:** full suite (206 passing; new tests for the styles reaching the model, the AI box's links, and Copy's
  heading).

## Simpler window, automatic summaries, whole-sentence briefs (2026-12-06, owner's request)

- **Asked:** the AI brief sometimes stopped mid-sentence; the window looked messy and should show only what people
  want; the summarizing needed clear direction.
- **Brief:** at a level's length the model now finishes the sentence under way (up to 80 more tokens) before it
  stops; a brief still cut by that hard limit loses only its unfinished last sentence. The extractive lines are
  unchanged.
- **Two cards:** Original and Summary. The Extracted text card is off by default (owner: a testing aid, to be removed
  later); Settings, Checking, shows it again. Links then go to the original's page, or select the line on the Text
  side for pasted text.
- **No Summarize button:** what is shown is summarized as soon as it is there (a file read, text pasted, or a pause
  in typing), and again when another level is picked. The level picker's choices are equal width; the counts
  ("4 lines · 77 of 706 words") moved to the Summary's header; the line under the picker appears only for a problem,
  a missing brief, or a Copy/Export result. A first summary fades in; another level's replaces it at once.
- **Checked:** full suite (203 passing; new tests for the brief's sentence ending and trim, automatic summaries, and
  the two-card layout).

## Redesign: three boxes, a Text side, smooth motion (2026-12-06, owner's request)

- **Asked:** the interface looked poor and unclear; pasted text should be summarized from the Original area with
  Paste and Copy buttons, the Original having a document side and a text side; each content in its own box; smooth
  animation and transitions.
- **Layout:** Original, Extracted text and Summary are cards with the same header (title, status, actions), lined
  up. Violet is on Summarize only; Settings, Help and Clear are quiet buttons. The level is a segmented picker, its
  one-line meaning beside Summarize. The AI brief sits in its own box, labelled, above the word-for-word lines.
- **Text side:** the Original card switches between Document (the pages, or a drop zone that opens a file when
  clicked) and Text (type or paste; Paste, Copy, Clear, a word count). The side shown is what is summarized;
  switching back to Document restores the open file without reading it again. Pasted text is still kept in memory
  only (C9).
- **Motion:** the picker's highlight slides (180 ms ease-out); Document/Text crossfade (160 ms); a link or click
  glides the panes to the place (280 ms ease-in-out) and the mark on the page fades in; a working indicator turns
  while pages are drawn. All off with Windows' animation effects off.
- **Checked:** full suite (200 passing; new tests for the Text side, the picker's keys, and each motion).

## Three panes, a faster brief, and Brief on short documents (2026-12-06, owner's choices; record 1.1 proposed)

- **Asked:** the original shown too, as three panes (the original, scrollable; the extracted text, to match against
  it; the summary). The brief was too slow, and Brief was unusable on short content (its 30-word budget can fit no
  whole line).
- **Original pane** (`summarease/original.py`, `PagesView` in `app.py`): PDFs drawn by PyMuPDF, photos and pasted
  pictures by Pillow, from the bytes the text was read from (hash-checked). Word, PowerPoint and ODT are drawn by the
  installed Microsoft Office (owner's choice) from a copy in the temp folder, read-only, macros off; the copy and
  its PDF are deleted (retried while Office releases its lock), and an Office this conversion started is the only one
  ever stopped. Clicking in the extracted text, or a summary link, marks that place on the page; the two panes
  scroll together. Pasted text has no original: two panes. Narrow windows use three tabs.
- **Brief from the Detailed lines** (owner's choice): the AI always writes from the Detailed level's lines, capped
  at 350 words, whatever the level; the level sets only the length. So Brief works on any document with text. The
  lines it used are one click away ("Show them"); the level's own lines stay below, word for word, and are what Copy
  and Export use. This changes how C16 reads: record 1.1 is proposed to the owner, not yet written.
- **Speed:** the model now lives in its own process for the session (hashed and loaded once) and reads the
  document's lines in the background as soon as it is opened; Summarize then shows the lines at once and streams
  the brief in. Measured offscreen on the owner's CPU with a 3-page invented PDF: lines 0.7 s, first AI words
  1.2-1.5 s, a whole brief 11-15 s; the background read about 21 s after opening (first use, including the hash
  and load). Cancel/Esc stops a brief; a brief cut short is removed, not shown half-written.
- **Smooth writing** (owner: it looked odd and slow): the brief's words are revealed frame by frame, easing toward
  what the model has written (about 0.3 s behind it), and added in place instead of rebuilding the pane for every
  word piece. Measured on a Detailed brief: 1-2 characters a frame, 3 rebuilds in all, longest pause 141 ms. The
  model's own pace (about 6 words a second on the owner's CPU) is unchanged.
- **The Extracted text pane is for testing only** (owner): it goes once everything works well.
- **Checked:** full suite (195 passing; `test_brief.py` rewritten for the engine, `test_original.py` new, with one
  test that runs real Word, marked `office`); real Word and PowerPoint conversions (hidden slides included, the
  original unchanged, no Office process or temp copy left behind).

## AI brief: summaries rewritten into prose (2026-12-06, record 1.0, owner's choice)

- **Why:** even with the better ranking method, extractive summaries are still verbatim lines lifted from the
  document, not prose in the app's own words. The owner asked for a brief written "like an AI agent." That is
  proposal P3, which the record kept behind extractive-first (C13); the owner confirmed it as C16.
- **Change:** a small local model (Phi-3.5-mini, int4, on ONNX Runtime via `onnxruntime-genai`) rewrites the
  extractive summary's lines into prose, **offline**. It is grounded on those lines and told to invent nothing; the
  lines stay on screen with their page/section references, and the brief is marked AI-written so every claim can be
  checked (`summarease/brief.py`, `present.py`). A Settings toggle turns it on; off, or with no model installed, the
  summary is shown as lines only, exactly as before. The extractive summary is unchanged; Copy and Export still use
  the linked lines (C14). New dependency: `onnxruntime-genai` (MIT).
- **Safety mirrors the OCR work:** the model is fetched once at setup (`python -m tools.fetch_llm_model`, ~2.6 GB)
  and loaded by path — normal use never downloads (C2). Its files are SHA-256-checked at load; a tampered or
  swapped model is refused and the summary falls back to lines only. No document text (the brief or the lines) is
  ever logged; a brief failure never loses the summary.
- **The ceiling (told to the owner):** it is abstractive, so it can occasionally rephrase inexactly — in the trial,
  one small embellishment ("unanimously") across two documents. It costs tens of seconds per summary on the owner's
  CPU (the model loads per summary). Nothing is claimed about faithfulness beyond the trial; the meaning rubric
  (P4) is still to confirm quality, and the grounded lines remain the thing to check against.
- **Checked:** full suite (185 passing, 11 new in `test_brief.py` with the real model faked); a real end-to-end run
  produced a grounded brief, kept the lines, and showed the disclosure.

## Prose summaries use sentence ranking (2026-12-06, record 0.9, owner's choice)

- **Why:** the owner found prose summaries read like "lines extracted," not a brief. The app was using the
  `baseline` method for prose — the opening lines of the document or of each section (`summarize.py`,
  `method_for`). The stronger `ranking` method (sentences central to the whole document by TF-IDF cosine,
  near-duplicates removed) was built but never switched on.
- **Change:** `method_for` returns `ranking` for prose (slides still `structure`). On an invented document the
  baseline spent two of five lines on "a grey morning" and "refreshments" and missed the recommendation; ranking
  dropped the filler and caught the finding and the recommendation. Still extractive, verbatim lines, in document
  order (C12, C13 unchanged) — no rewriting, no new dependency.
- **Ceiling (told to the owner):** even the best extraction shows verbatim lines, not prose written in the app's
  own words. A true brief would be abstractive (proposal P3): a local LLM, a decision-record change (rule 6, C2),
  and guardrails against inventing content. Not done; the owner chose to sharpen extraction first.
- **Checked:** full suite; the development-set evaluation still passes the structural checks for ranking on prose
  (traceable, budgets, nesting, gaps, same output). The meaning rubric (P4) is still to confirm quality; the
  `baseline` stays in the code for that comparison.

## Interface and OCR improvements (2026-12-06, at the owner's request)

- **Settings** (header button, Ctrl+,): appearance (Match Windows, Light, Dark), text size (A−, A+, Reset; the
  same as Ctrl+= / − / 0) and OCR on or off. Kept in `%APPDATA%\ClariFile\SummarEase.ini`: these three
  preferences only, never document text, names or paths (the tests check the keys). Tests use a temporary folder.
- **Paste** takes text, a picture or a copied file (Ctrl+V or the Paste button). Copied text wins over a picture,
  since word processors put both on the clipboard. A pasted picture is read in a worker from memory
  (`photo.read_bytes`) and shown as "Pasted picture (not stored)"; nothing is written (C9).
- **Drop overlay:** dragging over the window shows what a drop will do ("Drop to open", "Drop to read this
  picture") or that it can't ("SummarEase can't open this kind of file", the drop refused). Opacity only, on a strong
  ease-out, retargeted from where it is (timings under Motion); at once with Reduce motion.
- **Find** has visible previous and next buttons (Enter and Shift+Enter still work).
- **Pictures are read by RapidOCR (record 0.7, C15, owner's choice after a trial):** PaddleOCR's detector and
  English recogniser on ONNX Runtime (`summarease/picture_ocr.py`), for photos and pasted or dropped pictures. The
  models (18 MB) are fetched once at setup (`python -m tools.fetch_ocr_models`, into the git-ignored `models/ocr`)
  and given by path, so nothing downloads at run time; without them pictures are said to be unread. Lines under
  confidence 0.5 or dropped by the reader's junk filter are counted as unread. Scanned PDFs keep Tesseract through
  the reader. Trial (synthetic sets, not an accuracy claim): headlines 80, camera photos 80, screenshots 80 of 80,
  against Tesseract's best pipeline here (cleaning, three readings merged) at 71, 78 and 80; the owner's own photo
  of a screen, which Tesseract misread (a logo sticker, times, "0 credits"), reads right except "%", read as "96".
  That Tesseract pipeline was removed. About 1 to 3 s a photo.
- **OCR hardening (2026-12-06, record 0.8, owner's choice):** each model's bytes are checked against a known
  SHA-256 (`picture_ocr.DIGESTS`) at load; a tampered or swapped model is refused (a warning names the file, no
  secrets) and pictures are said to be unread. Tests lock in two standing rules: OCR reads with the network made
  unreachable (C2), and no OCR'd text reaches the logs on the read or the failure path (rule 8). No obfuscation:
  the models are public (Apache 2.0), a desktop app cannot hide them, and it would fight the AGPL — the owner asked
  for this and was told so. Two engines remain by input: RapidOCR for pictures, Tesseract for scanned PDFs through
  the pinned reader; "PaddleOCR" is the author of RapidOCR's models, not a third engine.
- **Motion:** a new document's text and a new summary fade in (240 ms), Settings and Help fade in (200 ms) and
  close at once, the drop overlay 200 ms in and 140 ms out; opacity only, strong ease-out, retargeted mid-fade,
  nothing with Reduce motion. Zoom, find, the level box and tabs stay instant: they are used many times a day.
- **Lines the junk filter dropped (`readmit.py`, owner's choice):** an OCR line the pinned reader's filter dropped
  comes back when every token is a word, number, email, web address or code and one is not a plain word, only in
  pictures where the filter kept text. Applies to photos and scanned PDFs; the text stays OCR. **Proposed upstream
  for ClassiFile's reader** (`reader/ocr.py`, `usable_ocr_text`): when a tag carries it, `readmit.py` goes.

## Camera photos and scans (2026-12-06, at the owner's request; record 0.6)

- **Built:** JPG, PNG and HEIC/HEIF open like documents (`summarease/photo.py`). The photo is read once, read-only,
  and checked unchanged; in memory it is turned upright (EXIF), made grey, shadows and uneven light taken away,
  then read as a one-page PDF by the copied reader's own parser, so OCR runs offline (Tesseract until 0.7, RapidOCR
  since), its text is marked as OCR and gaps are said. The six pinned reader files are unchanged.
- **Dependencies (owner-approved 2026-12-06):** Pillow 13.0.0 and pillow-heif 1.9.0, installed at setup.
- **Checked:** `tests/test_photo.py`: invented text photographed synthetically (shadow, blur, noise, tilt, JPEG,
  sideways EXIF) reads at least 90% of its words and more than without the cleaning; HEIC reads; every level is
  OCR-marked, within budget, nested, with gaps disclosed; OCR off is said as a gap; a broken picture fails plainly.
  These are synthetic photos only: nothing is claimed about real phone photos until the owner's own (about 20, as
  ClassiFile's LAUNCH.md plans) are measured with `tools.evaluate`, which now accepts photos.
- **Limits:** no perspective correction (a page shot at a steep angle reads worse) and no orientation detection for
  a photo that lost its EXIF; one photo is one page.
- **Record:** C3 accepts photos since 0.6 (owner, 2026-12-06). ClassiFile's LAUNCH.md plans photos in the shared reader for v1.1 with HEIC "said to be unreadable"; here HEIC is
  read. When the reader gains photos at a tag, `photo.py` should give way to it.

## The second ClassiFile handoff (2026-10-26; [FROM_CLASSIFILE_PHASE2.md](FROM_CLASSIFILE_PHASE2.md))

Still waiting at the M2/M3 stop points below; M4 stays at its gate. Done from the handoff:
- **H8, partial OCR failures, fixed upstream and synced:** ClassiFile's reader keeps each OCR'd picture's outcome
  (extraction record 7, `ocr_pictures`, a `partial` status, `unread_gap()`), tagged `reader-v7` in ClassiFile (pushed
  2026-10-26). The copy here was taken at that tag; `SOURCE.md` lists the new
  hashes and `tests/test_reader_copy.py` checks them.
- **Disclosure everywhere:** a unit that read one picture and not another keeps the text read and says "1 of its 2
  pictures couldn't be read (…)" in the gap details of every level, Copy, the view and both exports
  (`readable.gap_detail`). `checks.gaps_disclosed` reads the reader's own `unread_gap`, not the view's notes, so a
  disclosure the view loses is still caught (`tests/test_partial_ocr.py`). A fully read unit has no gap.
- **The whole worker job is bounded:** a watchdog ends the process at its time limit whatever it is doing, also
  when nothing polls it (`worker.Job`).
- **Stale results and source identity:** checked, no fault found: A's summary never lands on B, Copy and Export
  stay off until B's own summary, and the same path with new bytes is read anew (`tests/test_app.py`).
- **Generated context cases:** a repeated title, an "only if" qualification and a rejected alternative behave as
  the handoff asks with the current method; kept as regression cases (`tests/test_summarize.py`), not as accuracy.
- **Not done (the owner's part):** the independent reference key points and the blind method comparison; the M3
  review and packaging. 120 tests pass.

## Current checkpoint: audit fixes and M3 built (2026-10-20), waiting at the M2/M3 stop points

On 2026-10-20 the owner answered Q1–Q3 and asked for the fixes, M3 and the UX1/UX3/UX4 proposals to be built
(not UX5, the installer). Findings, questions and proposals are in [FROM_CLASSIFILE.md](FROM_CLASSIFILE.md).

**Owner's answers, to be written into the decision record by the owner** (the record is unchanged):
- **Q1:** strict budgets. A level never goes over its budget, headings included; a section that does not fit is
  left out and named in the summary, with a link to the Source. This changes C12's "every section that has
  readable text appears" for Detailed and Comprehensive.
- **Q2:** a document shorter than a level's budget is shown whole, and the summary says so.
- **Q3:** the user may choose the source document's folder for a new export. Nothing incidental is created there:
  the check copy is made in the system's temporary folder.

**Findings, as dispositioned:**

| Finding | State | Where |
|---|---|---|
| H1 headings over budget | Fixed: headings count against the room; omitted sections named; Comprehensive = max(40% W, Detailed's budget) | `summarize.build`, `_rounds` |
| H2 unexplained empty summaries | Fixed: no text / nothing usable / no whole line fits; tables said to be in the Source | `Summary.empty`, `present.notes` |
| H3 weak checks | Fixed: whole sentence/line at its location (overlapping occurrences included), budgets from W, visible output compared (pane, references, marks, notes, Copy/Export), reader-side gaps, empty results explained | `checks.py` |
| H4 parent folder bypass | Fixed: nested, any-case, symlink and junction paths refused before anything is opened or hashed | `tools/evaluate.collect` |
| H5 failures exit 0, unbounded | Fixed: exits 0/1/2/3, a worker with a deadline per document, duplicates counted, saved report with versions, OCR availability and set fingerprint, incomplete until done | `tools/evaluate.py` |
| H6 partial export left behind | Fixed: exclusive creation, fsync, read-back; the file this export made is removed on any failure | `export.publish` |
| H7 unbounded waits, export on UI thread | Fixed: bounded join and kill after a result; exports built in a worker and published by the window; Cancel (Esc) | `worker.Job`, `app.export_to` |
| H8 partial OCR failure hidden | Open: needs ClassiFile's reader to record it, then a tagged sync (`READER.md`) | upstream |

**Built for M3 and the accepted proposals:** readable-text Copy and Export (PDF, Word) from the Source pane, with
OCR, notes, labels and gaps kept; Cancel; find in the source (Ctrl+F, Enter / Shift+Enter); text zoom
(Ctrl+= / Ctrl+- / Ctrl+0, the reading column scales with it); a summary line's link selects that occurrence in
its own page, slide or paragraph, with Back to summary; offline Help/About (privacy, OCR availability, keys,
licences). UX3: green removed; `notice` and the application heading size match ClassiFile; document headings have
their own tokens; a test compares the shared values with a table copied from ClassiFile 1.0.0-rc.7 (commit
`454e720`, no tag yet: retake it at ClassiFile's v1 tag).

**Verified on 2026-10-20:**
- `python -m pytest -q`: 114 passed (commit `87a40de`).
- Screenshots at 125% (`python -m tools.screenshots --scale 1.25`, 1536x864 and the earlier sizes), both themes:
  line selection with Back to summary, find, zoom, Cancel while working, an empty summary that says why.
- `python -m tools.evaluate` (OCR on), development set: commit `87a40de`, 84 files, 84 unique documents
  (docx 5, odt 7, PDF prose 3, PDF slides 61, pptx 8), 84 checked, 0 left out, 0 problems, no empty summaries, exit code 0; report `data\reports\evaluation-20261020-155054.txt`
  (not tracked). Every method passes every check on every document of its format; the small format groups give
  wide ranges (3 PDF prose documents: 44%-100%). These are automatic checks on the development documents, not
  quality or accuracy results; the rubric comparison waits for the reference key points. An earlier run on
  `91912b7` found 4 problems in one document (D30): a bug in the new whole-line check (overlapping matches), fixed
  in `87a40de`.

**Not verified:** a live keyboard and screen-reader pass on Windows, 150% scaling of the new controls, Reduce
motion, and the exports opened in Word and a PDF reader by the owner. No held-out file was read.

## Done: M0 Project setup (2026-10-14)

- Python 3.12 virtual environment; pinned requirements: PyMuPDF and PySide6, and pytest for development.
- AGPL-3.0 licence (PyMuPDF is AGPL); `.gitignore` leaves out `data/` and test output.
- The reader, copied unchanged from ClassiFile (READER.md, option (a)). Since 2026-10-15 its source is ClassiFile's
  tag `reader-v6`, with the hash of each file in `summarease/reader/SOURCE.md`; the copy matches all six.
- The pre-push privacy audit (`tools/audit_terms.py`) with a local, untracked term list.
- An empty PySide6 window with the SummarEase icon.
- 10 tests: the reader reads a PDF, a PPTX, a DOCX and an ODT made for the tests without changing them; OCR reads
  text that is only in a picture; the reader imports nothing from the rest of SummarEase; the window opens with
  the network blocked; the audit matches plain and pattern terms; the reader check (added 2026-10-15, moved
  forward from M1 at the owner's request): `tests/test_reader_copy.py` fails if any file in `summarease/reader/`
  is added, missing or differs from the hashes in `SOURCE.md`.

## Built: UI redesign and M2 (2026-10-15), waiting at its stop point

**Interface**
- A compact header (the app, the document's name shortened with "…", Open document…, Paste text) and a workspace
  of two resizable panes, Source and Summary (Summary a little wider), each with one scroll area. Below 960 px the
  panes become tabs. Text lines stop at about 80 characters while the panes fill the window. 24/16/8 px spacing;
  violet only on Summarize, focus outlines, the current tab and links.
- The Summary pane: Copy and Export… on its caption row; the Detail level control, Summarize, the level's one-line
  explanation and a notice line. States: empty, working (the last summary stays), done, and error (the last summary
  stays). Changing the level never starts work or clears the summary; a summary of another level is said.
- Every summary line links to its page, slide or section; a click scrolls the Source pane there (and opens the
  Source tab when narrow).
- Reduce motion: the app has no animations of its own; when Windows' animation effects are off, Qt's animated
  menus, combo boxes and tooltips are switched off too.
- Screenshots: `python -m tools.screenshots` (invented documents; 100%, 125%, 150%; light and dark; wide and
  narrow; every summary state; keyboard focus), saved in `data\screenshots` (not tracked).

**Reading quality**
- PDF headings: only a short run of lines (12 words or fewer) at the start of a block, clearly larger than the
  page's body text (1.2 times) or bold where the body is not, and not ending like a sentence. The reader keeps
  sizes but not weights, so the worker reads the font weights from the same bytes (checked by hash).
- What couldn't be read: one short note per page at most, one line at the top, details behind "Show details".
  Dropped OCR noise is no longer mentioned.

**Summaries** (`summarease/summarize.py`, record C12, C13)
- Four levels built by one rule set from any method's ranking: Detailed first (each section's heading and up to
  3 lines), Key points and Brief chosen from it, Comprehensive adding to it, so the levels nest. The intended
  budgets are C12's; H1/H3 record why current construction/checks do not establish that promise on all inputs.
  Speaker notes and hidden slides appear only at Comprehensive; OCR never stands alone at Brief when there is native
  text; headers, footers and template lines are left out.
- Three methods: the opening-lines baseline; structure first for slides (PPTX, and PDFs that are mostly landscape
  with few words a page); sentence ranking with near-duplicates removed for prose. The app uses structure for slides
  (C12) and the baseline for prose until a method beats it on the rubric (MILESTONES.md).
- Copy and Export (PDF and Word) use the summary and its references, with OCR and notes marked. An export is
  read back before publication and uses no-overwrite creation; H6 documents incomplete-file cleanup on failure,
  and H3 calls for checking all presentation markers and labels.
- `python -m tools.evaluate`: initial automatic checks, with neutral IDs and per-format reporting in local
  work. The earlier development run has no available report; H3–H5 must be resolved before treating a successful
  exit as acceptance.
- **Tests (84) at that time;** the audit fixes on 2026-10-20 bring the suite to 114 (above).

## Done: M1 Read files and show the readable text view (2026-10-15)

- **The window** (`summarease/app.py`): open a document with the button, Ctrl+O or drag-and-drop, or paste text
  with the button or Ctrl+V. The text is shown in one reading column; the status line says what was read.
- **The readable text** (`summarease/readable.py`): the reader's words, laid out only. PDF: headings from the
  reader's font sizes (a short block clearly larger than the body text), paragraphs from its blocks, list items
  where a line starts with a list mark. PPTX: each slide's title as a heading, each shape's lines kept. DOCX and
  ODT: the reader's titles, headings, paragraphs, lists, tables and footnotes. Page and slide labels, captions and
  gap notes are SummarEase's own blocks, kept apart from the document's words. If a page's layout ever disagreed
  with its text, the text itself is shown.
- **OCR text** is shown in a shaded block under the caption "Text read by OCR from a picture. It may contain
  errors." **Gaps** are said where they are (OCR found no text, a picture couldn't be opened, OCR failed, not
  installed, out of time, switched off, or noise left out) and summed up at the top.
- **The worker** (`summarease/worker.py`): each file is read in its own process with a 5-minute limit; a timeout or
  a crash is reported plainly and nothing is shown for it. The window polls it and is updated in place.
- **Themes:** light and dark from one tokens file (`summarease/tokens.py`, ClassiFile's structure, violet), the
  style sheet and the Qt palette rebuilt when Windows' setting changes, keeping the scroll position.
- **Tests (35):** the words shown equal the reader's words, in order, for a PDF, a PPTX, a DOCX and an ODT made for
  the tests, and the rendered view adds or drops nothing; the original's hash is unchanged and nothing is written
  next to it; pasted text leaves no file anywhere and is not logged; no document text or file name is logged; every
  OCR gap is disclosed; a hung or crashed worker is reported; every colour pair in both themes is readable.
- **A read-only check on ClassiFile's development files** (78 documents: 58 PDF, 8 PPTX, 5 DOCX, 7 ODT; not part
  of the test suite), run with OCR off and again with OCR on: all 78 read both times; on every one, the view's
  words equal the reader's words and the rendered text equals the view. 35 of 1,148 PDF pages fell back to their
  plain text. With OCR on, 62 of the 78 show at least one gap note (this counts notes about OCR noise left out);
  the slowest document took 32 s.

## Planning, 2026-10-15 (documents only; no code changed)

- Record 0.2: four levels (C12) and extractive first (C13) confirmed by the owner, with testable definitions:
  what each level contains, length budgets relative to document length, nesting of sources, slides by structure,
  OCR trusted less. A local LLM (P3) stays a proposal.
- `EVALUATION.md`: the development set (copies of ClassiFile's development files), the owner's reference key
  points, the rubric, the automatic checks, one command, and a held-out set for a final check.
- `MILESTONES.md`: M1 starts with the reader check; M2 compares three methods against a baseline and keeps a
  method only if it beats the baseline on the rubric; M2's acceptance fixed (sentence, bullet or line, with a
  correct page, slide or section link).
- `DOS_AND_DONTS.md`: lessons since the handoff (themes and contrast, worker processes, in-place updates, safe
  exports, tests without timing, one evaluation command, update checks on everything) and the look.

## Open acceptance work

- **The owner's reference key points** for the 10 documents in `data\reference\` (set up 2026-10-15), written
  before any method is tuned. Then the rubric comparison of the baseline and ranking for prose; the app switches
  to ranking only if it wins.
- **SummarEase's held-out set** (`data\final-check`): copies of ClassiFile's `data\validation` and
  `data\final-eval`, taken under the owner's post-CP5 plan (`EVALUATION.md`). Routine development and this audit
  do not open them; any final check needs the owner's gate, a frozen version and the planned run ledger.
- **Record update by the owner:** Q1–Q3 as answered on 2026-10-20 (above).
- **H8:** partial OCR failures need an upstream reader fix; the accepted bullet-level deferral is separate.
- **The owner's review (M3 stop point):** the levels, the exports opened in common readers, keyboard focus and
  scaling in the live app.

## v1.1 list

- **Keep bullet levels in the reader**, so PowerPoint sub-bullets can wait for Comprehensive (record C12). It starts
  in ClassiFile's reader after ClassiFile v1 and is copied back at a new tag (READER.md). Until then, every slide
  line is treated as a top-level bullet.
- **Proposed, not confirmed:** original-page previews (UX6) and installer adaptation (UX5). Search, source
  highlighting/return, text zoom, Cancel, shared-token checks and Help/About were built on 2026-10-20 at the owner's
  request.

## Decided, 2026-10-15 (record 0.3; level names in 0.4; Comprehensive's budget in 0.5)

- **Export (C14, was P6):** the summary and the readable text, as PDF or Word; the Word file built with the
  standard library. A searchable copy of a scanned document is allowed later, as a new file made on request, but
  not in v1.
- **Length budgets (C12):** the table is accepted as starting defaults, tuned in M2 with the rubric.
- **Order:** M1 to M3 implementation need not wait for ClassiFile v1; evaluation uses SummarEase's development
  copies and independent references. Only M4 waits for ClassiFile v1, and milestone go-aheads still apply.
- **Held-out set:** ClassiFile's validation and final-eval files, copied after its CP5 (above).

## Background: the Export options (decided as d, "a and b")

This is historical decision background, not an open choice. C14 confirms new PDF/Word exports of both the
summary and the readable text. Both are implemented (readable text on 2026-10-20).

| Option | What the user gets | Notes |
|---|---|---|
| a. The summary | the level on screen, each line with its page, slide or section | small; the links make it checkable |
| b. The readable text | the whole document as readable text (C5) | the words are the reader's, in order |
| c. A searchable copy of a scanned document | the scanned pages with their OCR text laid under them | a different feature: it writes OCR text into a copy of the document |
| d. Several of these | a and b; c later if wanted | |

**Accepted: d, as "a and b".** Export the summary at its shown level, or the readable text, each as a new PDF
with real text or a Word file. A searchable scan copy is allowed as a possible later feature under C14, outside v1:
- it is a separate feature with its own risks (OCR text placed under the wrong words, a copy that looks like the
  original but is not);
- it must be a new file made on request; neither the original nor a ClassiFile-managed copy may be modified.

**Confirmed implementation choice:** Word uses standard-library ZIP/XML; PDF uses the already installed
PyMuPDF (C14). The writers read their output back; H6's failure cases are covered by tests. The earlier
alternative dependency proposal is not a new dependency request.

## Next milestone

The owner's review of M3 (levels and exports) and the record update for Q1–Q3. M2's rubric comparison waits for the
owner's reference key points. Only on the owner's go-ahead. Integration remains documentation-only until
ClassiFile v1 and M4 authorization.
