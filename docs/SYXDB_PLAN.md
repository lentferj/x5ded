<!--
SPDX-License-Identifier: GPL-2.0-or-later
SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
-->

# Sysex library — implementation plan

**Status:** planned, not implemented. This file is the specification;
`docs/SYXDB_PROMPT.md` is the orchestration prompt that executes it.
**Branch:** `sysex-db`, created from **`combo-import-warning`** — the
current tip, not `master`. Deliberate deviation from the two sibling runs
(nanosyned and ensqsqed both branched from `master`): this tool's import
pipeline gained the mapping UI, the referenced-programs handling and the
init-bank work after `master` was cut, and the library's send path reuses
exactly that code. Branching from `master` would plan the reuse of code
the branch does not have.

**As adopted:** the `syxdb-library` cutover shipped the shared library
described here. [SYXDB-ADOPTION.md](SYXDB-ADOPTION.md) records what moved,
what stayed, the git pin, the store migration, the unchanged keys/flags, and
the accepted UX deltas; this plan's body is left as the original
specification.

## Why

x5ded can import `.syx`/`.sqs` records onto the unit (`x5.sysex` →
`x5.importing` → `x5.writeflow`), export banks and favourites, and
remembers favourites through the family `Favorites` store — but
everything lives in files: there is no persistent library of imported
records. This feature adds a **sysex library database**: a local SQLite
store of program (164-byte) and combination (136-byte) records, imported
from files or read from the unit, with favourites, ratings, search and
filtering, a duplicate checker, and the existing import pipeline
(`x5.importing` plans → the `write_*_record` fence, verify, gate,
exchange lock) reused unchanged to send library records to the unit. It
also adds the sibling projects' pre-listen: load a library record into
the **edit buffer** (the parameter dump, message 1 of the write sequence,
without the write request) and optionally sound it with audition notes,
with toggled auto-preview on cursor move.

This is the x5ded adoption of the feature nanosyned shipped on its own
`sysex-db` branch and ensqsqed adopted after it
(`nanosyned/docs/SYXDB_PLAN.md`, `ensqsqed/docs/SYXDB_PLAN.md`, and their
run logs). The protocol facts differ (Korg X5D/X5DR, not the Alesis QS
family or the Ensoniq SQ-R Plus) and the shapes are named for this
repository's vocabulary; the store semantics, the duplicate policy table
and every safety discipline are adopted. §Lessons records what the
siblings' commits fixed so this run does not re-learn any of it.

## Locked design decisions (inherited and adapted)

1. **Two kinds: `program` and `combination`.** The X5 has two stored,
   writable record kinds and the library holds both from day one —
   unlike the siblings, who each shipped one kind and reserved the
   `kind` column. Validation is by kind: 164 bytes
   (`dumps.PROGRAM_RECORD`) or 136 (`dumps.COMBINATION_RECORD`);
   anything else is a `ValueError`. A program and a combination never
   compare as duplicates: different records, different digests, and a
   grouping key of `(kind, sound_digest)`.
2. **Preview = edit-buffer load + optional audition notes.** The write
   sequence is two messages: a parameter dump (`0x40` program / `0x49`
   combination) into the edit buffer, then a write request (`0x11` /
   `0x1A`) that stores it. The preview sends **message 1 only**, in the
   matching edit mode (`Mode.PROGRAM_EDIT` / `Mode.COMBINATION_EDIT`),
   exactly as `write_program_record` / `write_combination_record` already
   do; nothing is stored. Unlike the siblings' silent stores, the X5
   **acknowledges the load** with `DATA LOAD COMPLETED` (or refuses it
   with `DATA LOAD ERROR`), so "the unit took the bytes" is known from
   the reply. Read-back and audition, below.
3. **Preview is behind the `w` write gate.** It is an armed write: the
   `x5ded.gate.EditGate` is checked on the main thread before any worker
   exists, exactly like an import. Nothing is stored, but the unit's
   edit buffer and its mode change, so the fence applies. The load's
   Mode Change is part of the preview, gated with it, and the play mode
   is restored afterwards the way the write path's `finally` restores it.
4. **Read-back is honest about what is not known.** For combinations the
   read-back is settled: `0x19` (COMBINATION PARAMETER DUMP REQUEST)
   reads the combination edit buffer as `0x49` — that is
   `bridge.current_combination` today, and it is what the combination
   preview verifies against. For **programs** there is no established
   edit-buffer read: `current_program()` (`0x10`) reads "the program the
   unit is on", and what that returns while Program Edit mode is in
   force has never been measured. Until it is, the program preview
   compares against `current_program()` *if* the reply is 164 bytes, and
   reports the comparison result with named offsets — never claiming
   success over a read-back it cannot yet trust. The **first hardware
   pass records what the edit-mode read-back returns and whether the
   unit rewrites any bytes on load** in `docs/RESOLUTION_NOTES.md`
   (the sibling `85411eb` remap lesson and `f0509c6` centring lesson:
   model a firmware rewrite, never excuse one; keep the instrument's
   leading centring — this repo's `decode_name` already `.rstrip()`s
   only, and the store must not strip more).
5. **Duplicate fingerprint masks the name and the FX block.** The sound
   fingerprint is taken over the whole record with **the first
   `m.NAME_LEN` (10) bytes** — the name, which both record kinds carry
   first — and **the 29-byte common effect block** cleared to zero. The
   block's offset is derived from `x5.effects.block_offset(kind)` (135
   for programs, 11 for combinations; `docs/EFFECTS.md`), never
   hardcoded. The X5 record carries its effects inside it, so the
   Alesis second tier exists here from the start:
   - **full** — sound *and* FX identical (name may differ; the warning
     then says so) → "100% duplicate (sound and FX identical)";
   - **fx-only** — sound identical, FX block differs → "same sound, FX
     settings differ".
   A combination's timbre program references are part of the sound and
   are not masked: a combination pointing elsewhere is a different
   combination.
