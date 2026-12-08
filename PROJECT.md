# SummarEase: what is left, and how the project works

SummarEase summarizes documents, pasted text and photos on your own computer, offline, at four levels, with an
optional AI brief, and shows them as readable text you can copy or export. It is one of two separate apps in the
ClariFile suite; ClassiFile (the categorizer) has its own repository. Each works without the other.

Since 2026-12-08 this one file replaces START_HERE, DOS_AND_DONTS, MILESTONES, EVALUATION, INTEGRATION, READER and
the two ClassiFile handoffs: what those files described as done is in `docs/STATUS.md` and git history; what was
still open is below.

| File | What it is |
|---|---|
| `DECISION_RECORD.md` | What the owner has confirmed. Authoritative; only the owner changes it. |
| `CLAUDE.md`, `AGENTS.md` | Standing rules for agents (AGENTS.md is the short copy Codex reads). |
| `PROJECT.md` | This file: open work, plans and standing guidance. |
| `docs/STATUS.md` | The dated log of what was built and checked, newest first. |
| `summarease/reader/SOURCE.md` | The copied reader's pin: its tag and the hash of each file (a test checks it). |

## Commands (Windows, from the project folder)

```
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt   # setup; new dependencies need the owner's approval
.venv\Scripts\python -m tools.fetch_ocr_models                # setup: picture-OCR models, once (internet)
.venv\Scripts\python -m tools.fetch_llm_model                 # setup: the AI brief's model, once (about 2.6 GB)
.venv\Scripts\python -m summarease.app                        # run
.venv\Scripts\python -m pytest                                # test (full suite, before reporting)
.venv\Scripts\python -m pytest -m "not ocr"                   # test without the slower real-OCR tests
.venv\Scripts\python -m tools.evaluate                        # automatic checks on the development set
.venv\Scripts\python -m tools.audit_terms --range origin/main..main   # privacy audit, before every push
installer\build.cmd                                           # dist\installer\SummarEase-Setup.exe (+ .bin)
SummarEase.exe --check report.txt                             # check an installed copy, no window
```

## Waiting on the owner

