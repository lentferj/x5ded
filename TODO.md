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

## 3. The record interior is undecoded

**Status:** open. A feature, not a defect.

Only the 10-character name at the start of each record is read. The rest of
a program's 164 bytes and a combination's 136 are unmapped, because the
Owner's Manual to hand is a **scan with no text layer** and no OCR tool is
installed on this machine.

x5ded browses and does not edit, so it does not need them. Routes if that
changes: OCR the manual's data-format appendix; read Korg's published MIDI
implementation for the X5 family; or the `KorgEditors` binary in the owner's
folder, which must contain the layout.

## 4. Bank G cannot be read from the unit

**Status:** understood, not a defect.

The X5D offers no dump for Bank G — it is read-only General MIDI and its
names are the standard GM set. x5ded says so rather than timing out. A GM
name table could be shipped, since those names are the MMA's standard rather
than Korg's.

## 5. Mode and multi are untouched

**Status:** open. The route in is now known; the SysEx code is not.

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

**Status:** open, and not specific to this instrument.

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
