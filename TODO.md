<!--
SPDX-License-Identifier: GPL-2.0-or-later
SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
-->

# TODO

## Status, 2026-09-12 (first session)

A prototype exists and runs: protocol codec, bank table, bulk-dump parser,
transport, demo device, CLI, Textual browser, 64 tests, and a catalog of 200
names built from the owner's dumps. Discovery and the read path work against
a real X5DR.

## Status, 2026-10-05

**There is a System Exclusive specification for this instrument.** It is in
the X5/X5D Owner's Manual PDF, Appendix, "MIDI Data Format", printed pages
171–184 — including a complete function code list. Everything below that said
the codes were undocumented was inferred from Korg's *online* manual, which
omits exactly those pages.

It was found by reading the page **images** of a manual everybody had assumed
was unreadable because it has no text layer. It has no text layer. That was
never the same as "there is nothing there".

Both Multi dump requests are now known, documented and verified against a real
X5DR: `06 00` returns the 0x55 dump and `33 00` returns the 0x68 expansion
dump. See docs/RESOLUTION_NOTES.md §11.

### Stale claims corrected, 2026-10-29

- **The catalog tool exists.** `tools/extract_catalog.py` is a real tool that
  reads the user's own `.syx` dumps. Any older note saying it "is not written"
  is stale.
- **`.sqs` is a shared gap, not this project's.** The MidiQuest format is
  still unread, but decoding it would serve several siblings; it is item 9
  below, not x5ded-specific work.

---

## 1. The bulk dumps sometimes refuse — SOLVED 2026-09-12

**Status:** resolved against the hardware. It was two separate bugs wearing
one symptom.

**The type byte is not the same for both requests.** Programs want `0x01`;
combinations want `0x00`. x5ded sent `0x01` for both, so every combination
dump was refused and it looked like the machine was moody.

**The program dump needs a priming request.** A bare `0x1C 0x01` on a freshly
opened port is answered "data format error" every time. Send `0x1C 0x00`
first — which draws no reply at all — and the next `0x1C 0x01` dumps Bank A.
Measured: 5 of 5 refused without it, 5 of 5 dumped with it, and refusing
again the moment it was left out. What the unit thinks it is doing is not
established; the rule is recorded because it reproduces, not because it is
understood.

Both banks now read 5 of 5 through `read_bank_names`. See
docs/RESOLUTION_NOTES.md §8.

---

## 2. The type byte's meaning is unknown

**Status:** open, low value.

`0x01` works on both bulk requests. `0x00` draws silence; `0x02` and up draw
format errors. There is nothing to infer a meaning from, and `0x01` is what
x5ded sends.

## 3. The record interior is mapped for the verified fields

**Status:** partially solved.

The program map (`x5/param_change.py`) covers parameter numbers 0–162 and the
combination map (`x5/combination_change.py`) covers 153 probed numbers. The
names, offsets and value laws are manual guidance plus hardware probes; the
remaining shared-byte, multi-byte and effect fields stay read-only. Multi
parameter numbers 0–127 are mapped read-only in
`docs/MULTI_PARAMETER_NUMBERS.md`.

Unresolved: exact bit layouts for the remaining shared bytes, the 14-bit
M.D.SOUND LSB at program parameter 91, and the effect parameters that are
still marked likely/unreadable.

## 4. Bank G cannot be read from the unit

**Status:** understood, not a defect.

The X5D offers no dump for Bank G — it is read-only General MIDI and its
names are the standard GM set. x5ded says so rather than timing out. A GM
name table could be shipped, since those names are the MMA's standard rather
than Korg's.

## 5. Mode and multi are untouched — MOSTLY SOLVED 2026-10-05

**Status: the Multi dump is now reachable. The mode set is confirmed. What
remains is the interior of both multi messages.**

### 5.0 What changed

**There was a specification and this project could not see it.** The X5/X5D
Owner's Manual PDF carries an Appendix, "MIDI Data Format", on printed pages
171–184, with a complete SysEx function code list. The text below claimed
there was no function code table; that claim was drawn from Korg's online
edition, which omits precisely those pages.

Both Multi dump requests are documented there and both work:

```sh
F0 42 3n 36 06 00 F7   ->  0x55  Multi Setup Data Dump       41 bytes whole
F0 42 3n 36 33 00 F7   ->  0x68  Multi Setup Data(exp) Dump  244 bytes whole
```