6. **Duplicate-cleanup semantics:** discard deletes the duplicate row;
   the surviving row keeps the best rating/favourite of its group and
   inherits tags/note/first-seen where it lacks them. Tags are never
   concatenated.
7. **Name handling:** the stored name is never mutated. It is derived
   once with `m.decode_name(record[: m.NAME_LEN])` — which strips
   trailing spaces only, exactly as every other call site does — and a
   unique row id distinguishes identical names; a `#n` display suffix is
   computed at render time only when a name occurs more than once among
   the rows shown. The real name is always what reaches the unit.
8. **Synthetic suite; orchestrator-only hardware verification
   (granted).** All unit and TUI tests stay synthetic (DemoDevice and
   the test fakes). The user has granted device access for
   integration/regression verification: the orchestrator may drive the
   real unit with read **and** write operations after (a) a full unit
   backup taken with the app's existing path (`B` /
   `x5cli backup-full`, whose `.syx` files default to
   `~/temp/x5ded-exports/`) and stored durably there — **never
   `/tmp`** — (b) the path recorded in
   the run log, and (c) the project's gates (`--allow-write --yes`)
   honoured. Everything written is recoverable from that backup.
   Bank G is never written and cannot be dumped, so it is outside this
   entirely.

## Lessons from the sibling runs — fixed before they can happen here

Each of these was a real commit on the nanosyned or ensqsqed
`sysex-db` branch. The task cards below assume them; a subagent must not
re-derive them. Hashes are the siblings'.

- **Duck-type injected stores** (nanosyned `ec1fa4b`). The library
  screen accepts a store, a path or `None`, and coerces by surface —
  `callable(getattr(value, "list_records", None))` — never by
  `isinstance` against its own class, and never by falling through to
  `str()` on something that is not provably a path (the sibling once
  created a SQLite file named like an object's `repr`). x5ded injects
  `favorites` the same way today; the library store follows.
- **Compare screens by `type(screen).__name__` in tests** (nanosyned
  `9a34d27`), and patch through the importing module's binding —
  `monkeypatch.setattr(library.mod, "helper", boom)` — never through a
  fresh `import` (nanosyned `2603777`, where a mid-suite
  `sys.modules` eviction made a patch land on the wrong module object
  and the test passed vacuously).
- **Escape every unit-derived string at the render boundary**
  (nanosyned `69ad7c4`; ensqsqed `593725a`, then `9712b90` which
  replaced hand-rolled bracket escapers). Use
  `textual.markup.escape` at the message build site — hand-rolled
  escapers miss backslash-adjacent cases. `DataTable` cells are plain
  text and safe; `Static`/status lines are markup and are not.
- **Preview fails closed, and silent-vs-loud is deliberate**
  (nanosyned `69ad7c4`). A missing gate object refuses; a locked gate
  refuses loudly on the explicit preview and skips **quietly** on
  auto-preview (no status spam per cursor move). The `a` toggle reports
  the gate state once at toggle time, and enabling it with the gate
  locked styles the status line refused until `w` arms.
- **Timers re-validate the screen stack when they fire** (nanosyned
  `51d53d4`). The auto-preview debounce fires only if
  `self.app.screen is self` — a dialog pushed during the 0.5 s window
  must cancel the send. Keep delays non-zero: zero-delay timers are a
  Windows hazard.
- **Preview stays out of live chains** (ensqsqed `84ea279`): `l`,
  `_start_preview` and `_fire_auto_preview` refuse with
  "busy — a chain is live" while an import/capture/dedupe chain runs,
  and auto-preview stays quiet.
- **Share the gate object, not the gate state** (nanosyned `9d2ebf2`).
  The library modal binds `w` to the app's single `EditGate` instance
  ("held, not copied"); arming inside the library persists after it
  closes. Tests assert object identity.
- **Long interactive chains carry a token and a side-effect list**
  (nanosyned `8f69767`). Every chained popup sequence owns a fresh
  `object()` token, every step checks it, `on_unmount` invalidates it;
  a stopped run records `inserted_ids` — exactly the rows *this run*
  inserted — and offers keep-or-revert; `E` erase is refused while a
  chain is live. Status line and detail line are separate widgets, so
  one message shows once.
- **Capture copies the slot's favourite annotations once** (nanosyned
  `856888a`). Reading the unit into the library looks up the favourites
  store for each slot and passes `favourite/rating/tags/note` into the
  insert — a one-time copy, not a link; skipped duplicates keep their
  original row untouched; a demo run without an explicit `--favorites`
  reads no real store.
- **Name mismatches from firmware rewrites are modelled, not excused**
  (nanosyned `85411eb`) — decision 4 above. The X5's edit-buffer
  read-back and possible byte rewrites are measured by the first
  hardware pass, not assumed.
