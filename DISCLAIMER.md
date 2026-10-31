<!--
SPDX-License-Identifier: GPL-2.0-or-later
SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
-->

# Disclaimer

## Some of this is verified against hardware. Some is not.

**Read which is which before trusting a byte.**

Verified on **2026-09-12** against a real X5DR (global channel 3, reached
over a DIN cable behind a U2MIDI Pro interface):

- **Discovery.** The unit answers a Universal Identity Request — not a given
  for a 1994 instrument — and the reply carries Korg's manufacturer ID, the
  X5-family model ID `36h`, and **the global channel the unit is set to**.
  That last is the one number that cannot be guessed: every System Exclusive
  request is answered only on it.
- **The frame layout** `F0 42 3n 36 <function> … F7`, and that the channel
  shares a byte with the format nibble.
- **The 8-to-7 packing**, and the leading byte that precedes it in a bulk
  dump.
- **The record sizes.** A single-program dump (`0x10` → `0x40`) came back as
  188 payload bytes, which unpack to exactly 164 — the same number the All
  Program dump's size gives by division. Two unrelated messages agreeing on
  164 is the confirmation.
- **Both bulk dumps.** `0x1C` and `0x1D`, each with a type byte, returned an
  All Program dump of 18744 payload bytes and an All Combination dump of
  15544 — matching, to the byte, dump files the machine had produced
  earlier — and x5ded decoded 100 correct names out of them.

**Not verified, and the first one is a real gap:**

- **Why the bulk dumps sometimes refuse.** The same `0x1C`/`0x1D` request
  that dumps happily will, at other times, answer `data format error`. The
  cause is not identified — mode, recent traffic and timing are all
  candidates and none has been ruled in. See TODO.md item 1. This is the
  thing most likely to make x5ded look broken.
- **The meaning of the bulk requests' type byte.** `0x01` works; `0x00`
  draws silence and `0x02` upward draw format errors. That is the whole of
  what is known.
- **The meaning of the leading byte** before the packed data. Zero in every
  dump seen.
- **Everything inside a record past the name.** The parameter layout is not
  read in code.
- **The mode numbering** in `messages.Mode`, transcribed and never exercised.
- **`SEND_GAP`**, a guess inherited from the sibling projects.

Corrected 2026-10-05. Three of these were consequences of one mistaken
belief — that this instrument has **no** System Exclusive specification. It
does. The X5/X5D Owner's Manual carries an Appendix, "MIDI Data Format", on
printed pages 171–184, with a complete function code list, the byte layout of
every request and dump, and the parameter tables. It has no text layer, and
Korg's online edition omits exactly those pages, which is why it went unread
for a year. What changed:

- **Both Multi dump requests are known, and work.** `06 00` returns the `0x55`
  Multi Setup Data dump; `33 00` returns the `0x68` expansion dump. Verified
  against a real X5DR, 2026-10-05.
- **The leading byte is documented** as part of each dump's format, and the
  `0x68` dump is given as 238 packed bytes — exactly what x5ded had already
  measured from a front-panel capture.
- **The mode numbering** is confirmed by the manual's NOTE 11, including the
  GLOBAL mode `messages.Mode` was missing.
- **`0x1A`, which answered "write error" during the first probe, is
  COMBINATION WRITE REQUEST** — a documented write. Backing away from it was
  right, and now for a known reason.

Still unverified: the **record interiors** (the manual's TABLE 1–9 are images
nobody has read into code), and the `0x1C`/`0x1D` type byte.

### Why the test suite is not the evidence

x5ded has a passing suite and a demo device. The demo was written from the
same reading as the code it answers, so for anything in the unverified list
their agreement proves only internal consistency. The sibling rxved shipped
a device-ID conversion that was wrong for every value it was ever given,
with a green suite, until somebody plugged in a synthesizer.

What the tests do establish: the packing round-trips, the leading byte is
handled, ranges are enforced, Bank G's two numbers stay apart, and the
cursor never sends MIDI.

## What x5ded does to the instrument

**It writes only when the gate is armed.** The gate is locked by default;
`--allow-write` starts it armed and `w` toggles it. The shipped write path can
rename a program or combination, edit a verified program or combination
parameter, and restore a backup. Every write is backed up and read back. The TUI shows a
confirmation screen and records the change for undo. The CLI's `--allow-write`
flag is the confirmation, and the CLI does not keep an in-memory undo log; its
recovery path is `x5cli restore` from the backup it made.
It never writes Bank G (ROM). Program and combination parameter offsets are
verified; the FX editor covers the verified effect rows, and the Multi
editor covers the verified part fields and writes only the live edit buffer
(not stored). Effect-type changes are not exposed.

`messages.mode_change` is part of the write fence now: a program write enters
Program Edit, a combination write enters Combination Edit, and the play mode
is restored afterwards. That is a mode change, not a data write.

It plays the instrument in one place, and that place says so: `Enter` in the
TUI and `x5cli select` send a Program Change.

**Reading names makes no sound.** A bulk dump is a single System Exclusive
message and selects nothing.

**One thing to know about `select`:** the X5D's banks are *not* reached by
Bank Select. The bank is chosen on the unit, and a freshly powered X5D sits
in Bank G whatever a sequencer sends. x5ded therefore sends a program change
and says which bank it assumed, rather than sending a bank select that would
do nothing and reporting success.

## AI assistance and human authorship

x5ded was created by its **human author, Jan Lentfer
(<jan.lentfer@web.de>)**, working with Anthropic's **Claude**, following the
pattern of the author's sibling **rxved**, **p2ked**, **eosed**, **s3ked**,
**k2kremote** and **mpc2emu** projects.

**The ideas and the direction are human**, as were the sources: the X5DR
Owner's Manual, the instrument itself, and the System Exclusive dumps that
made the format legible.

**Claude assisted with the execution:** deriving the packing and record
layout from those dumps, transcribing the frame format and bank table,
writing the transport, the demo device, the CLI, the Textual browser, the
tests and this documentation.

## No warranty

This program is distributed in the hope that it will be useful, but WITHOUT
ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or
FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for
more details.
