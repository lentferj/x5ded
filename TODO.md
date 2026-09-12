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

## 1. The bulk dumps sometimes refuse

**Status:** open. **The thing most likely to make x5ded look broken.**

`0x1C` and `0x1D` with the type byte `0x01` returned an All Program dump and
an All Combination dump from the unit, of exactly the expected sizes. Minutes
later the identical requests answered `data format error`.

Candidates, none ruled in or out:

- **Mode.** The unit may only dump programs in Program mode, combinations in
  Combination mode. Testable by watching the front panel while requesting.
- **Recent traffic.** The probing that preceded the successful dumps
  included `0x1A`, which answered `write error`, and `0x10`. Something may
  leave the unit in a state where it will dump.
- **Timing.** The successful dumps arrived late enough to be attributed to
  the *next* probe, so the machine may simply be slow to start and x5ded's
  `DUMP_TIMEOUT` may be masking a cadence requirement.

Resolve before trusting `r` in the browser. Until then the error path is
correct — the unit's refusal is reported as a refusal, which is different
from silence.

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

**Status:** open.

`messages.Mode` is transcribed and never exercised; nothing reads the
unit's current mode, and the 16-part multi setup (`0x68`, seen in the
owner's dumps at 244 bytes) is not parsed. A multi/channel screen like the
siblings' would want both.

Note the mode matters for the same reason it does on the sibling synths: it
decides what a Program Change does. In Combination mode one selects a
combination, not a program.

## 6. `SEND_GAP` is a guess

**Status:** open, blocked on wanting to measure it.

Korg documents no inter-message timing. The value is the sibling projects'
conservative default.

## 7. The other files in the owner's folder are unread

**Status:** open.

`~/Dokumente/SYNTHS/X5DR` also holds `.sqs` sequence files, a `JAYB.X5`
in SE05 editor format, and `KorgEditors-WINEVDM.exe`. Only the `.syx` dumps
and the readme have been used. The editor binary is the obvious source for
the record interior (item 3).