- **Keep the instrument's leading centring** (ensqsqed `f0509c6`):
  derived names use the same strip as every other call site
  (`decode_name`'s trailing-only `.rstrip()`); `.strip()` in the store
  silently rewrites centred names. Only the free-slot test
  (`sysex.is_free_record`) may compare a stripped name, and it already
  does.
- **The search is case-insensitive; `esc` backs out a layer at a time;
  the favourite filter has a non-favourites side** (nanosyned
  `4046298`). `list_records` compiles with `re.IGNORECASE` (an inline
  `(?-i:...)` opts out); `esc`/`q` clears the search, then the rating
  filter, then returns the view to all records, and only then closes;
  the view cycles all → favourites → non-favourites, and the browser
  title shows the active view, search, rating filter and sort.
- **An annotation refresh must not move the viewport, and a table
  rebuild is not a cursor move** (nanosyned `6a85c9b` + §45). Refill
  records the old scroll offset and row count and restores it when
  neither changed; the refill records the row it kept, and the
  highlight handler only schedules auto-preview when the highlighted
  id differs from that anchor — otherwise pressing `f` made a sound on
  the sibling.
- **The file picker shows `..`** (nanosyned `1da2001`). x5ded's
  `FilePickerScreen` binds `backspace` to the parent folder but shows
  no way back; the listing gains a `..` row whenever the folder has a
  parent, cursor still starting on the first real entry.
- **The audition phrase starts an octave lower** (nanosyned §44):
  C3/C4/G4/C5, not C4/G4/C5.
- **Word-precise safety invariants** (nanosyned `527b7de`). This repo's
  analogue: **Bank G is never written** — and it cannot be dumped at
  all, so it is never captured or exported either. Say which verb is
  forbidden where it matters.
- **Dead parameters in test helpers are a smell** (nanosyned
  `56c459d`): pin the assumption instead; vulture runs in `make check`.
- **An id excluded by the selection filters is a usage error, not a
  silent skip** (nanosyned `a9dc2c4`): `--program ID=DST` /
  `--combination ID=DST` are validated against the filters.

## Protocol facts that shape this feature

- Program records are **164 bytes** (`x5.dumps.PROGRAM_RECORD`),
  combinations **136** (`COMBINATION_RECORD`). The name is the **first
  `m.NAME_LEN` (10) bytes** of either record, space-padded;
  `m.decode_name` strips trailing spaces only. There are no bit-level
  name fields here — the sibling low-bits-first traps do not apply.
- **Both unit reads are whole-bank.** `0x1C 0x01` (which must be
  preceded by the `0x1C 0x00` priming request — without it the unit
  answers "data format error" every time) returns the 0x4C All Program
  dump; `0x1D 0x00` returns the 0x4D All Combination dump. There is no
  per-slot read request, so a capture is one message per bank and a
  failed bank read is named as a whole — the "failed slot named and
  skipped" lesson does not apply per slot.
- **The bulk dumps are intermittently refused.** A known, unexplained
  fault (README's troubleshooting table, TODO.md): a bank dump
  sometimes answers `data format error` where it dumped before. A
  capture that hits it names the bank, keeps the other bank's result,
  and exits non-zero — it does not retry on its own.
- **Writes are two-message and acknowledged.** `0x40`→`0x11` for
  programs, `0x49`→`0x1A` for combinations, each preceded by a Mode
  Change to the matching edit mode; the unit answers `DATA LOAD
  COMPLETED` / `WRITE COMPLETED` or an error reply. The
  `write_program_record` / `write_combination_record` fence verifies by
  whole-bank read-back. The preview reuses message 1 only.
- **This machine answers back.** A bad request draws `data format
  error` (0x26), `data load error` (0x24) or `write error` (0x22), not
  silence; `DeviceRefused` is distinct from a timeout and callers say
  which happened. Never collapse the two.
- **Bank G is read-only General MIDI ROM and has no dump request.** It
  is never written, sent, captured, or exported. Programs and
  combinations are slots 000–099 on Banks A and C; there is no
  slot-127-style exclusion here.
- **Combinations reference Bank A programs** (`writeflow.
  combination_program_slots`). The library stores the record as it is,
  references included; a send rewrites references only where the
  existing import flow already does (`--programs keep|free`), and v1
  does not add a references view (recorded in Limits).
- **A Mode Change is a state change**, not a data write: it decides
  what the unit is doing and can discard an unsaved edit buffer. The
  preview owns its two mode changes (into the edit mode, back to the
  play mode) inside its gated fence.
- `select()` is currently the only Channel Voice emitter in the code
  and the `enter`-only-sounds invariant is pinned by
  `tests/test_app.py::TestCursorIsSilent` /
  `test_enter_is_what_selects`. Adding audition notes requires a
  **deliberate, narrow relaxation**: notes may only be sent inside the
  new bridge audition method, the invariant test must be updated to
  name it, and the cursor must stay silent by default (auto-preview
  off by default, persisted like `import.folder`).

## Library store — `x5/syxdb.py`

- File: `sysex-library.db` beside `favorites.db` in the per-platform
  app data dir (`x5.favorites.data_dir()`, app name `x5ded`); overridable
  per call site and by a `--db PATH` CLI flag; tests always inject a
  path; `:memory:` special-cased.
- One `sqlite3` connection per store, `check_same_thread=False`,
  guarded by an `RLock` (`_LockedConnection`, the established pattern
  of `vinsynlib.favorites`; results fetched inside the lock);
  `PRAGMA journal_mode=WAL`; schema version via `PRAGMA user_version`;
  a **newer** schema is refused with `RuntimeError`, never guessed.
- Context-manager `close()`; a `transaction()` context manager (lock +
  commit/rollback) for multi-row operations.

```sql
CREATE TABLE IF NOT EXISTS records (
    id           INTEGER PRIMARY KEY,
    kind         TEXT    NOT NULL DEFAULT 'program',   -- program | combination
    record       BLOB    NOT NULL,
    name         TEXT    NOT NULL DEFAULT '',
    name_key     TEXT    NOT NULL DEFAULT '',   -- lower(name)
    sound_digest TEXT    NOT NULL DEFAULT '',
    full_digest  TEXT    NOT NULL DEFAULT '',
    source_kind  TEXT    NOT NULL DEFAULT '',   -- syx | sqs | device
    source_path  TEXT    NOT NULL DEFAULT '',
    source_slot  INTEGER,                       -- slot in the source, if any
    source_label TEXT    NOT NULL DEFAULT '',   -- bank label / 'device A'
    imported_at  REAL    NOT NULL DEFAULT 0,
    favourite    INTEGER NOT NULL DEFAULT 0,
    rating       INTEGER NOT NULL DEFAULT 0,    -- 0..5
    tags         TEXT    NOT NULL DEFAULT '',
    note         TEXT    NOT NULL DEFAULT '',
    active       INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS records_kind_sound ON records (kind, sound_digest);
CREATE INDEX IF NOT EXISTS records_name_key   ON records (kind, name_key);
CREATE INDEX IF NOT EXISTS records_rating     ON records (rating DESC);
CREATE INDEX IF NOT EXISTS records_active     ON records (active);
```

Extensibility without migration: a later kind (the unit's drum or
global records, if a verified write path for them ever exists) is a new
`kind` value plus, at most, extra nullable columns — no schema rewrite.
Non-sound kinds simply leave the name/digest columns empty.

### API (shape; names may be adjusted, semantics may not)

- `SyxLibrary(path)` — open/create/migrate; `default_path()`.
- `insert_record(record, *, kind, source_kind, source_path, source_slot,
  source_label, name=None, favourite=False, rating=0, tags="", note="")
  -> id` — validates the kind's size (`ValueError`), derives `name` via
  `m.decode_name(record[: m.NAME_LEN])` when not given, computes
  digests, returns the row id.
- `get(id)`, `list_records(...)`/`search(...)`, `count()`.
- `find_matches(record, kind) -> list[SyxMatch]` — duplicate lookup;
  `SyxMatch(row, tier, names_differ)` with tier `full` / `fx-only`.
- `discard(id, *, merge_into=None)` — delete the row; when a survivor
  id is given, merge annotations: `rating = max`, `favourite = either`,
  `tags`/`note` filled from the discarded row only where the survivor
  has none (the survivor's list is kept when it has one; lists are
  **never** concatenated), `imported_at = earliest`. Same id →
  `ValueError`; missing id → named `ValueError`/`KeyError`.
- `set_favourite(id)`, `toggle_favourite(id)`, `set_rating(id, 0..5)`
  (`ValueError` outside 0..5), `set_tags(id, ...)`, `set_note(id, ...)`,
  `set_active(id, ...)` (soft hide, never a delete).
- `display_names(rows) -> dict[id, str]` — real name, `#n` suffix only
  when `name_key` occurs more than once among the rows shown; `n` =
  1-based rank ordered by `id` within the name group. Render-time only;
  it never reaches a record or a send.
- `duplicate_groups(*, kind=None, inactive=False) ->
  list[DuplicateGroup]` — group active records by `(kind,
  sound_digest)`; best row = highest rating, then favourite, then
  earliest `imported_at`, then lowest id; deterministic total order.
- Filters for listing/sending: `search` (regex on `name`,
  case-insensitive, invalid regex refused with `ValueError`),
  `favourites: bool | None` (`None` all, `True` favourites, `False`
  non-favourites — the three-way form from the sibling's §43, from the
  start), `rating_equal`, `rating_at_least`, order
  `id|name|rating|added` — every order with a total secondary key so
  two runs agree.

### Fingerprints

- `sound_digest(record, kind)` — SHA-256 hex over the record with the
  name bytes (`0 .. m.NAME_LEN - 1`) and the effect block
  (`x5.effects.block_offset(kind)` .. `+29 - 1`) cleared to zero. The
  mask is derived once from `m.NAME_LEN` and
  `effects.block_offset(kind)` / the block width in
  `docs/EFFECTS.md`, held as named constants with citations, and
  pinned by round-trip tests, including a walk over every byte of the
  masked regions (the sibling's exhaustive-walk lesson).
- `full_digest(record)` — SHA-256 hex over the raw record. This repo
  has no `identity` module; the digest lives here, next to the mask,
  and is not aliased to anything else.
- `fx_bytes(record, kind)` — the effect block's 29 bytes, for the
  tier comparison between two records with equal `sound_digest`.
- Both digests truncate nothing and refuse a wrong-sized record like
  the import path does.

### Duplicate classification

For an incoming (or stored) record against rows of the same kind with
the same `sound_digest`:

- **full** — sound and FX identical → "100% duplicate (sound and FX
  identical)"; the warning additionally notes when the names differ.
- **fx-only** — sound identical, FX block differs → "same sound, FX
  settings differ".

Import-run options (TUI checkboxes, CLI flags), mutually combinable
into one policy:

| Policy | Behaviour |
| --- | --- |
| bypass (`--no-dupe-check`) | no check at all, no warnings |
| auto-discard full (`--discard-full`) | silently skip **full** hits, keep everything else |
| auto-discard full+fx (`--discard-sound`) | also silently skip **fx-only** hits |
| neither (default) | per-hit decision; TUI: a confirm popup per hit; CLI: keep the record with a loud warning line per hit, naming matched row id, name, and tier |

Every hit report names the matched row id, its name, and its tier.

### Discard on stored content (`db-dedupe`)

Group active records by `(kind, sound_digest)`. Within a group the
**best** row survives: highest rating, then favourite, then earliest
`imported_at`, then lowest id. Every other row is discarded after the
user agrees; tier vs. the survivor is reported per row. Annotation
merge into the survivor as under `discard`. A `--report` mode lists
the groups and changes nothing.

## CLI — `x5cli`

All commands accept `--db PATH` (override) and follow the existing
parser/help conventions; read-only commands never need a gate;
`db-send` is a write (`--allow-write --yes`), `db-capture` is a device
read and is ungated; `db-import`/`db-list`/annotations are offline.
The `_OFFLINE` set in `x5ded/cli.py` must be updated **in the same
change** as each new subcommand — a new command that forgets its
classification either opens a port or skips a gate. `db-send` follows
the `import`/`restore-full` pattern: offline when `--dry-run`, or when
the gate flags are absent. Help text uses this repo's vocabulary
(`program`, `combination`, `x5/terms.TERMS`); the `db-` prefix itself
is family convention.

- `db-import FILE [FILE...]` — read via `x5.sysex.read_library`
  (`.syx`/`.sqs`), insert every program and combination record from
  every source bank. Flags: `--bank-index N` (select source bank), the
  duplicate policy flags above, `--dry-run` (list inserts/hits, insert
  nothing, create no store).
- `db-list` — list/search: `--search RE`, `--kind program|combination`,
  `--favs`, `--non-favs`, `--rating-at-least N`, `--rating-exactly N`,
  `--order id|name|rating|added`, `--inactive` (show discarded). Shows
  id, kind, display name, rating stars, fav, source, digest prefix.
- `db-fav ID` / `db-rate ID STARS` / `db-tag ID TAGS` / `db-note ID
  TEXT` — annotation commands; each validates the id first and exits
  with a named error.
- `db-capture [--bank A|C]` — read the named bank's records from the
  unit (`read_bank_dump`; both banks when the flag is omitted) and
  insert them with `source_kind="device"`, `source_label="device A"`.
  A failed bank read is named and the sweep continues with the other
  bank; exit 1 if any bank failed. Reads the favourites **once before
  the sweep** and passes each slot's `favourite/rating/tags/note` into
  the inserts; a `--demo` run without an explicit `--favorites` never
  opens the real store.
- `db-dedupe` — duplicate scan over stored content: `--report` (list
  only; a bare invocation is a report), `--discard-full` /
  `--discard-sound` (auto policy: every non-best row of a group is
  discarded with `merge_into=best.id`). Exit 0; nothing is deleted in
  report mode.
- `db-send` — send library records to the unit through the existing
  planner and writer: `--program ID=DST` and `--combination ID=DST`
  (repeatable), or `--append` with the selection filters
  (`--search/--kind/--favs/--rating-at-least/--rating-exactly`) to fill
  trailing free slots (`sysex.is_free_record` semantics, `--cut` to
  drop what does not fit). Builds a `sysex.SourceBank` from the
  selected rows in `id` order and reuses `importing.plan_selected` /
  `plan_append`; the write executor is the existing
  backup-bank-then-`write_*_record` path (`x5.writeflow`), not a second
  one. `--dry-run` prints the plan without a device; the write gate
  applies. An id excluded by the selection filters is a usage error.

**As adopted (syxdb-library).** The shared `db-*` machinery is
`vinsynlib.syxdb.add_cli`, `policy_of`, `selection_of` and
`apply_policy`; every x5ded spelling is preserved on top of it:
`--bank-index`/`--bank`, `--kind`, `--order`, `--inactive`,
`--program ID=DST`, `--combination ID=DST`, `--append`, `--cut`,
`--favorites`, `--allow-write`, `--yes`, and `db-dedupe`'s `--report`,
`--discard-full` and `--discard-sound`. The per-hit default is the loud
stderr warning then insert, not an interactive prompt, and
`--no-dupe-check` / `--discard-full` / `--discard-sound` keep their
meanings. `--db`, `--dry-run`, the policy trio and the selection flags
(`--search`, `--favs`/`--non-favs`, `--rating-at-least` /
`--rating-exactly`) are the library's shared options, so their help
wording is the family's. `db-capture` deliberately has no `--dry-run`
(it reads either way), and the id-only annotators deliberately have no
selection flags.

## TUI — `x5ded/library.py`, opened from the main app with `L`

A modal library browser (`ModalScreen` over the two-pane app; screens
never import the app; results come back through `push_screen`
callbacks, as everywhere). The app injects: `device`, `exchange`,
`_busy`/`_busy_gate`, `favorites`, `write_gate` (the app's own
`EditGate` object), the ui-state path, and the import hand-off. A
`DataTable` of active records: id, kind, display name (suffix rule
above), ★ rating (`vinsynlib.favorites.rating_cell`), ♥ favourite,
source, added date. A detail line shows the full record name, digests
and provenance; a separate status line — the two do not mirror each
other.

Keys (screen-local bindings; lowercase = safe, uppercase = feature, all
device writes gated; `KeyHints` legend updated and kept within
`KeyHints.MAX_LINES = 5` with `L` slotted in the family's gap order so
`tests/test_conformance.py` stays green):

- `f` toggle favourite; `*` set rating (the shared `ChoiceScreen`-style
  picker); `t` tags; `n` note.
- `/` search by name regex; `V` rating filter; `v` cycle views (all /
  favourites only / non-favourites only); sort cycle under `s`.
- `I` import from file into the library: file picker → duplicate-policy
  screen (bypass / auto-discard full / auto-discard full+fx / decide
  per hit) → per-hit confirm popups naming id, name, and tier;
  `q`/`esc` on a per-hit prompt stops the run and offers keep-or-revert
  of exactly the rows this run inserted.
- `c` capture from the unit into the library (same policy screen; read
  worker with the exchange lock and the busy discipline; the policy
  screen re-checks busyness when it closes — a device action may have
  started while the user was choosing).
- `D` dedupe scan: report groups; per-group confirm popups; discard
  keeps the best row and merges annotations.
- `i` send selection to the unit: the selected/filtered rows become a
  `sysex.SourceBank` and flow through the **existing** import screens
  and the existing `_prepare_import_plan` → `WriteConfirmScreen` →
  `_import_worker` path — gates, destination backup, read-back verify,
  undo and the imported-names update are exactly the import path's; no
  second writer.
- `l` preview now; `a` toggle auto-preview on cursor move (0.5 s
  debounce, off by default); `p` toggle auto-play (audition notes, off
  by default). Toggles persist via the ui-state store as
  `library.autopreview` / `library.autoplay` (explicit path, as the
  config tests demand). Preview is behind the `w` gate: refused with
  the normal refused-status styling when unarmed.
- `w` toggles the app's own `EditGate` from inside the modal (shared
  object; state persists after close).
- `E` erases the focused row after a danger confirmation, refused
  while an import/capture or dedupe chain is live.
- `esc`/`q` close, backing out search → rating filter → view one layer
  at a time first, refused while a chain is live.

Preview mechanics: main thread checks the gate and the chain, acquires
the exchange; a `@work(thread=True)` worker — **MIDI only** — sends the
edit-buffer load for the row's kind (Mode Change into the edit mode,
`0x40`/`0x49` dump, `DATA LOAD COMPLETED` expected), then the read-back
for the kind (combinations: `current_combination`; programs:
`current_program`, per decision 4), compares and names differing
offsets; then — only when auto-play is on — sends `audition_notes()`
while the unit is still in the edit mode (the buffer is what Program
Edit plays; the hardware pass confirms the order and records it); the
play mode is restored in the `finally`; results return via
`call_from_thread`; a stale token's report is dropped. Auto-preview
fires on row highlight with a 0.5 s debounce timer, skipped while
busy, gated off, while a chain is live, **or while a dialog is pushed
on top of the library** (`self.app.screen is not self`), and the fire
path re-checks all of it.