Verified on the owner's X5DR, 2026-10-05. The `0x68` runs through
`parse_multi()` unchanged, and its 238 payload bytes are exactly the manual's
NOTE 7 — an independently computed size agreeing with a dump derived from a
front-panel capture.

`X5Bridge.multi_setup()` asks for it. The browser does not use it: a multi
setup is a routing table for sixteen channels, not a sound.

The `Mode` numbering this file called "transcribed and never exercised" is
confirmed by the manual's NOTE 11 — `0` COMBINATION, `1` EDIT COMBI, `2`
PROGRAM, `3` EDIT PROG, `4` MULTI, `5` GLOBAL — including the GLOBAL mode
that `Mode` never had.

**Also named, and one of them matters:** the three "unseen" codes of §10.1 are
0x41 PARAMETER CHANGE, 0x49 COMBINATION PARAMETER DUMP and 0x55 MULTI SETUP
DATA DUMP. And `0x1A`, which answered "write error" during the original probe
and was backed away from, is **COMBINATION WRITE REQUEST** — a documented
write. Refusing to send it was correct.

Full working-out, including the sizes that cross-check: §11.

### 5.1 `multi_dump_request()` no longer raises — CLOSED 2026-10-05

The mypy `attr-defined` suppression for `x5.messages` is **removed**. The
function called `Function.MULTI_DUMP_REQUEST`, which did not exist, and
pointing it at the 0x68 dump code "would be a guess" — which is why it was
left broken on purpose for three months. The documented code is 0x33.

### 5.2 What is still open

- **The 0x55 interior.** 29 Korg bytes, retrieved and laid out, not named.
  Needs the manual's TABLE 3.
- **The 0x68 interior.** Sixteen twelve-byte part records decoded
  structurally, not by field. Needs TABLE 4.
- **"Multi Setup Data (exp)" as a *second* message.** §10.3 could not explain
  the 0x55 arriving before the 0x68. It is simply the other half of the pair,
  and both are now requestable separately, so the question is moot.

Neither table is hard, only unread: the manual is images, and reading it is
the same job as §11, done with care rather than with a pattern.

---

## 5a. Superseded: the original item 5

**Kept for the record.** This is what was believed until 2026-10-05, and the
reasoning was sound given what was known.

**Status: superseded by §5.0 above.** Retained unedited, because the shape of
the mistake is the useful part.

**There is no System Exclusive specification for this instrument.** The
X5DR Owner's Manual has a MIDI Implementation Chart (p180-181) and then the
index -- no function code table, no message formats. Korg's own download is
the same 207-page scan. The codes this project uses were derived from dumps
and from what the unit answers, and there is nothing to check them against.

> **Wrong, and instructively so.** The chart this note read as an index was
> the *edge* of the Appendix. Pages 171–184 are "MIDI Data Format", and
> printed page 171 is a function code list covering every request and dump
> on the machine. The file is 209 pages, not 207, and it has no text layer --
> which is why the pages were never read. "No text layer" is not "no
> content".

**There is no System Exclusive specification for this instrument.** The
X5DR Owner's Manual has a MIDI Implementation Chart (p180-181) and then the
index -- no function code table, no message formats. Korg's own download is
the same 207-page scan. The codes this project uses were derived from dumps
and from what the unit answers, and there is nothing to check them against.

**So do not guess at a Multi request code.** The sibling kwsed inferred one
from a pattern that fitted four of five known pairs, probed it, and got
silence; the documented answer turned out to bear no relation to the
pattern at all.

**The route that needs no guessing** is the instrument's own dump page,
documented at manual p154:

> 4A MIDI DUMP, Dump Data = MULTI, cursor to OK?, press the up button.

Sizes from that page, which also confirm what this project already reads:
Program 18.7 KB (the 18750-byte dump), Combination 15.5 KB (15550), Global
39 bytes, Drum kit 1.0 KB, **Multi 0.3 KB**, All 35.5 KB.

Note the manual's warning: a Multi dump sends **two** messages, the multi
data and then "Multi Setup Data (exp)", and both are needed to set up Multi
mode. A decoder that reads only the first will be missing the per-track
setup.

**Blocked on:** a front-panel dump to decode. Three hundred bytes is small
enough to work out by hand once it is in a file.

