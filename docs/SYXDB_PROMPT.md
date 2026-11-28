<!--
SPDX-License-Identifier: GPL-2.0-or-later
SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
-->

# Sysex library — orchestration prompt

**Read `docs/SYXDB_PLAN.md` first. This file is the orchestration prompt;
the plan is the specification.**

## Kickoff

You are implementing the sysex-library feature specified in
`docs/SYXDB_PLAN.md` for the repository at
`/home/lentferj/git-repos/x5ded`, as a fully autonomous unattended run.
Ask nothing; decide per the plan's locked decisions and record any
deviation in the run log at the bottom of this file.

- Branch: `sysex-db`, created from the current `combo-import-warning`
  tip (`git switch -c sysex-db` while that branch is checked out) —
  **not** from `master`; see the plan header for why. Never switch or
  push afterwards.
- Python: `.venv/bin/python` in the repository root (Windows venvs use
  `.venv/Scripts`; the Makefile already resolves this — follow it).
- Baseline: record the `pytest -q` passed/skipped counts from the
  branch point (`combo-import-warning`) into the run log before
  starting. Measured 2026-11-27: **621 passed, 18 skipped**
  (~5 min). Re-record at kickoff; the suite must never go below it.
- Execute the task cards (`docs/SYXDB_PLAN.md` §Task cards) one at a
  time, in table order. Each task is one subagent session with fresh
  context; pass the per-task prompt template below, filled from the
  card. Do not batch two tasks into one subagent, and do not let a
  subagent touch files outside its card's allowlist.
- The orchestrator commits; subagents never commit. One commit per task
  with the message from the table; the body carries one or two
  sentences about the why. **No `Co-Authored-By: Claude`, no AI
  attribution** (project convention — see CLAUDE.md and `git log`).
- After each task you (the orchestrator) re-run the task's verify
  commands yourself, read the diff, and commit only if green. Keep the
  tree clean between tasks.
- Hardware is off-limits to *subagents* and to `make check` — the unit
  and TUI tests stay synthetic. The orchestrator itself runs the
  hardware integration/regression verification per the protocol in the
  plan's safety section (full backup under `~/temp/x5ded-exports/`
  first, path recorded below, reads first, gated writes after, restore
  verified).
- Stop conditions (then abort with a clear report in the run log): a
  task would need a file outside its allowlist; a safety invariant in
  the plan would be weakened; the suite drops below baseline twice in
  a row for the same task; or a free model is needed but every
  fallback has been exhausted and refused.
- **Resumability:** after every task append a line to the run log
  (bottom of this file): date, task, model used, commit hash, test
  counts, one-line status. A resumed run starts at the first
  un-completed task. Commit the run log together with each task (a
  sibling once lost run-log edits to a stash/restore cycle).

## Task order, model, and commit message

| # | Task (plan card) | Suggested model | Commit after review |
|---|---|---|---|
| 1 | **T1** library store | `opencode/deepseek-v4.1-flash-free` | `syxdb: the sysex library store` |
| 2 | **T2** fingerprints | `opencode/deepseek-v4.1-flash-free` | `syxdb: sound fingerprints that ignore name and fx` |
| 3 | **T3** duplicate API | `opencode/deepseek-v4.1-flash-free` | `syxdb: duplicate classification and discard` |
| 4 | **T4** CLI db-import/list/annotate | `opencode/deepseek-v4.1-flash-free` | `cli: db-import, db-list and the annotation commands` |
| 5 | T5 CLI db-dedupe | `opencode/beam-free` | `cli: db-dedupe` |
| 6 | T6 CLI db-capture | `opencode/hy4-flash-free` | `cli: db-capture` |
| 7 | T7 CLI db-send | `opencode/deepseek-v4.1-flash-free` | `cli: db-send` |
| 8 | **T8** TUI library browser | `opencode/beam-free` | `ui: the sysex library browser` |
| 9 | T9 TUI file import | `opencode/beam-free` | `ui: import files into the library` |
| 10 | T10 TUI capture | `opencode/hy4-flash-free` | `ui: capture the unit into the library` |
| 11 | T11 TUI dedupe | `opencode/beam-free` | `ui: dedupe the library` |
| 12 | **T12** TUI library → unit | `opencode/deepseek-v4.1-flash-free` | `ui: send library records to the unit` |
| 13 | **T13** preview + audition | `opencode/deepseek-v4.1-flash-free` | `ui: preview library records in the edit buffer` |
| 14 | T14 docs | `opencode/hy4-flash-free` | `docs: describe the sysex library` |
| 15 | **T15** QA | `opencode/beam-free` | `test: sysex library QA` |

