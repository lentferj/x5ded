<!--
SPDX-License-Identifier: GPL-2.0-or-later
SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
-->

# Sysex library — as adopted

The sysex library on `syxdb-library` is the shared `vinsynlib` library, bound
to x5ded's two record kinds. This note records what moved, what stayed, and the
small behaviour deltas the shared seams force. The plan and its history remain
in [SYXDB_PLAN.md](SYXDB_PLAN.md); the overnight run that made the cutover is
recorded in `vinsynlib/docs/OVERNIGHT-SYXDB-X5DED.md`.

## What moved

- **Store, schema, migration fence, digests, tiers, policy, CLI flags** —
  `vinsynlib.syxdb`. `x5/syxdb.py` is now a thin binding: it names the app
  (`x5ded`), the default path beside `favorites.db` (`sysex-library.db`), the
  two kinds, and the compatibility spellings the call sites still use. The
  module-level digest helpers keep their two-argument `(record, kind)` spelling
  by binding `X5Codec` inside the wrapper; `get()` returns `None` for a missing
  id, and `DuplicateGroup.with_tiers()` defaults to the bound codec.
- **Browser** — `vinsynlib.ui.library.LibraryScreen`, re-exported as
  `x5ded.library.LibraryScreen` and constructed by `x5ded/syxdbui.py`.
- **`.sqs` container** — `vinsynlib.sysex`. `x5/sysex.py` keeps the
  instrument-level message decoding and the public `Library`/`SourceBank`
  shapes, but container sniffing and slicing go through `is_sqs` and
  `read_sqs_bytes(...).banks`.

## What stays

- **`x5/codec.py`** — `X5Codec` owns the two kinds (`program`, 164 bytes;
  `combination`, 136 bytes), the name (decoded by `x5.messages.decode_name`,
  trailing spaces only, so leading centring is kept), the sound mask (the name
  region plus the 29-byte common effect block, derived from `x5.messages` and
  `x5.effects`), and `fx_bytes`. There is no remap tier: the FX block is the
  duplicate tier (`full` / `fx-only`), and `extra_digest` is empty.
- **`x5/syxdb.py`** — the bound app name, paths, and the compatibility
  spellings above.
- **`x5ded/syxdblib.py`** — the device adapters: capture, send, and preview.
- **`x5ded/syxdbui.py`** — screen construction, import staging, row notes, and
  the one app-owned settings object.

## Library version

The adoption ran against a git branch because the sysex-db modules were
unreleased. They ship in `vinsynlib` 0.6.0, so the dependency is an ordinary
version constraint again:

```toml
"vinsynlib>=0.6.0",
```

`.pre-commit-config.yaml` pins the mypy hook's isolated environment to
`vinsynlib==0.6.0`, the same release, so the hook resolves exactly what the
project requires instead of whatever a fresh resolver picks. Nothing here
needs a checkout of the library beside this project any more.

## Store migration

A local v1 `sysex-library.db` (the pre-adoption schema, without
`extra_digest`) opens and migrates in place through the library's open path.
Digests are not recomputed, both kinds survive, and annotations survive. The
fixture `tests/fixtures/legacy_v1_library.db` and its generator
`tools/dump_legacy_v1_fixture.py` document the pre-cutover store: the generator
was written before the cutover and the fixture is the pre-cutover store's own
output, so the migration is tested against a real v1 file rather than a
transcription.

## ui-state keys

The browser toggles keep their keys: `library.autopreview` and
`library.autoplay`. The config file is still the app's config
(`~/.config/x5ded/config.toml` on Linux), owned by `x5ded`; `x5/config.py`
exposes the one bound `settings()` object, and `build_library_screen` passes
that object and the app config path to the shared screen. No key migration was
needed.

## Flag spellings

Every `db-*` spelling is preserved. The shared machinery supplies `--db`, the
duplicate-policy trio, the selection filters, and `--dry-run` where a command
owns one; x5ded keeps its own spellings on top: `--bank-index`/`--bank`,
`--kind`, `--order`, `--inactive`, `--program ID=DST`,
`--combination ID=DST`, `--append`, `--cut`, `--favorites`,
`--allow-write`/`--yes`, and `db-dedupe`'s `--report`/`--discard-full`/
`--discard-sound`. The per-hit default is the loud stderr warning then insert,
not an interactive prompt.

## Accepted UX deltas

These are seam-forced deltas accepted by the adoption. Behaviour is preserved
unless stated; each is a mechanism or wording difference, not a silent
re-fitting of a library seam.

- **Three-way view cycle.** The view cycles all / favourites / non-favourites
  through the shared screen's view control.
- **`escape` backs out a layer at a time.** `escape` clears search, then the
  rating filter, then the view, then closes; `q` closes outright.
- **Policy labels/order.** The duplicate-policy screen uses the library's
  labels and order, with the per-hit choice first.
- **Table/detail columns.** The shared table carries `kind` and `slot` as
  built-in columns; the digest prefixes and provenance render through the
  `row_note` detail line rather than extra table columns.
- **Dedupe is two-press.** The first press reports groups; the second walks the
  discard confirmations.
- **Capture and preview are synchronous.** The shared screen has no worker; the
  device exchange is the one-session lock and the screen's re-entry/timer
  guards cover the debounce. A capture failure names slot 0 as the bank-level
  locator, because a whole-bank dump has no per-slot position.
- **Refused empty capture.** A sweep that returns no rows reports the
  adapter's failures in the refusal (the library's sentence, plus the named
  reason) rather than a bare "nothing to capture".
- **A MidiQuest-native `.sqs` is refused, not silently empty.** The library's
  container reader raises `SqsUnsupported` (a `ValueError`) for a banked
  container with no extractable SysEx, where the local `_sqs_slices` walk
  used to parse it into zero records and report "inserted 0". The CLI prints
  a clean `error:` line (the shared machinery catches `ValueError`) and the
  browser shows the refusal; a file the family cannot decode is now named
  instead of quietly importing nothing.
- **`a` toggle wording.** The `a` toggle does not name a locked gate at toggle
  time; a locked or missing gate previews nothing (library `c38f9e3`), and the
  explicit `l` refuses loudly while auto-preview stays quiet.
- **Audition follows a successful load.** The audition plays the loaded edit
  buffer, so it fires on a verified or mismatched read-back and never on a
  failed/refused preview; the read-back verdict is reported separately. A failed
  audition keeps the verdict and reports `played=False`.
- **Search/dedupe wording.** Search, filter, and dedupe messages use the shared
  screen's wording.
- **Program edit-mode read-back is byte-exact.** The unit returns the loaded
  program byte for byte in Program Edit mode; the read-back comparison is
  trusted for both kinds (hardware §15 in `docs/RESOLUTION_NOTES.md`).

## Local history

The pre-adoption local implementation remains in the `sysex-db` branch's
history (deleted after the merge, recoverable from the reflog). The shared
library code ships in `vinsynlib` 0.6.0.