**The dump is captured** (2026-10-02). `tools/capture_syx.py` recorded it from
the unit's own dump page — `4A MIDI DUMP`, `Dump Data = MULTI`, cursor to
`OK?`, press up — and `docs/RESOLUTION_NOTES.md` §10 has the working out. The
message is 244 bytes whole, unpacks to 208 with **no leading byte**, and
decomposes into **sixteen part records of twelve bytes plus one trailing byte
per part**. Each record carries its own part number in its last byte, which is
what settles the record size: 208 is also 16 x 13, and only the twelve-byte
reading numbers the parts.

`parse_multi()` decodes it and refuses a dump that fails either the size or the
numbering check.

**What remains open:** what the columns mean, and the second message the manual
warns about — "Multi Setup Data (exp)" — which did not arrive. The interior
needs the manual, which is still a scan nobody can read.

Also captured, and recorded in §10.1: **three function codes this project had
never seen** (`0x41`, `0x49`, `0x55`), and **mode-change messages arriving from
the unit for the first time**, carrying `04` (MULTI) and `05` (GLOBAL), which
corroborates the documented numbering of a code that until now had never been
observed on the wire.

The same session would also settle §5.1 below and the `0x10` contradiction in
`docs/RESOLUTION_NOTES.md` §9.3 — both turn on what the unit is showing, which
is the one thing a protocol conversation cannot tell us.

### 5.1 (superseded) `multi_dump_request()` called a code that did not exist

Found by mypy when the check pipeline was added, 2026-10-02. `messages.py`
line 498 reads

```python
def multi_dump_request(channel: int = 0) -> bytes:
    return frame(Function.MULTI_DUMP_REQUEST, channel=channel)
```

and **`Function.MULTI_DUMP_REQUEST` is not defined**. The only Multi constant
in `Function` is `MULTI_DUMP = 0x68`, which is the dump the unit *sends*, not
a request. Calling the function raises `AttributeError` before a single byte
goes on the wire.

**Nothing calls it, which is why this has never fired.** It is exported in
`__all__` and has no in-repo caller; `vulture` at `--min-confidence 80` does
not report unused functions (that is 60% confidence), so it is not flagged as
dead either.

**Not fixed, deliberately.** Changing `MULTI_DUMP_REQUEST` to `MULTI_DUMP`
would make it *work*, and would be a guess: 0x68 is the dump code, and item 5
records exactly why a guessed request code must not be sent at a 1994
instrument. The honest states are "raise, because we do not know the request
code" and "return a guess", and the first is the one this project has chosen
throughout. Deleting the function is the other option, and is the one worth
taking if Multi never gets implemented -- it can be reconstructed from this
note.

Until then the mypy error is suppressed by `disable_error_code =
["attr-defined"]` for `x5.messages` in `pyproject.toml`, with this note as the
reason. **Do not read that suppression as the code being correct.**

> **Closed 2026-10-05.** The suppression is removed and the function works.
> It now sends `F0 42 3n 36 33 00 F7`, and the unit answers with the 0x68
> expansion dump — see §5.0. Note what the deliberation above got right: it
> refused to guess, and the guessed value that would have "made it work"
> (0x68, the *dump* code) is not the answer either. The right code was 0x33,
> which no amount of pattern-fitting over the known pairs would have produced.
> Refusing to guess cost three months and cost nothing else.


## 6. `SEND_GAP` is a guess

**Status:** open, blocked on wanting to measure it.

Korg documents no inter-message timing. The value is the sibling projects'
conservative default.

Worth noting what the sibling kwsed found while sending a bank to the
Wavestation: the gap between *messages* was never the problem; the rate
within one large message was, and rtmidi dropped bytes without saying so.
If x5ded ever sends a bulk dump rather than only reading them, measure the
rate before trusting the gap.

## 7. The other files in the owner's folder are unread

**Status:** open.

`~/Dokumente/SYNTHS/X5DR` also holds `.sqs` sequence files, a `JAYB.X5`
in SE05 editor format, and `KorgEditors-WINEVDM.exe`. Only the `.syx` dumps
and the readme have been used. The editor binary is the obvious source for
the record interior (item 3).

---


## 8. Two external code reviews, checked — 2026-09-20