Bridge additions (`x5/bridge.py`) and their DemoDevice mirrors
(`x5ded/demo.py`):
`load_program_edit_buffer(record)` /
`load_combination_edit_buffer(record)` (mode change + dump +
`DATA_LOAD_COMPLETED`; the demo logs into `program_edits` /
`combination_edits` and stores nothing — its write methods stay
read-only), and `audition_notes()` (default phrase C3/C4/G4/C5,
velocity 100, short holds, `finally` sends all note-offs + CC 123; the
demo appends to an `audition_log` list so tests can assert "notes
fired" / "nothing fired"). The demo's `current_program` /
`current_combination` read-backs mirror what the real unit is assumed
to answer; where the demo implements no edit-buffer read at all, the
preview names that instead of inventing one.

## Safety invariants (not negotiable)

- Hardware in *tests* stays off-limits to subagents and `make check`
  (synthetic suite, DemoDevice and test fakes only; `make
  hardware-test` / `make hardware-write-test` are never run by a
  subagent).
- The **orchestrator** runs the hardware integration/regression
  verification itself, after the preview task (T13) and again as the
  final regression before the review phase:
  1. Full unit backup first, via the app's existing path (`B` or
     `x5cli backup-full --file FILE`), under `~/temp/x5ded-exports/`
     (the path the app's own `B` flow already uses) — never `/tmp`. A
     new file each time; never overwrite an existing
     backup. Record the exact path (and sha256) in the run log.
  2. Read verification without the write gate: `db-capture` (Banks A
     and C into a throwaway `--db`), `db-list` on the result. If a
     bulk dump draws its known intermittent `data format error`,
     record it and retry once by hand.
  3. Write verification with the gate (`--allow-write --yes`): one
     `db-send --program ID=DST` into a named spare Bank A slot and
     one `--combination ID=DST` into a named spare Bank C slot,
     read-back verified; preview/edit-buffer load for both kinds,
     with the read-back comparison recorded; audition notes fired
     once. **This pass records in `docs/RESOLUTION_NOTES.md` what the
     edit-mode read-back returns for programs, and whether the unit
     rewrites any bytes on edit-buffer load** (decision 4).
  4. Restore anything written that should not persist by sending the
     affected slot(s) back from the backup file
     (`x5cli restore-full` or the record-scoped restore path), and
     verify by read-back. Note the restore in the run log.
- Every hardware run honours: one session drives the unit, the `w`
  gate checked before anything is sent, Bank G never touched, and a
  failed read-back is named, never claimed as success.
- The `w` gate is checked on the main thread before a worker exists; a
  refused action sends no message at all.
- Every device store keeps the existing fence: destination backup →
  `write_program_record` / `write_combination_record` (which verify by
  read-back internally) → undo entry. Preview stores nothing and is
  still gated.
- No `@work` worker touches the library store, favourites, or the busy
  state; DB access happens on the main thread or via
  `call_from_thread` callbacks ("workers do MIDI and nothing else").
  Where an AST/local structural assertion pins this for the existing
  workers, the library module joins it in the same change that adds
  its workers.
- Cursor movement stays silent by default; auto-preview is opt-in
  (`tests/test_app.py::TestCursorIsSilent` stays green).
- `audition_notes` remains the only note-on emitter added by this
  feature; `select()` keeps its shape and the invariant test names the
  new method.
- Bank G is never written, sent, or captured; it has no dump request
  and this feature does not look for one.
- Unit-derived strings pass through `textual.markup.escape` before any
  markup-parsing widget; `DataTable` cells stay plain text.
- No Korg program/combination/drum names in code, docs, tests, example
  output or fixtures; invented names only (the demo's word pool; the
  catalog and live-names files stay gitignored and untouched).
- New `.py` files carry the full GPL header block; new `.md` files the
  short HTML-comment SPDX header.
- Windows portability: no POSIX-only assumptions, no zero-delay
  timers, path handling through `os.path`/`pathlib` as the existing
  code does (CI runs on all three platforms).

## Limits, recorded rather than hidden

- The library's device capture and send cover Banks A and C only. The
  unit's Multi setups are an edit buffer it does not store, and its
  global settings have no verified write path; neither fits the store.
- A combination row carries no link to the programs it references.
  Capturing Bank A and Bank C in one run stores both, but nothing
  joins a combination to the program rows it points at; the timbre
  references inside the record are the only link. A references view or
  a "send with its programs" flow is future work and would extend the
  schema, not migrate it.
- The fingerprint is the record, not the complete sound of a
  performance: nothing here hashes the unit's mode, channel or Multi
  state.
- Renaming changes `full_digest` but not `sound_digest` (the name is
  masked) — that is the point of the fingerprint; a
  name-insensitive-but-not-masked "same patch" notion is not
  implemented.
- The library is local; annotations do not travel in a `.syx`.

## Testing conventions

- One feature per `tests/test_*.py` file, narrative docstrings,
  invented names only; DB paths injected from tmp; the app built as
  `X5dedApp(...)` with the demo device and an injected store path, the
  way `tests/test_transfer_app.py` already builds it with its fake.
- Round-trip fingerprint tests are the duplicate checker's spine:
  flip the name → same `sound_digest`; flip only an FX-block byte →
  same `sound_digest`, different `fx_bytes`, tier **fx-only**; flip a
  sound byte → different `sound_digest`; a program and a combination
  never match.
- CLI tests call `cli._cmd_*(FakeDevice(), args)` directly with an
  injected `--db`, the way `tests/test_cli_import.py` does, or run
  offline with `device=None`; TUI tests drive `X5dedApp` with `app.run_test()` and
  `pilot.press(...)`, DemoDevice underneath. Screen identity asserted
  by `type(...).__name__`; patches applied through the importing
  module's binding.
- `--demo` stays read-only: the demo's write methods keep raising, and
  the demo capture path reads the demo device's invented banks
  without touching the real favourites store or `live-names.json`.

## Task cards

Each card is one subagent session. ALLOWED FILES are hard edges.

### T1 — library store (`x5/syxdb.py`)

- **Files:** `x5/syxdb.py`, `tests/test_syxdb.py`.
- **Do:** schema, `_LockedConnection`, version guard, `insert_record`
  (both kinds, size-validated), `get`/`list_records`/`search`/filters/
  order, annotation setters, soft/hard delete, `display_names`,
  `duplicate_groups`, data-dir default beside `favorites.db`.
- **Accept:** all API behaviours above; WAL; newer-schema refusal;
  thread-safety exercised by a concurrent-writer test; wrong-sized
  records refused with `ValueError`; derived names keep their
  centring (trailing-only strip).

### T2 — fingerprints

- **Files:** `x5/syxdb.py` (same module, fingerprint section),
  `tests/test_syxdb_fingerprint.py`.
- **Do:** derive the name mask (`m.NAME_LEN`, first bytes) and the FX
  mask (`effects.block_offset(kind)`, 29 bytes) with citations;
  `sound_digest`/`full_digest`/`fx_bytes`.
- **Accept:** round-trip tests (name flip → same digest; FX flip →
  same digest, different `fx_bytes`; sound flip → different digest;
  program vs combination never equal); mask documented; no hardcoded
  135/11/10 in the store.

### T3 — duplicate API

- **Files:** `x5/syxdb.py`, `tests/test_syxdb_duplicates.py`.
- **Do:** `find_matches` with tier classification (full / fx-only,
  `names_differ`), `discard(id, merge_into=...)` annotation merge,
  group scan over stored content with best-row selection.
- **Accept:** tier tests incl. name-differs-but-full case; merge keeps
  max rating / either favourite / fills empty tags+note / earliest
  `imported_at`; tags never concatenated; `--report`-shaped grouping.

### T4 — CLI `db-import` + `db-list` + annotations

- **Files:** `x5ded/cli.py`, `tests/test_cli_syxdb.py`.
- **Do:** the command groups with all flags above, duplicate policy
  handling (default = insert with loud warning lines; dry-run without
  creating a store), `--db` wiring, `_OFFLINE` classification, help
  text.
- **Accept:** synthetic-file import round-trips through the store;
  each policy flag behaves per the table; invalid regex refused;
  read-only commands need no gate and no device.

### T5 — CLI `db-dedupe`

- **Files:** `x5ded/cli.py`, `tests/test_cli_syxdb_dedupe.py`.
- **Do:** report mode; auto policies; bare mode = report.
- **Accept:** groups listed with tiers and the best row; discard
  merges annotations; nothing is deleted in report mode.

### T6 — CLI `db-capture`

- **Files:** `x5ded/cli.py`, `tests/test_cli_syxdb_capture.py`.
- **Do:** whole-bank reads via `read_bank_dump` (A and/or C, `--bank`),
  duplicate policy, one-time favourite-annotation copy (no real store
  without `--favorites` in demo), source metadata `device`.
- **Accept:** fake-device capture inserts 100 + 100 records; a
  captured record matches its own duplicate check; a failed bank read
  is named and the other bank still lands; exit 1 when any bank
  failed; Bank G is refused, never requested.

### T7 — CLI `db-send`

- **Files:** `x5ded/cli.py`, `tests/test_cli_syxdb_send.py`.
- **Do:** selection filters → `sysex.SourceBank` in `id` order →
  `plan_selected` / `plan_append`; the existing
  backup-then-`write_*_record` executor; write gate; `--dry-run`
  without a device; ids validated against the filters.
- **Accept:** fake sends land in the right slots with the existing
  read-back verify; refused without `--allow-write --yes`; a
  filtered-out id is a usage error; no second write executor.

### T8 — TUI library browser

- **Files:** `x5ded/library.py`, `x5ded/app.py` (only the `L` binding +
  open method + injection), `tests/test_library_ui.py`,
  `tests/test_conformance.py` (legend extras only if needed).
- **Do:** the browser screen with table, display names, detail +
  status lines, `f/*/t/n`, `/`, `V`, `v` (three-way), sort cycle,
  `w` gate toggle (shared `EditGate` object), `E` erase, `esc`
  back-out-then-close; duck-typed store coercion; store access on the
  main thread only.
- **Accept:** filters/search behave like the spec; annotations
  round-trip; the screen imports nothing from `app.py`; conformance
  tests stay green (`KeyHints.MAX_LINES = 5` respected).

### T9 — TUI file import into the library

- **Files:** `x5ded/library.py`, `tests/test_library_ui_import.py`.
- **Do:** `I`: picker → duplicate-policy screen (four-way) → inserts →
  per-hit confirm popup with tier text naming matched id/name;
  token-checked chain; stop → keep-or-revert via `inserted_ids`.
- **Accept:** each policy ends in the right row count; manual mode
  asks per hit and both answers work; a stopped run reverts exactly
  its own rows; file-derived metadata stored.

### T10 — TUI device capture

- **Files:** `x5ded/library.py`, `tests/test_library_ui_capture.py`.
- **Do:** `c`: policy screen → busy re-check → read worker (exchange +
  busy discipline, `call_from_thread`) → inserts with favourite
  annotations copied from the favourites store once.
- **Accept:** fake-device capture via TUI inserts both banks; worker
  touches no store directly; annotations copied once; skipped
  duplicates untouched.

### T11 — TUI dedupe

- **Files:** `x5ded/library.py`, `tests/test_library_ui_dedupe.py`.
- **Do:** `D`: scan → per-group report → confirm → discard/keep;
  report-only view when declined; token-checked chain.
- **Accept:** best row survives; annotations merged; counts add up.

### T12 — TUI library → unit

- **Files:** `x5ded/library.py`, `x5ded/app.py` (hand-off glue only),
  `tests/test_library_ui_send.py`.
- **Do:** `i` → build `sysex.SourceBank` from the filtered/selected
  rows → the existing `_prepare_import_plan` → `WriteConfirmScreen` →
  `_import_worker` path; real names reach the writer; undo entries
  recorded as the import path does.
- **Accept:** fake sends land and read-back verifies; gates and
  confirmations identical to file import; no second write executor.

### T13 — preview + audition

- **Files:** `x5/bridge.py`, `x5ded/demo.py`, `x5ded/library.py`,
  `x5ded/app.py` (gate/worker glue only, if needed),
  `tests/test_library_preview.py`, `tests/test_app.py` (invariant
  update only: audition notes allowed inside the named bridge method).
- **Do:** bridge edit-buffer loads for both kinds + `audition_notes`;
  DemoDevice mirrors with edit/audition logs; preview worker, `l`/`a`/
  `p` toggles persisted (`library.autopreview` / `library.autoplay`),
  gate checks, 0.5 s debounce, screen-stack guard, chain guard, token
  discipline; play mode restored in `finally`.
- **Accept:** preview sends an edit-buffer dump (log asserted), stores
  nothing, verify names differing offsets and never claims success
  over an untrusted read-back; audition notes only with `p` on;
  everything gated; cursor silent by default; a locked gate skips
  auto-preview quietly while `l` refuses loudly; the invariant test
  pins the new method by name.

### T14 — docs

- **Files:** `README.md`, `TODO.md` (only new entries),
  `docs/RESOLUTION_NOTES.md`, `docs/SYXDB_PROMPT.md` (run log), help
  strings touched by features.
- **Do:** document the library, every new key and flag, the duplicate
  semantics, the fingerprint definition, preview behaviour; record the
  mask derivation and the hardware-verification findings (the
  edit-mode read-back question and any byte rewrites).
- **Accept:** README names every new key/flag; conventions honoured.

### T15 — QA sweep

- **Files:** whatever the findings require (small fixes only).
- **Do:** full `make check`; demo smoke: import file → library, list,
  dedupe report, preview refused unarmed, db-send gated; invariant
  checklist of the safety section; fix small findings.
- **Accept:** green `make check`; baseline count not reduced.

## Definition of done

- [ ] All task cards accepted; suite at or above the recorded baseline.
- [ ] `make check` green (ruff, format, mypy, pytest, audits).
- [ ] Library: file import (syx/sqs), device capture (A + C), dedupe,
      favourites/rating/search/filter, device send through the
      existing planner and writer — CLI and TUI, both kinds.
- [ ] Duplicate checker: fingerprint ignores name + FX; tiers correct
      (full / fx-only); all four policies behave as specified;
      stored-content scan works.
- [ ] Identical names distinguished by id with render-time `#n` only;
      stored names keep their centring.
- [ ] Preview: edit-buffer load for both kinds, gated, acknowledged,
      compared with named offsets, auto-preview and auto-play opt-in
      toggles; no stored write; play mode restored.
- [ ] Every device store keeps destination backup + read-back verify;
      Bank G untouched.
- [ ] README documents every new key and flag.
- [ ] Hardware verification protocol run (orchestrator), findings in
      `docs/RESOLUTION_NOTES.md`.