- **Record updates proposed, not written:**
  - Q1–Q3, as answered on 2026-10-20 (strict budgets with omitted sections named; a short document shown whole and
    said so; a new export may go in the source document's folder, nothing incidental there).
  - C16, Exam as built: every point, Detailed only, near-exact notes (the check now allows more new words than
    "one in ten").
  - C17, figure analysis (visual explanations prototype 0.1).
  - 1.4: the record's pointers to `EVALUATION.md`, `MILESTONES.md` and `READER.md` now mean the sections of this
    file with those names.
- **M2 rubric comparison:** the owner's reference key points (below), then blind scoring.
- **M3 review:** the levels and the exports opened in common readers, keyboard focus and scaling in the live app.
- **Visual explanations:** further phases wait for approval (stop point of prototype 0.1, `docs/STATUS.md`).
- **M4 integration:** only after ClassiFile v1 and the owner's go-ahead.

## Known problems, not yet investigated

- One development file fails to read with a KeyError (before and after the Exam work).
- Slides without a title show "Page N" as their heading.
- A harmless message at exit ("ReadingView already deleted").

## Milestones

One milestone at a time; each ends at a stop point: report, then wait for the owner's go-ahead. All tests pass at
every stop. M0 (setup) and M1 (reading and the readable view) are done. Only M4 waits for ClassiFile v1.

**M2, four levels (built; acceptance pending).** Extractive summaries at Brief, Key points, Detailed and
Comprehensive (internal IDs `brief`, `key`, `detailed`, `comprehensive`), each line linked to its page, slide or
section, gaps disclosed, file names never used. Methods compared: the opening-lines baseline, structure for
slides, sentence ranking for prose (the app default since record 0.9). A method stays only if it beats the
baseline on the rubric; a tie keeps the baseline.
- Acceptance: every line is a sentence, bullet or line of the document with a correct link (tested on every
  development file); each level within its independently calculated budget and including the level below's lines;
  same input, same output; renaming changes nothing; gaps disclosed wherever the reader found them.

**M3, Copy/Export and review (built; the owner's review pending).**
- Acceptance: levels nest; exports open in common readers and are searchable; nothing is ever overwritten;
  originals' hashes unchanged; a failed export leaves no partial file and keeps every existing file; the window
  stays responsive and the last result usable through export and cancel. Review keyboard focus, long names, both
  themes, wide and narrow layouts, 125%/150% scaling and Reduce motion; screenshots alone don't prove keyboard use.

**M4, integration with ClassiFile (after ClassiFile v1).** See Integration below.
- Acceptance: each app works without the other; SummarEase never writes ClassiFile's data; an unknown version is
  refused plainly; cancellation, cleanup, separate app identities and pasted-text consent are covered.

**v1.1:** keep PowerPoint bullet levels (starts in ClassiFile's reader after its v1, then copied back at a tag; until
then every slide line is a top-level bullet). Original-page previews and a searchable copy of a scanned document are
possible later features, not v1.

## Evaluation

Counts describe the owner's development documents; they are not accuracy estimates, and a score is never a
probability.

- **Development set:** copies in `data\development`, read-only. Tune on these only.
- **Held-out set** (`data\final-check`): copies of ClassiFile's `data\validation` and `data\final-eval`, taken only
  after ClassiFile's CP5 and the owner's go-ahead; never opened in routine work; used once per frozen version.
  Before any evaluation opens or hashes a file, check its resolved location (nested, any-case, symlinked paths).
- **The owner's reference key points:** for 10 development documents, 5 to 8 points each, in the owner's own words
  with their location, in `data\reference\` (untracked), written before any method is tuned and never changed to
  suit one. Keep the existing ten templates and their private name map; never prefill them. An entry aid may record
  locations but must not suggest points or show summaries.
- **The rubric (the owner scores, blind, shuffled with a fixed seed), 0–2 each:**

  | Point | 0 | 1 | 2 |
  |---|---|---|---|
  | Covers the main points | misses most | covers some | covers all the level has room for |
  | Faithful | a line misleads out of context | a line needs its context | every line reads true on its own |
  | Readable | hard to follow | followable with effort | reads cleanly in order |
  | No repeats | several | one | none |

- **Automatic checks** (`python -m tools.evaluate`, a test each): traceable whole lines at their location; gaps
  disclosed against the reader's own outcomes; same input, same output (Copy/Export included); renaming changes
  nothing; levels nest and keep budgets calculated from W; empty results explained. Exit codes: 0 passed, 1 a check
  failed, 2 refused or nothing to check, 3 some documents not checked. A report goes to `data\reports\`.
- **Meaning (record P4):** page links don't prove a summary keeps the meaning. Cases worth generated fixtures: a
  statement whose "only if" or exception is cut; an alternative the document rejects later; an acronym explained
  elsewhere; a number without its unit or population; a repeated title crowding out a single conclusion.
- **Later:** blind rubric scoring in the same command; a `--final` run that refuses a second run per frozen version.

## The reader

The reader is copied unchanged from ClassiFile's `classifile/reader/` at tag `reader-v7` (option (a), taken in M0);
`summarease/reader/SOURCE.md` lists each file's hash and `tests/test_reader_copy.py` checks them.
- Sync rule: ClassiFile's reader is the source. A fix found here goes to ClassiFile first, then comes back at a new
  tag with the tag, commit, versions and hashes recorded. Never edit the six pinned files or import from
  ClassiFile's working tree.
- Known limits: PowerPoint bullet levels are not kept (v1.1); chart text in PPTX is not read by the reader (the
  figure prototype reads native charts itself); equations are flattened to text; tables are read but the
  summarizer skips table blocks and says so. These are extraction limits, not OCR failures.
- PDF bold flags come from the worker, reading the same bytes checked by hash.

## Integration with ClassiFile (draft for M4)

Confirmed (C1, C2, C9): ClassiFile asks the user each time before calling SummarEase; SummarEase never writes
ClassiFile's catalog, folders or settings; each app works when the other is not installed; discovery is a
registration file in `%LOCALAPPDATA%\ClariFile`; runtime stays offline; pasted text is not stored unless the user
chooses. Everything else is a proposal; reviewing it is not permission to build it.

- **Discovery:** `%LOCALAPPDATA%\ClariFile\summarease.json` with `app`, `version`, `protocol` and `executable`. A
  missing or unreadable file means not installed. Validate identity, protocol and executable before launch; pass
  arguments without a shell. Install, update and uninstall touch only SummarEase's own registration.
- **Request (protocol 1):** `{"protocol": 1, "input": {"kind": "file" | "record" | "text", ...}, "level": "key"}`,
  levels by stable ID. Refuse unknown protocols, record versions, levels and malformed or oversized input. Pasted
  text written to disk is storage under C9: prefer memory, or get consent.
- **Response:** `status`, `lines` (each with its page, slide or section), `unread` and `warnings` (never left
  out). Refusal, error, cancellation and timeout are distinct outcomes with fixed, text-free reasons; a partial
  response is never "ok". No document text in either app's logs.
- **Lifecycle:** tie each result to its request and document; bound the work; support cancellation; reject stale
  results; keep the last completed result; clean only files the caller created. Test coexistence, upgrade and
  uninstall on disposable Windows, never the owner's laptop.

## Standing guidance

Lessons from building ClassiFile and SummarEase. They add to CLAUDE.md's rules, never relax them.

**Documents and exports**
- Exports are built in the system's temporary folder (never beside the destination or an original), checked (it
  opens, its text is there, its hash recorded), then saved under the final name by exclusive creation, read back;
  a taken name gets a suffix. A failed export removes only what it created and never looks complete.

**Measuring**
- One evaluation command for document checks and quality results, with versions, OCR settings, denominators,
  exclusions and completion state. Test counts, synthetic cases and timings name their own command and purpose.
- Measure before tuning; change one thing at a time; compare old and new on the same full evaluation.
- Checks must challenge the producer: compute budgets independently, compare visible references and disclosures,
  give empty output and failed checks explicit outcomes.

**Working**
- Tests never depend on timing: wait for the condition, with a generous limit only to stop a hung test.
- Heavy work runs in worker processes with a time limit per file; a crash or timeout is reported plainly, never as
  a result. Bound the whole job (transfer, cleanup, export); cancelling keeps the last result and stale results
  never replace it.
- The window is updated in place: typed text, focus and scroll position stay when results arrive.
- Don't use ClassiFile's internal summary as training data.

**The look**
- Two complete themes, light and dark, in one tokens file (`summarease/tokens.py`); the style sheet and Qt palette
  are built from the theme in use. Shared suite roles (greys, amber, red, spacing, radii) match ClassiFile's; the
  accent is violet #6C47FF (#9D85FF for text and links in the dark theme).
- The accent is used sparingly: the primary button, selection, focus and links. Errors are the only red.
- Contrast is tested: text at least 4.5:1, icons, borders and focus at least 3:1, in both themes.
- Reading panes keep a 70–90-character measure (`READING_CHARS = 80`) while the panes fill the window.
- Check at 125% (the owner's scaling), both themes, narrow and wide, with Reduce motion.
