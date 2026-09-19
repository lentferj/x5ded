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