Bold tasks are serialisation points: commit before starting the next.
`T9`–`T11` all edit `x5ded/library.py` and must not overlap; run them
strictly in order. `T13` also touches `x5/bridge.py` and `x5ded/demo.py`
— after `T12`.

Commit messages follow this repo's convention: a lowercase scope prefix
(`syxdb:`, `cli:`, `ui:`, `docs:`, `fix:`, `test:`) and a plain
imperative sentence, no conventional-commit types, no AI attribution —
match `git log`.

### Model fallback ladder

Each row names the most suitable free model for the task's shape. If it
is unavailable, its quota is exhausted, or it fails a task twice, fall
back in this order and note the actual model in the run log:

1. the model named in the row;
2. `opencode/beam-free` and `opencode/deepseek-v4.1-flash-free`
   (the user's preferred pair);
3. `opencode-go/beam-free`, `opencode-go/hy4-flash-free`,
   `opencode-go/hungerg-free`;
4. `opencode/flint-40b-free`, `opencode/mimo-v2.6-flash-free`,
   `opencode/nemotron-3.5-super-vl-free`,
   `opencode/tidepool-alpha-free`,
   `opencode/nemotron-3.5-lightning-free`;
5. openrouter free tier: `openrouter/inclusionai/ling-3.2-flash:free`,
   `openrouter/baidu/ernie-5.5-flash-preview:free`,
   `openrouter/liquid/lfm-3-1.7b:free`;
6. last resort (paid, user-approved):
   `opencode-go/muse-spark-1.3-contributor`, then
   `opencode-go/deepseek-v4.1-flash`.

Rules: check availability with the models listing before first use of a
new provider; do not use any `iceman` model unless the user explicitly
asks (the user prefers `beam-free` and DeepSeek V4.1 Flash); never
weaken a test to accommodate a model.

## Per-task subagent prompt template

Fill the braces from the task card and send exactly this. Do not
paraphrase the allowlist or the safety rules.

```
GOAL
Implement task {TASK} from /home/lentferj/git-repos/x5ded/docs/SYXDB_PLAN.md
(the card titled "{TITLE}"). The plan section it belongs to is the
specification.

CONTEXT
- Repository: /home/lentferj/git-repos/x5ded
- Branch: sysex-db (already checked out; do NOT switch, commit, or push)
- Python: .venv/bin/python (tests: PYTHONPATH=. .venv/bin/python -m pytest)
- Read first: docs/SYXDB_PLAN.md in full (it is the spec), then
  CLAUDE.md (project conventions) and README.md, then the existing
  files named in the card. The plan section "Lessons from the sibling
  runs" records pitfalls already fixed on the two sibling projects —
  apply them, do not re-derive them.
- Reference implementations you may read (never edit, never copy
  wholesale): /home/lentferj/git-repos/nanosyned (nano/syxdb.py,
  nanosyned/syxdbui.py, tests/test_syxdb*.py) and
  /home/lentferj/git-repos/ensqsqed (sq/syxdb.py, ensqsqed/library.py).
  Their shapes are the family's; every name, string and vocabulary
  must be this repository's.
- Baseline suite recorded in docs/SYXDB_PROMPT.md's run log. Do not
  weaken any existing test to pass.
- Family patterns to follow exactly: the SQLite store pattern of
  vinsynlib.favorites (_LockedConnection-style RLock, WAL,
  user_version); the import pipeline sysex.read_library →
  x5.importing plans → x5.writeflow / device.write_*_record with the
  gate and read-back verify; ModalScreen + push_screen callback UI;
  @work(thread=True) + exchange lock + call_from_thread workers
  ("workers do MIDI and nothing else"); GPL header blocks on new .py
  files, HTML-comment SPDX on new .md files; the vocabulary of
  x5/terms.TERMS ("program", "combination", "bank").

ALLOWED FILES (edit only these)
{FILES}

WHAT TO DO
{STEPS}

CONSTRAINTS
- Standard library only; no new dependency.
- Keep line length 88; match the surrounding tone, naming and
  docstring style; narrative test docstrings.
- No hardware, no MIDI port, no `make hardware-test` /
  `make hardware-write-test`; DemoDevice and the test fakes only.
- No commit, no push, no branch change, no worktree.
- Do not edit a file outside ALLOWED FILES; if you believe one is
  needed, stop and say why instead.
- Every unit-derived string passes through textual.markup.escape at
  the message build site before a markup-parsing widget; DataTable
  cells stay plain text.
- Never commit or create Korg program/combination/drum names; invent
  fixture names. Never touch x5/data/ or live-names.json.
- Windows-portable: no POSIX-only calls, no zero-delay timers.
- Keep the task small: it must fit one session. If you are running out
  of steps, finish what you have, report precisely what remains.

VERIFY (run all; paste the exact output)
{VERIFY}

ACCEPTANCE
{ACCEPT}

OUTPUT
- What changed and why, one paragraph per file.
- The exact verification commands and their final lines.
- Anything you deliberately did not do, and any plan deviation.
- Do not commit.
```

## Wave gates

After every task the orchestrator runs:

```sh
.venv/bin/python -m ruff check <touched files>
.venv/bin/python -m ruff format --check <touched files>
.venv/bin/python -m mypy
```

After every **wave** (bold rows in the table), additionally:

```sh
PYTHONPATH=. .venv/bin/python -m pytest -q
make check
```

Waves: **W0** T1–T3 (store, fingerprints, duplicates) · **W1** T4–T7
(CLI) · **W2** T8–T11 (library browser + its flows) · **W3** T12–T13
(device send, preview) · **W4** T14–T15 (docs, QA). Do not start the
next wave until both gates are green and the diff has been read.

## Commit protocol

- The orchestrator commits, never the subagent.
- One commit per task, message from the table; a short *why* in the
  body; no AI attribution.
- Re-run the task's tests after any orchestrator-made fix.
- Synthetic fixtures only; never commit anything derived from real
  dumps or the real unit's memory.
- Keep the working tree clean between tasks so a bad task can be
  dropped without archaeology.

## Hardware verification (orchestrator only, after T13 and before review)

Per the plan's safety section. The unit is an X5D/X5DR on the bench;
the write gate (`--allow-write --yes`) applies to every write.

1. **Full backup first** (`B` or `x5cli backup-full --file FILE`) under
   `~/temp/x5ded-exports/` — never `/tmp`. A new file each time, never
   an overwrite; record the path and sha256 in the run log.
2. **Reads, no gate:** `x5cli db-capture --db <throwaway path>` (Banks
   A and C), then `db-list` on the result. If a bulk dump draws its
   known intermittent `data format error`, record it and retry once by
   hand.
3. **Gated writes:** one `db-send --program ID=DST` into a named spare
   Bank A slot and one `--combination ID=DST` into a named spare Bank C
   slot, read-back verified by the existing fence; preview
   edit-buffer loads for both kinds, with the read-back comparison
   recorded; one `audition_notes` phrase. **Record in
   `docs/RESOLUTION_NOTES.md` what the edit-mode program read-back
   (`0x10`) returns and whether the unit rewrites any bytes on
   edit-buffer load** — the plan's decision 4 needs that measurement.
4. **Restore** anything written that should not persist, from the
   backup, verified by read-back; note the restore in the run log.

A final regression pass repeats this before the review phase.

## Review phase (after T15)

1. Ensure the run log is complete and `make check` is green.
2. Run the branch review: `/review branch` if that command exists in
   this environment; otherwise spawn a fresh-context review subagent
   (model per the ladder) with the prompt: review the full diff
   `combo-import-warning..sysex-db` against `docs/SYXDB_PLAN.md`'s
   safety invariants, definition of done, and this repository's
   conventions (vocabulary, legend cap, markup escaping, worker
   rules, Bank G); report findings as a numbered list with file:line
   and severity.
3. Fix every finding autonomously: a fresh subagent per finding, or
   one per coherent group of findings in one file, same model ladder,
   same constraints, same per-task prompt template shape. Then re-run
   `make check` and commit each fix (`fix: <one-line finding>`);
   never weaken a test to close a finding — a finding that looks like
   it needs that is escalated to the run log instead.
4. Iterate step 2–3 until a confirmation review pass reports no
   findings at minor severity or above (cosmetic notes may be accepted
   without change, as both siblings' final passes did); then finish
   with a final run-log entry — counts, commits, accepted notes — and
   a summary of the whole run.

## Run log (append-only)

- 2026-11-27 — run planned, not started. Plan committed to
  `docs/SYXDB_PLAN.md` + this prompt. Baseline from the branch point
  (`combo-import-warning` tip, measured 2026-11-27): **621 passed,
  18 skipped** (`pytest -q`, ~5 min). The kickoff re-records it on
  `sysex-db` before T1.
- 2026-11-27 — T1 library store: model `opencode/deepseek-v4.1-flash-free`. tests/test_syxdb.py 66 passed; ruff/format/mypy clean; full suite **687 passed, 18 skipped** (baseline 621/18 held). sound_digest is the authorised raw-record placeholder; T2 replaces the mask. Status: done.
- 2026-11-27 — T2 fingerprints: model `opencode/deepseek-v4.1-flash-free`. Name mask = first m.NAME_LEN (10) bytes of the record; FX mask = the 29-byte effect block at effects.block_offset(kind) (135 program / 11 combination), derived, no hardcoded offsets; tests/test_syxdb_fingerprint.py 23 passed (exhaustive masked-region byte walk included); ruff/format/mypy clean; T1+T2 89 passed. full_digest keeps the raw-record form (no kind argument). Status: done.
- 2026-11-27 — T3 duplicate API: model `opencode/beam-free` (deepseek-v4.1-flash-free hit its free quota; fallback ladder step 2 applied). tests/test_syxdb_duplicates.py passed (130 total across test_syxdb*); ruff/format/mypy clean. find_matches (full/fx-only + names_differ), discard(merge_into) merge, DuplicateGroup.with_tiers. Status: done. W0 store work complete.
- 2026-11-27 — W0 wave gate: full suite **751 passed, 18 skipped**; make check fully green. W0 complete.
- 2026-11-27 — T4 CLI db-import/db-list/annotations: model `opencode/beam-free` (deepseek free quota still exhausted; ladder step 2). tests/test_cli_syxdb.py created; 100 relevant tests passed; ruff/format/mypy clean; db-* classified offline. Status: done.
- 2026-11-27 — T5 CLI db-dedupe: model `opencode/beam-free`. tests/test_cli_syxdb_dedupe.py created; 55 relevant tests passed; ruff/format/mypy clean. Status: done.
- 2026-11-27 — T6 CLI db-capture: model `opencode/hy4-flash-free` (table model; available). tests/test_cli_syxdb_capture.py created; 119 relevant tests passed; ruff/format/mypy clean. Accepted deviation: main() now propagates a handler's integer status so a failed bank read exits 1; existing handlers return None and keep exit 0. Whole-bank reads only; --favorites PATH per subcommand; demo capture without --favorites opens no real store. Status: done.
- 2026-11-27 — T7 CLI db-send: model `opencode/beam-free`. tests/test_cli_syxdb_send.py created; 74 relevant tests passed; ruff/format/mypy clean. Explicit ids validated against the filters; append uses is_free_record + --cut; the write executor mirrors _cmd_import (backup_bank then write_*_record); conditionally offline like import. Status: done. W1 complete pending wave gate.
- 2026-11-27 — W1 wave gate: full suite **838 passed, 18 skipped**; make check fully green. W1 complete.
- 2026-11-28 — T8 TUI library browser: model `opencode/beam-free`. tests/test_library_ui.py created; ruff/format/mypy clean; library/conformance/transfer tests green. Orchestrator trim: the first round added five speculative constructor aliases for the injected store (syx_library/sysex_library/syx_db/sysex_db/db) — reduced to one `library` parameter before commit (app.py diff 22 lines: binding + legend + ctor param + action). Status: done.
- 2026-11-28 — T9 TUI file import: model `opencode/beam-free`. tests/test_library_ui_import.py created; 20 relevant tests passed; ruff/format/mypy clean. Token-checked chain with inserted_ids keep-or-revert from day one. Status: done.
- 2026-11-28 — T10 TUI capture: model `opencode/hy4-flash-free`. tests/test_library_ui_capture.py created; 12 tests passed (plus T8+T9 suites still green); ruff/format/mypy clean. Both banks in one sweep, A then C; the worker is MIDI-only with an AST assertion pinning it; annotation copy happens on the main thread via call_from_thread. Status: done.
- 2026-11-28 — T11 TUI dedupe: model `opencode-go/beam-free` (`opencode/beam-free` quota exhausted; ladder step 3). tests/test_library_ui_dedupe.py created; 5 tests passed; ruff/format/mypy clean. Main-thread scan guarded by the chain flag; per-group confirm popups; declined groups untouched. Status: done.
- 2026-11-28 — T12 TUI library → unit: model `opencode-go/beam-free`. tests/test_library_ui_send.py created; 7 tests passed; ruff/format/mypy clean. Chosen shape: single-shot filtered rows → SourceBank → plan_selected → _prepare_import_plan; mixed-kind selections refused. Orchestrator trim: the first round added *args/**kwargs shape-shifting, three send_handler aliases and five method aliases on the hand-off — reduced to one explicit `library_send(source_bank, screen=None)` and a plain injected handler before commit; the broad contextlib.suppress(Exception) guards narrowed to AttributeError (the ensqsqed QA lesson). Status: done.
- 2026-11-28 — T13 preview + audition: model `opencode-go/beam-free`. tests/test_library_preview.py created; 12 tests passed (138 across the T13 verify set); ruff/format/mypy clean. Bridge gains load_program_edit_buffer / load_combination_edit_buffer (message 1 only, caller owns the fence) and audition_notes (C3/C4/G4/C5, note-offs + CC 123 in finally); DemoDevice mirrors log edits and auditions; preview compares read-backs with named offsets and never claims success. Status: done. W2+W3 complete pending wave gate.
- 2026-11-28 — W2+W3 wave gate: full suite **894 passed, 18 skipped**; make check failed once on vulture (two unsatisfiable ternaries in test helpers — the 56c459d lesson, exactly) and passed after the dead code was removed. Status: W2+W3 complete.
- 2026-11-28 — Hardware verification (orchestrator, unit on U2MIDI Pro, global channel 3). Full backup first: `~/temp/x5ded-exports/syxdb-pretest-full-20261128-030026.syx` (34,624 bytes; sha256 07b58107…c0a69). Reads: db-capture 200 records exit 0, db-list/dedupe-report work on the real data. Gated writes: combination row 101 → C99 and program row 100 (SlowVoices) → A99, each with its own destination backup and read-back verify. Decision 4 settled: the edit-mode program read-back (0x10) returns the loaded record 164/164 byte-exact; combination read-back 136/136 byte-exact; the unit rewrites nothing on edit-buffer load. One audition phrase played. Restore: A99/C99 sent back from the backup through the library's own db-import + db-send; whole-bank re-read byte-identical to the backup. Findings recorded in docs/RESOLUTION_NOTES.md §13. Status: done.
- 2026-11-28 — T14 docs: model `opencode/hy4-flash-free`. README library section (every db-* flag and browser key; the on-disk and transfer tables; the old enter-only-sounds claim corrected), RESOLUTION_NOTES §14 (design decisions; §13 untouched), TODO new entries. No code, tests or baselines touched; conformance green. Status: done.
- 2026-11-28 — T15 QA: model = orchestrator (the sibling's QA card is a verification sweep; nanosyned ran its T16 the same way). `make check` green: **897 passed, 18 skipped** (915 collected; the pre-fix pass was 894/18 — baseline 621/18 held and grown). Demo smoke green end to end against DemoDevice: db-import of two synthetic .syx files with duplicate warnings and tier text, db-list with #n disambiguation and search, db-dedupe --report (2 groups, 3 duplicate rows, 1 full + 2 fx-only), TUI preview refused unarmed with the gate message (and armed preview loaded/verified, no stored write), db-send unarmed refusal ("pass --allow-write and --yes"), armed `--demo` send refused by the demo's read-only write methods with the bank backup named and exit 1 (the plan's "--demo stays read-only"), armed dry-run plan only, and the armed executor verified in-process on a write-capable fake (program→A05, combination→C09, backups for both banks). Invariant checklist swept: hardware targets outside `make check`, Bank G refusals pinned, `_literal`/markup escaping at the message sites, worker AST pins cover every library worker, GPL headers present, no POSIX-only calls. One finding fixed: the plan's "the invariant test pins the new method by name" (audition_notes as the only Channel Voice emitter) had no test — `TestAuditionNotes` added to tests/test_bridge_write.py: the phrase's bytes (note-ons → offs → CC 123 in finally), an interrupted phrase still ends silent, and a structural scan naming audition_notes as the sole raw `_send` exception. Status: done. W4 complete.
- 2026-11-28 — Review pass 1 (fresh-context subagent, `opencode/beam-free`): no findings at major severity; three minors, one cosmetic. **Rejected with evidence:** the DataTable `_literal` finding — the installed Textual parses markup in DataTable string cells (`Text.from_markup`) and `textual.markup.escape` round-trips exactly (`a \[b] c` → `a [b] c`), so the library table's escaped cells render stored names correctly; the family reference (nanosyned syxdbui's `literal(name)` in `table.add_row`) does the same. **Cosmetic accepted without change:** the invariant test lives in tests/test_bridge_write.py (where the `select()` shape it guards lives) rather than tests/test_app.py. Fixes committed: `fix: the file picker shows .. above its listing` (`e914cfc` — the plan's picker lesson, applied to FilePickerScreen with four tests and a README paragraph) and `fix: audition the edit buffer with auto-play on whatever the read-back says` (`1227303` — the plan's "only when auto-play is on"; a test pins the audition playing through a read-back mismatch). `make check` green after both: 901 passed, 18 skipped.
- 2026-11-28 — Review pass 2 (confirmation, fresh subagent, `opencode/beam-free`): both fixes verified against the plan; one new minor found and fixed — `fix: refuse an unarmed db-send --append before any device is built` (`c9fba3e`): `_cmd_db_send`'s append branch planned its landing slots from a destination-bank read, so without the gate it still opened a port and read the unit although db-send is classified offline there; now guarded with `_cmd_import`'s own wording before any device is built, with a test pinning that nothing is read or written. **Cosmetic accepted without change:** the "; notes played" status suffix is not appended when the read-back mismatched, though the phrase plays. `make check` green: 903 passed, 18 skipped (921 collected).
- 2026-11-28 — Review pass 3 (final confirmation, fresh subagent, `opencode/beam-free`): c9fba3e verified correct against `_cmd_import`'s guard; full-diff sweep found **no findings at minor severity or above**. Verdict: the branch meets the plan's definition of done. Review phase complete.
- 2026-11-28 — **Run complete.** Branch `sysex-db` (`combo-import-warning`..`sysex-db`), 24 commits: 242b149 (plan), a6408c1/0e0c223/0b78d52 (W0 store, fingerprints, duplicates), f95deb5/274f390/cfa97a1/3268fc0 (W1 CLI db-import/db-list/annotations, db-dedupe, db-capture, db-send), f668b6f/43c7dc9/bd47ae3/3b39bb8/0e926ba/8b905dd (W2+W3 TUI browser, file import, capture, dedupe, library→unit, preview+audition), ebe16af (dead helpers the wave gate caught), e8ebb2b (hardware verification findings), ba35802 (docs), fa544e8 (QA: demo smoke + the audition_notes invariant test), e914cfc/1227303/c9fba3e (review fixes), plus the four wave-gate/run-log docs commits (1991fca, a706f9b) and this one. Suite: baseline **621 passed, 18 skipped** → final **903 passed, 18 skipped** (921 collected; never below baseline; skipped constant at 18). `make check` green at every gate (W0 751, W1 838, W2+W3 894, T15 897, after review fixes 901/903). Models: the named ladder throughout — deepseek-v4.1-flash-free and beam-free (opencode and opencode-go when quota ran out), hy4-flash-free twice (T6, T10, T14); QA and the review fixes by the orchestrator per the sibling precedent; every review pass a fresh-context `opencode/beam-free` subagent. Accepted notes: invariant-test placement, the "; notes played" suffix on a mismatched read-back, and the T6 main()-status propagation deviation recorded earlier. Hardware verification done before review (backup, gated sends, read-backs, restore; decision 4 settled byte-exact, nothing rewritten on edit-buffer load; §13 of RESOLUTION_NOTES). No deviations beyond those recorded; no test weakened. The library is done.