Two independent full-repo reviews were run against master `c3a478e`:
**Nemotron 3 Ultra (free)** (read-only) and **GLM-5.3-Flash** (which
executed the code). Every finding has since been reproduced or refuted
here; the verdict on each says which. GLM's own note that it had
downgraded two of Nemotron's is itself checked below and stands.

Most are fixed. **Four do not hold as stated**, and one of those is a case
where the code was already right.

### 8.1 Fixed

**The all-favourites view acted on the wrong bank** — GLM 9.1.1, the worst
of the two lists. `action_toggle_favorite` and `_favourite_under_cursor`
read `self._current_bank`; `_fill` has always read `entry.bank_id`. In the
all-favourites view the rows come from every bank while the bank pane sits
on one, so `f` on a Bank C row created a favourite in Bank A and left C's
alone, and `t` and `n` annotated the wrong slot. Reproduced headlessly
exactly as reported, then fixed and pinned.

**The `_busy` guard was set on the wrong thread** — GLM 9.1.3. A
`@work(thread=True)` method returns at once, so a worker that sets the flag
sets it after its caller has returned; two quick presses both passed the
check. `_select_worker` never set it at all. Now set in the `action_*`
entry point, on the main thread, and cleared in the worker's `finally`.
There is a structural test that no worker sets it.

**This is in all four sibling projects.** rxved had eight workers doing it,
p2ked two; kwsed already set it in the action. All fixed the same way.

**The demo could not answer `status` or `current`** — GLM 9.1.2, extending
Nemotron 8.1.4/8.3.6. `DemoDevice` had neither `identify` nor
`current_program`, so `x5cli --demo status` and `--demo current` raised
`AttributeError` past `main()`'s handler, and `i` in the TUI reported it as
a device error. Both stubbed, returning the shapes the real bridge does.

**One quote in a port name poisoned the config permanently** — GLM 9.2.1.
Verified: the file becomes invalid TOML, `_read` reports "unreadable",
`_update` then refuses to overwrite it -- the right refusal -- and so it
never heals. **x5ded escaped nothing at all; rxved and p2ked did not
either; only kwsed escaped, and only `\` and `"`.** All four now share a
`_toml_string` that handles the backslash escapes and control characters,
and all four round-trip a name containing a quote, a tab and a backslash.

**A malformed catalog row or a junk favourites file crashed startup** —
GLM 9.2.2. Both verified. The convention here is "degrade, don't crash":
a missing catalog is normal and the program runs on numbers alone. Now a
bad row is skipped with a note to stderr and the good rows survive; the
favourites store exits with `error: ...` like every other startup failure.
**rxved had no catalog guard either, and kwsed discarded the whole catalog
for one bad row**; both now skip per row. The store is guarded in all four.

**`open()` leaked both clients, and autodetect leaked its timeout** —
GLM 9.2.3. If the second `open_port` raises, the first client is open and
nothing closes it: now a `try/except` closes both and re-raises. And
autodetect returned its bridge with the *probe* timeout still set, so every
later request that did not name its own ran at 0.5 s instead of 2.0 s.
**None of the four reset it.** All do now, and the probe value is a named
constant, `PROBE_TIMEOUT`.

**`read_syx_file` did not close its file** — GLM 9.3.1, Nemotron 8.3.2 on
the same function for a different reason. Fixed here, in kwsed's `dumps`,
in rxved's `check_editor_map` and in p2ked's import tool.

**`Favorites.search` treated `%` and `_` as wildcards** — GLM 9.3.2. A
search for `%` matched every favourite, silently, as a result that looks
like a hit. Escaped, with `LIKE ... ESCAPE`, in all four.

**`identify`'s timeout** — Nemotron 8.2.2, restated. It was not hardcoded;
it was a parameter with a 0.5 s default, which is right for sweeping twenty
ports and wrong for a deliberate "who is there". `identify` now defaults to
the session timeout and `autodetect` passes `PROBE_TIMEOUT` explicitly.

### 8.2 Does not hold

**`unpack7` accepts non-7-bit payload bytes** — GLM 9.3.3, **half right**.
It already validated the seven data bytes of each group. It did *not*
validate the high-bits byte, which is the one that decides their top bits
-- so the gap was real but narrower than stated, and reachable only through
`read_syx_file`, since a byte above 0x7F cannot appear inside a live SysEx
message. Now checked, with the message the data bytes already had.

