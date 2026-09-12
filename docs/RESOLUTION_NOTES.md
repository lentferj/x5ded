<!--
SPDX-License-Identifier: GPL-2.0-or-later
SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
-->

# Resolution notes

*How* things were worked out, and where every number came from. `TODO.md`
tracks what is still open.

---

## §1 — Sources, and which one wins

**1. The instrument.** Verified 2026-09-12. Outranks everything else.

**2. System Exclusive dumps the machine produced** — the owner's `.syx`
files. These carry the bulk format in full and were where it was derived.

**3. Korg's X5D/X5DR Owner's Manual.** A **scan with no text layer**, and no
OCR tool on this machine, so it could not be read. This is the reason the
format had to be derived rather than transcribed, and the reason the record
*interior* is still unknown.

**4. Published descriptions of the X5 family**, for the bank layout: Bank A
of 100, Bank G of 136 GM programs, 100 combinations, 16-part multi.

---

## §2 — The wire format

```
F0 42 3n 36 <function> [data ...] F7
```

`42h` Korg; `36h` the X5 family; and `3n` where the low nibble is the MIDI
channel — so the format and the channel share a byte. A caller passing "1"
meaning channel 1 gets `31`, which is channel **2**. `channel_byte()` takes
the 0-based channel only and refuses anything else rather than masking it.

Confirmed on hardware: the unit's identity reply gives channel 2, and every
request on `32` is answered while requests elsewhere are not.

---

## §3 — The packing, and the byte that broke it

Korg sends **eight bytes for every seven** of data: a high-bits byte, then
seven data bytes stripped of bit 7, where bit *k* of the high-bits byte
restores the top bit of the *k*-th byte after it.

And a bulk dump carries **one further byte before the packing begins**.

That byte cost the most time in this project, and the way it failed is worth
recording. Ignoring it does not raise; it shifts the whole stream by one and
takes a data byte for a high-bits byte roughly every eight. The first
program in the owner's dump is really called `Black Duck`; ignoring the
leading byte it decodes as `Black .u.k`. That reads as a character-encoding
problem, and several wrong turns were spent treating it as one:

* trying the high-bits byte at the *end* of each group;
* trying most-significant-bit-first ordering;
* stripping high bits entirely, which still left one bad character;
* searching for a different record stride, which found none.

What broke it open was **printing the raw body** rather than the decode.
`00 00 42 6c 61 63 6b 20 44 00 75 63 6b` reads `. . B l a c k ' ' D . u c k`
— the name is plainly there, with one byte interposed. Dropping the first
byte and starting the groups at the second decodes it exactly.

**The lesson, which is general**: when a decode is *nearly* right, stop
varying the algorithm and look at the bytes. Every variant tried above was a
guess about the transform; one look at the input settled it.

---

## §4 — The record sizes, derived then confirmed

After the leading byte, the All Program dump's packed body is 18743 bytes:
2342 whole groups of eight plus a seven-byte tail, so `2342 × 7 + 6 =
16400`. And `16400 = 100 × 164` exactly. The All Combination dump gives
`13600 = 100 × 136`, also exact. Decoding a name at offset 0 of each record
then yields 100 of 100 readable combination names and 94 of 100 programs.

**Then hardware confirmed it independently.** The single-program dump
request (`0x10`) returns function `0x40` with 188 payload bytes — and 188
bytes of this packing carry exactly 164. Two unrelated messages agreeing on
164 is the confirmation the arithmetic alone could not give.

`parse_bulk` refuses a dump that does not divide exactly into records,
because the size was derived rather than documented: a unit using another
would otherwise be sliced into plausible nonsense, names and all.

---

## §5 — Finding the unit, and the one number that cannot be guessed

An X5DR **answers a Universal Identity Request**, which is not a given for a
1994 instrument, and the reply carries Korg's manufacturer ID, the X5-family
model ID, and **the global channel the unit is set to**.

That last matters more than it sounds. Every System Exclusive request is
answered only on the unit's global channel, and a request on the wrong one
is met with silence — indistinguishable from a dead cable. Without the
identity reply, discovery would mean sweeping sixteen channels across every
port. With it, discovery ends knowing exactly what to address.

The unit this was written against is on a DIN cable behind a U2MIDI Pro
interface, whose name says nothing about Korg — so port-name hints only
order the search and never decide it.

---

## §6 — This machine answers back

Unlike the Roland and E-MU units the sibling projects talk to, an X5D
**replies to a request it cannot serve**: `data format error`, `data load
error`, `write error`.

That is worth a great deal. `bridge.request` raises `DeviceRefused` the
moment one arrives rather than waiting out the timeout, and the message says
the unit is connected and refused — which is a different problem from
silence and points somewhere different.

It also made the function codes findable. Probing request-range codes and
reading the replies mapped them without documentation: `0x10` returns a
single program dump, `0x0E`/`0x1C`/`0x1D` are recognised but want arguments,
and several codes are simply unimplemented (silence). Codes that could write
were excluded from the probe by hand; `0x1A` answered `write error` and was
not pursued.

---

## §7 — What is still unexplained

`0x1C` and `0x1D` with a type byte of `0x01` returned the two bulk dumps,
matching to the byte the sizes of dumps the machine had produced earlier,
and x5ded decoded 100 correct names from them. Minutes later the identical
requests answered `data format error`.

No cause has been established. Mode, recent traffic and timing are all
plausible and none has been ruled in — see TODO item 1. It is recorded here
rather than smoothed over because a user meeting it should know it is known,
and because the honest state of the feature is "works, sometimes, for
reasons not understood".


---

## 8. Why the bulk dumps refused, and how it was found

Recorded because the symptom pointed away from both causes.

The dumps were described as *sometimes* refusing. They were not intermittent
at all: on 2026-09-12 a bare program dump request was refused 12 times out of
12, regardless of the gap before it and of whether the input had been
drained. That is the first useful fact — "intermittent" was an artifact of
comparing runs that differed in a way nobody had noticed.

Sweeping the type byte then split the problem in two:

| request | byte | result |
|---|---|---|
| `0x1C` programs | `0x00` | silence |
| `0x1C` programs | `0x01` | dump, **only sometimes** |
| `0x1C` programs | `0x02`+ | data format error |
| `0x1D` combinations | `0x00` | dump, every time |
| `0x1D` combinations | `0x01` | data format error, every time |

So **the two requests do not take the same type byte**, and x5ded had been
sending `0x01` for both. Every combination dump had been refused since the
project began, and the note in `messages.py` claiming `0x01` was "the only
value that works" was drawn from testing programs only and generalised
without checking.

The program half took longer. A prelude of a mode request, or of a
current-program request, changed nothing: still refused 4 of 4 each. Going
back over the two runs that *had* worked, the only thing they shared was a
`0x1C 0x00` — the silent one — immediately before. Testing that directly, on
a fresh port each round: **5 of 5 refused with no prelude, 5 of 5 dumped
after `0x1C 0x00`, 5 of 5 dumped after two of them, and 5 of 5 refused again
with it removed.**

The lesson, which is the same one this project's sibling kwsed learned twice
in a day: a reading that produces a plausible result is not thereby right,
and the check is an independent one. Here the independent check was cheap and
nobody had run it, because the failure looked like flakiness and flakiness
invites waiting rather than testing.