**`parse_program_dump` silently truncates** — GLM 9.3.3, **rejected**.
Measured: 164 bytes pack to 188 and unpack back to exactly 164. The slice
is a no-op on a well-formed dump, not data loss.

**`_LockedConnection.execute` lacks exception safety** — Nemotron 8.1.1,
**rejected**, and GLM was right to downgrade it. Each writer commits
explicitly and a raised `execute` starts no transaction, so there is
nothing to roll back; the lock is released by `with` either way. No
reproducible failure was described and none was found.

**The `toggle()` race** — Nemotron 8.1.2, **rejected**, as GLM said. Only
the main thread touches `Favorites`, and `_LockedConnection` serialises
statements regardless. Worth remembering if that ever stops being true.

**`catalog.disagreement()` should look up writability itself** —
Nemotron 8.2.3. **It has no caller in x5ded at all** -- nor in rxved or
kwsed; only p2ked calls it, in five places, all correct. Making `catalog`
import `banks` to drop a parameter would add coupling to fix a problem that
has not occurred in the one project that uses it. Left alone deliberately.

### 8.3 Open, and why

**`SEND_GAP` is a guess** — Nemotron 8.2.1. Still item 6 below. Making it
configurable would let a user tune a number nobody has measured; measuring
it is the fix.

**`_fill` rebuilds the whole table** — Nemotron 8.2.4. Real, and worth
doing, but partial updates would have to keep the favourite marker, the
disagreement marker and the cursor in step by hand -- which is where the
9.1.1 class of bug comes from. Not while there is a cheaper correctness
backlog.

**`action_select` does not verify the bank on the unit** — Nemotron 8.2.5.
The status line already says "if the unit is already on Bank Y" because
this cannot be known without asking. Reading back after every select would
cost a round trip on the one action that must stay immediate. The honest
sentence is the better answer.

**No static type checking; suite not parallelised** — Nemotron 8.3.1,
8.3.5, 8.3.10 and the p2ked equivalents. Neither tool is installed and no
sibling configures either; they belong in all four projects or none.

**The 9.3.5 batch** — `Function.NAMES` omitting request codes (so a timeout
prints a bare `0x1c`), `catalog.search` sorting `A, C, G` while the app
orders `A, G, C`, `--demo` ignoring `--midi-channel`, `install_clean_exit`
only on the hardware path, `load_device_id`/`save_device_id` having no
caller. All small, all real. The device-ID one is the same gap p2ked had
(its item 27) and is worth the same fix: remember what worked.

**Nemotron 8.3.3 / 8.3.9** — a `SearchResult` dataclass, and documenting
that `_clean_tags` keeps the first casing. Both fine; neither is a defect.

### 8.4 What the two reviews were worth

Nemotron read the code and produced a broad list, most of it style, with
two "critical" items that turned out not to be defects. GLM executed the
code and every proven defect in either list is in its section -- including
the one that put user data in the wrong slot, which reading alone did not
catch. That difference is the useful thing to remember about both.

Neither found the bug that matters most in the sibling kwsed (wave
sequences quoting other wave sequences, item 8 there), which was found by
counting what the *data* does rather than reading what the code says.

## 9. The MidiQuest `.sqs` format is unread — shared across the projects

**Status:** open — a shared family gap, not x5ded-specific work.

The owner's instrument folders hold `.sqs` files alongside the `.syx`
dumps. They are **MidiQuest's** own bank format, not the instrument's: an
IFF-style chunked file with `LIST`, `FORM`, `BANK`, `CHNL`, `SHDR`,
`FILE`, `TRAN`, `RECV`, `XTRA`, `MPIN`, `MPOT`, `BODY`, `AUDI`,
`BDEF` and `TDEF` chunks, sizes big-endian, and contents that are not
simply the raw SysEx.

The same format turns up for **every** instrument in the collection, so
decoding it once would serve rxved, kwsed, p2ked, x5ded and nanosyned
alike. Worth doing as shared work rather than five times over.

**Blocked on:** nothing but the decoding. Nothing here depends on it.

---

## Delta closure, 2026-10-29

The `delta-closure` branch closed: version gate at vinsynlib 0.4.2,
config_dir, catalog keys, livenames, build_of, ui.report, ui.work, spec,
render, scan, rating filter and setter, the read-only hardware suite, CI,
screenshots, and the README/docs pass.

The hardware suite ran against the attached X5DR: 7 passed, 1 skipped. The
skip is the current-program dump, which the unit refuses with `data load
error` in its current mode; the 164-byte record is covered by the Bank A
bulk test instead. No writes were sent.

Deliberately out of scope at the time: the P3 write path and `.sqs` import.
The `.sqs` data is available in the owner's folder if that shared gap is ever
taken up.

## Write path, 2026-10-30

The `write-path` branch adds the P3 fence:

- `EditGate`, `--allow-write`, `w`; confirmation, backup-before-write,
  read-back verification and the family's undo log (`z`/`Z`).
- Whole-record program/combination rename (`E`, `x5cli rename`), with the
  matching Mode Change (Program Edit / Combination Edit) and a return to the
  play mode.
- Bank/slot backup (`b`, `x5cli backup`) and `x5cli restore`.
- Opt-in write probe: `make hardware-write-test` renames and edits A99, edits
  C99 and restores; it passed on the attached X5DR, including the undo path.
- Bank G is refused before any send. Multi setups are not stored by the X5DR.

## Parameter verification, 2026-10-31

The `param-verify` branch mapped the program parameter numbers with a safe
`0x41` edit-buffer probe:

- 163 parameters (0–162) map to record offsets; 152 are editable, 11 are
  read-only (8 shared-byte fields, 1 fourteen-bit LSB, and 2 multi-byte), and
  163 is refused with `data format error`.
- 155 and 156 are multi-byte and not editable yet; 24 is a 14-bit pair at
  offsets 12/13.
- The program map is `x5/param_change.py`; the combination map is
  `x5/combination_change.py`. The verified number reference is
  `docs/PARAMETER_NUMBERS.md`, and the manual table transcription is
  `docs/PARAMETER_TABLES.md`.
- `x5cli params`/`set` and the TUI `P` editor use the map through the
  existing backup/confirm/read-back/undo fence.
- `make hardware-write-test` covers a rename, undo, a byte parameter and a
  bitfield on Bank A, and a combination parameter on C99, each restored in
  `finally`.

Still open:

- Combination parameters: 86 editable, 57 shared-byte read-only, 10
  multi-byte. The shared-byte bit layouts need the same probe pass as the
  program ones.
- Multi: parameter numbers 0–127 are hardware-mapped in
  `docs/MULTI_PARAMETER_NUMBERS.md`; the live part editor is in
  `x5/multi_change.py`. 128–143 are aliases, 144–162 did not change, and 163
  was refused. The X5DR does not store Multi setups.
- Effect parameters: the verified program/combination rows are in
  `x5/effects.py` and `docs/EFFECTS.md`; type changes and unreadable rows
  remain read-only.
- `.sqs` import: still a shared family gap.

## Sysex library — open after the `sysex-db` branch, 2026-11-28

The library itself is shipped (file import, device capture, dedupe,
favourites/rating/search/filter, edit-buffer preview and audition, and sends
through the existing writer — CLI and TUI, both record kinds). What remains is
deliberately out of v1:

- **Combination ↔ program reference links.** A combination row stores the
  timbre program references inside its record and nothing joins it to the
  program rows it points at, even when both banks were captured in one sweep.
  A references view, or a "send this combination with its programs" flow,
  would extend the schema — not migrate it. The fingerprint grouping by
  `(kind, sound_digest)` already keeps the two kinds apart in the meantime.
- **Multi and global records do not fit the store.** Multi is an edit buffer
  the unit does not store, and global settings have no verified write path;
  neither is a stored, writable 164/136-byte record, so the library captures
  and sends only Banks A and C. Drum kits are likewise not admitted without a
  verified write path.
- **The fingerprint is the record, not a whole performance.** Nothing here
  hashes the unit's mode, channel or Multi state, and there is no
  name-insensitive-but-not-masked "same patch" notion beyond the two tiers
  (a rename changes only the raw digest, by design).
- **Annotations are local.** They are not serialized into `.syx` files, so
  they do not travel with a library row that is sent to the unit or exported
  elsewhere.
- **SEND_GAP is still a guess** (item 6 above); the preview's audition phrase
  uses it between notes just as the rest of the bridge does.
