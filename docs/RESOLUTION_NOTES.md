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

---

## 9. Re-verification on hardware — 2026-10-02

The read path was exercised again against the same X5DR, reached this time on
`U2MIDI Pro ... 56:0` (it was on a different index in September; the README's
port name is stale). Identity reply: Korg `0x42`, X5 family `0x36`, member
`0x14`, **global channel 3** — the same number as before, which is a useful
thing to have confirmed twice.

### 9.1 The read path still works

Both bulk dumps came back and decoded to 100 non-blank names each: 100 program
names and 100 combination names, every record parsing at its derived size. The
priming rule from §8 holds unchanged — `0x1C 0x01` on its own draws
`data format error`, and with `0x1C 0x00` in front of it dumps Bank A.

### 9.2 The manual's dump sizes are confirmed against the machine

§4 worked the record sizes out from dumps the unit had produced. Manual p154
independently states the same two dumps in bytes, and that had been taken on
trust from a scan nobody could read. **It is right.** Measured today, counting
the whole message including header and terminator:

| dump | documented at p154 | measured |
|---|---|---|
| Program | 18750 | **18750** |
| Combination | 15550 | **15550** |

Two more numbers now agree from two independent directions, which is the same
kind of confirmation §4 used for 164. Note that these are *whole message*
sizes; §4's "18743-byte packed body" is the same dump measured from a
different starting point (after the leading byte), and the two are consistent.

### 9.3 `0x10` now refuses — a contradiction worth keeping

The single-program dump (`0x10`, answered with function `0x40`) is recorded in
§1 and in the source as "the most dependable request on this machine: it
answered every time it was tried". **Today it does not answer at all.** Sent
six times, one second apart, it returns `0x24 data load error` every time —
consistent, not intermittent, and a refusal rather than silence, so the unit is
present, listening, and saying no.

The likeliest cause is on the front panel rather than on the wire, and the
project already documents it: a freshly powered X5D sits in **Bank G**, which
is read-only General MIDI. A dump request for a ROM program has nothing to
return, and `data load error` is a more specific refusal than
`data format error` would be. The unit had just been switched on for this
session, which fits.

**Not established.** The test is one front-panel action: select a Bank A
program, then send `0x10` again. Until somebody does that, the honest state is
"the September result no longer reproduces, and here is a hypothesis that fits
the documented power-on behaviour". What is *not* to be done is to quietly
rewrite the note that says it always answered — the contradiction is the
finding.

### 9.4 A receive-only capture tool

`tools/capture_syx.py` exists for the one dump that cannot be asked for. TODO
item 5 records that the Multi request code is unknown; the instrument's own
dump page will send one anyway, and it leaves the MIDI OUT like any other
dump. The tool opens an **input port only** and sends nothing, so there is no
path by which running it could write to the unit or make a sound. Everything
that arrives is written in order, so the second message the manual warns about
— "Multi Setup Data (exp)" — is kept rather than dropped.

It was validated against a dump requested the ordinary way, and the file it
wrote is byte-for-byte the size §9.2 gives.

### 9.5 A third dump, and a bug of the §8 kind

`global_dump_request` had been in the code since the first commit and had
never worked. Probing it today, read-only, with the type byte varied:

| request | result |
|---|---|
| `0x0E` bare | data format error |
| `0x0E 0x00` | **global dump (`0x51`), 33 payload bytes** |
| `0x0E 0x01` | data format error |
| `0x0E 0x02` | data format error |

So the request **requires** a type byte, and `global_dump_request` was not
sending one. That is precisely the shape of the bug §8 documents for the
combination request: a request that takes an argument, sent without it, which
refuses every time and reads as "the machine is moody". Fixed, with a test,
and confirmed against the unit — three attempts, three global dumps.

**The size is the manual's size.** The whole message is **39 bytes**, exactly
what p154 states for Global. That is the third documented figure confirmed
against the machine today, alongside Program (18750) and Combination (15550),
and it is the first time this project has had the unit's global settings at
all.

### 9.6 What the global dump holds, and what is still open

The payload is 33 bytes. **The interior is not decoded, and whether the leading
byte is present is genuinely open.** The bulk dumps carry it and the
single-program dump does not, so precedent points both ways. It makes no
difference to the length — 33 bytes unpacks to 28 either way, which is exactly
why one sample cannot settle it:

```
leading byte, then packed:  00 00 00 00 00 00 00 00 00 00 00 CC 00 00 00 00 00 00 CC 02 02 0A 00 00 00 00 00 00
no leading byte, packed:    00 00 00 00 00 00 00 10 00 00 00 00 4C 00 10 00 00 00 00 4C 02 00 8A 00 00 00 00 00
```

One observation, offered as a lead and not as a conclusion: the unit's global
channel is 2 zero-based, and the global settings are where one would expect to
find it. One reading has a single `0x02`; the other has two adjacent ones.
**That is a coincidence worth one experiment, not an identification.**

The experiment is a controlled change rather than more staring at the bytes:
set the unit's global channel to something else on the front panel, read the
global dump again, and see which reading moves. One of them will move
something that behaves like a field; the other will move something obviously
wrong. Until that is done the layout is undecoded, and this section is the
whole of what is known about it.

---

## 10. The Multi dump, captured — 2026-10-02

§9.4 built a receive-only capture tool for exactly this, and it worked: the
unit sent `0x68` from its own dump page and the tool caught it along with 28
other messages. **TODO item 5's blocker is gone.**

### 10.1 What arrived

29 messages in one capture, most of them the unit narrating the operator:

| what | count | note |
|---|---|---|
| mode change (`0x4E`) | 12 | payload `[04 00]` and `[05 00]` |
| `0x41` | 8 | 4 payload bytes; leading byte cycles `00`, `01`, `02` |
| multi dump (`0x68`) | **1** | 238 payload bytes |
| global dump (`0x51`) | 1 | 33 payload bytes |
| `0x49` | 1 | 156 payload bytes |
| `0x55` | 1 | 35 payload bytes |
| non-SysEx | 2 | 3 bytes each; ignored |

Three of these are codes this project has never seen: **`0x41`**, **`0x49`**
and **`0x55`**. They are recorded as observations and nothing more.

The **mode change** is the notable one. `mode_change()` is an encoder with no
caller, and §1 has no record of one ever appearing on the wire — the code was
transcribed from documentation and never seen arrive. Here the unit emits them
as the operator navigates, carrying `04` (`Mode.MULTI`) and `05`
(`Mode.GLOBAL`), which is independent corroboration of the documented
numbering.

### 10.2 The layout, and why 13 was the wrong answer

The dump's packed payload is **238 bytes**. It has **no leading byte** — a
byte spent that way would leave 207, which is not sixteen of anything plus
sixteen. Unpacked it is **208 bytes**, and

```
208 = 16 x 12 + 16
```

sixteen part records of twelve bytes, then one further byte per part.

**That division is not sufficient, and it nearly was not found.** 208 is also
**16 x 13** exactly, so thirteen is the obvious alternative and would have
fitted just as neatly. Arithmetic cannot choose between them.

The original derivation used the ascending `00 01 02 ... 0F` run at column
11 as evidence for a 12-byte record. That was later corrected: byte 11 is the
MIDI channel/switch byte, not a part number; see §12.2. The 12-byte record
size is confirmed by TABLE 4, and the parts are ordered by position.

Fifteen of the sixteen records were
otherwise byte-identical. Two signals corroborate each other on the one part
that differs: **part 10** is the only record that differs in three columns
(`80 1F A0` where the rest have `00 0F 22`), *and* it is the only one whose
tail byte is `00` where the rest are `02`. Two independent oddities pointing at
the same part is not a coincidence; something about that part is genuinely
different, most likely a different patch selected. **What** is not established.

`parse_multi()` in `x5/dumps.py` enforces both checks and refuses a dump that
fails either, on the same reasoning as `parse_bulk`: a reading that merely
decodes is not evidence that it is right.

### 10.3 Still missing

The manual warns a Multi dump is **two** messages — the multi data, then
"Multi Setup Data (exp)". **Only the first arrived.** The sixteen trailing
bytes may be its beginning, or it may be a separate message the operator
cancelled by moving to Global; `0x55` (35 payload bytes) went out immediately
before the dump and is an unexplained candidate, but the ordering argues
against it and no guess is recorded as fact.

On size: the message is **244 bytes** whole against a documented "0.3 KB".
Adding a second message of the `0x55` size (41 bytes) gives 285, which rounds
to 0.3 KB where 244 alone rounds to 0.2. **Suggestive, not conclusive** — but
it points the same way as §9.5, where the manual was right.

The interior is undecoded. The manual would answer it and the manual is still a
scan nobody can read.

---

## §11 — The Multi dump was documented all along — 2026-10-05

**§1 called the Owner's Manual the only source, and said it has no function
code table. That was wrong, and it was wrong in a way worth recording
carefully: the table exists, and the reason nobody found it is that Korg's
*online* manual omits exactly the pages that contain it.**

### 11.1 Where it is

The X5/X5D Owner's Manual PDF — the one at `korg.com/us/support/download`,
209 pages — carries an Appendix headed **"MIDI Data Format"** spanning printed
pages **171–184**. It is a scan with no text layer, same as the copy this
project had been reading. It was never missing; §1's "no function code table"
was an inference from the online edition and from not having turned to the
page images.

Printed pages that matter:

| page | what is on it |
|---|---|
| 171 | **2-5 System Exclusive Messages — Function Code List.** Every code, hex, with the modes in which each is answered |
| 171–172 | 3. MIDI Exclusive Format, items (1)–(21): every request and every dump, byte by byte |
| 173 | Notes 1–12: the 8-to-7 packing, and the dump sizes |
| 174+ | TABLE 1–9: the parameter layouts |

The forum thread that led here (`musiker-board.de`, "Midi Kanäle per SysEx
ein- oder ausschalten", 2016) says the same thing in passing: *"In der
Online-Version des X5D-Manuals fehlen die Seiten über das SysEx-Format."*
The online edition is missing them. That is the whole reason this project
believed for a year that no specification existed.

### 11.2 The Multi request codes

Two, and both were missing from `Function`:

```
(6) MULTI SETUP DATA DUMP REQUEST          (17) MULTI SETUP DATA DUMP
    06 00 F7                                   55 00 dd ... F7

(7) MULTI SETUP DATA(expansion) DUMP REQUEST  (18) MULTI SETUP DATA(exp) DUMP
    33 00 F7                                      68 dd ... F7
```

`multi_dump_request()` had been calling a `MULTI_DUMP_REQUEST` constant that
did not exist, and TODO item 5.1 recorded that fixing it by pointing at the
0x68 *dump* code "would be a guess". That judgement was right and it is now
unnecessary: the answer is **0x33**, which is neither 0x68 nor anything the
pattern-fitting in kwsed would have produced.

### 11.3 Verified against the real X5DR, 2026-10-05

Sent on the global channel the unit reported, dump requests only — nothing
from the write set (11H, 1AH, 41H, 53H, 4EH) was touched:

| sent | received |
|---|---|
| `F0 42 32 36 06 00 F7` | **0x55** Multi Setup Data Dump — 41 bytes whole, 35 payload |
| `F0 42 32 36 06 01 F7` | 0x26 data format error |
| `F0 42 32 36 33 00 F7` | **0x68** Multi Setup Data(exp) Dump — 244 bytes whole, **238 payload** |
| `F0 42 32 36 33 01 F7` | 0x26 data format error |
| `F0 42 32 36 10 F7` | 0x40 program dump — 188 payload (control) |

Two independent confirmations fall out of this:

- **238 payload bytes is exactly the manual's NOTE 7** —
  `208Bytes = 7x29+5 → 8x29+(1+5) = 238Bytes`. And 238 is what §10 already
  measured on the front-panel capture (244 whole, less the six framing
  bytes). A dump derived from one capture and a size computed from a
  different document agree to the byte.
- **The 0x68 comes back through `parse_multi()` unchanged**: sixteen parts of
  twelve bytes, a sixteen-byte tail, parts numbered 0–15. The layout §10
  derived from a front-panel capture is the layout the request returns.

### 11.4 The `00` argument, and why it is not the 0x1C/0x1D argument

TODO item 2 recorded that for the two bulk requests "01 works; 00 draws
silence and 02 upward draw format errors". The manual prints `00` as the
argument for `1C`, `1D`, `06` and `33` alike.

For the two Multi requests the manual is **right**: `00` dumps and `01` is
refused. So the type byte is per-message, and the discrepancy is specific to
the program and combination bulk requests rather than a misreading of the
chart. Nothing about 0x1C/0x1D changes; what changes is that we now know the
chart agrees with the unit on everything checked so far except that one byte.

### 11.5 §10.3's missing second message was 0x55 all along

§10.3 could not account for the `0x55` message — 35 payload bytes — that
arrived immediately before the `0x68` in the front-panel capture, and called
it "an unexplained candidate". It is now identified: **`0x55` is the Multi
Setup Data Dump, its own documented message**, the other half of the pair the
manual warns arrives together. §10.3's arithmetic (244 + 41 = 285 bytes,
which rounds to the documented "0.3 KB" where 244 alone rounds to 0.2) was
right and is now explained rather than merely suggestive.

Requesting 0x55 returns those 29 Korg bytes directly:

```
55: 01 13 64 64 64 64 44 44 3f 12 00 1f 3c 3e 00 ff
    fd 00 00 63 0a 03 00 1a 00 04 04 00 00
```

Unpacked to 29 bytes, which is the manual's NOTE 6 exactly. **Undecoded** —
that needs TABLE 3, which is still an image nobody has read into code.

### 11.6 The three "unseen" codes are named

§10.1 recorded three function codes appearing that this project had never met.
All three are in the manual's chart:

| code | the manual's name |
|---|---|
| 0x41 | PARAMETER CHANGE |
| 0x49 | COMBINATION PARAMETER DUMP |
| 0x55 | MULTI SETUP DATA DUMP |

And one more, which matters more than the other three put together:

| code | the manual's name |
|---|---|
| **0x1A** | **COMBINATION WRITE REQUEST** |

§6 recorded that `0x1A` answered `write error` during the first probe and was
backed away from as "close enough". It was not an unrecognised code that
happened to be refused — it is a documented **write**, and the unit refusing
it was the protocol working. The instinct to exclude anything that could
write is what kept this project from sending a combination write at a 1994
instrument, and the manual confirms the exclusion was the right call.

### 11.7 What this does not settle

- **The record interiors.** TABLE 1–9 are the manual's parameter layouts and
  are still unread images. §11.5's 29 bytes are laid out but not named.
- **The write set.** 0x11, 0x1A, 0x41, 0x53 and 0x4E are now *named*, and
  x5ded still sends none of them. Knowing a code is not a reason to send it.
- **The record interior of 0x55** needs TABLE 3, and `parse_multi()`'s 0x68
  interior needs TABLE 4. Both are the same kind of image as TABLE 1.
- **`0x0F` ALL DATA DUMP REQUEST** is documented and would return global,
  drums, both bulk banks *and* both multi messages in one go — 35311 bytes,
  11.3 sec per the manual. Not sent. A single request that returns the
  instrument's entire memory is the last thing to try on someone's hardware,
  and 35 kB is also a good way to find out whether the interface can carry a
  message that long at all.

---

## §12 — The markdown manual, cross-checked against both PDFs — 2026-10-06

The owner supplied three copies of the Owner's Manual: the original scan
(`X5DR_OM_E1.pdf`, 207 pp, PDFium), a re-rendered `X5DR_OM_E1_GLM.pdf`
(207 pp, ReportLab), and a markdown transcription `X5DR_OM_E1.md`. The
markdown is what makes §11's Appendix readable without OCR, so it was
cross-checked page by page against both PDFs rather than trusted.

**Method.** `pdftotext` returns nothing for either PDF — both are images.
Pages were rendered with `pdftoppm` at 200 dpi and read directly, which is
the OCR step; no local tesseract exists on this host. The markdown's
`## Page N` markers are the *original PDF's* page numbers, which is what
makes the two addressable against each other.

| original PDF page | markdown | what is on it | agrees |
|---|---|---|---|
| 177 | Page 177 | Function Code List — all 24 codes | yes, all three |
| 178 | Page 178 | items (10)–(22), incl. (17) and (18) | yes |
| 180 | Page 180 | TABLE 1–6, incl. TABLE 3 and TABLE 4 | yes |

The Function Code List matches across all three sources, code for code and
mode-column for mode-column. The GLM PDF is the weaker copy — its page 177
is double-printed and partly illegible — but it agrees where it is legible,
and the original scan is clean throughout. **The markdown is reliable for
the SysEx section.** Its errors are confined to the prose and to the
three-column table layouts, where GLM's reading order scrambles the cells;
the numbers survive.

### 12.1 TABLE 3 and TABLE 4, which §11 could not read

Both are on original PDF page 180 and both are now legible.

**TABLE 3 — MULTI SETUP DATA, 29 bytes** (the `0x55` dump). One block,
`EFFECT PARAMETERS`, bytes `00`–`28`. That is the whole of it: the 29 bytes
are the Multi-mode effect settings, and there is nothing else in the message.

**TABLE 4 — MULTI SETUP DATA (Expanded), 208 bytes** (the `0x68` dump):

```
bytes  00–11   TRACK 1 PARAMETERS
bytes  12–191  TRACK 2–16 PARAMETERS   "SAME AS TRACK 1(00~11) x 15"
byte  192      PITCH BEND RANGE        F4~0C : -12~12
bytes 193–207  "SAME AS TRACK 1(192) x 15"
```

`12 + 15*12 + 1 + 15 = 208`, which is the size NOTE 7 gives and the size
§10 measured. The layout is now fully determined, field by field.

### 12.2 A bug this exposed in `parse_multi()` — fixed 2026-11-01

`parse_multi()` previously validated its record size by requiring byte 11 of
each twelve-byte record to be `0,1,2,…,15` in order, and called that byte
"its own part number". **TABLE 4 says byte 11 is not a part number:**

```
11  MIDI CHANNEL    bit0~3 : 1~16
    TRACK SW        bit4   =0:ON, =1:OFF
```

The low nibble is the track's MIDI receive channel and bit 4 is its on/off
switch. On a factory-default unit — track *n* on channel *n* — that nibble
reads `00,01,…,0F`, which is exactly the ascending sequence the old check
demanded. The check passed on a default unit and was wrong: assigning track
5 to channel 3 made byte 11 `02` and the records "numbered themselves"
`0,1,2,4,3,…`, causing `parse_multi()` to refuse a perfectly good dump.

**New behavior (fixed 2026-11-01):** The record size of 12 is confirmed by
the manual and stays. Parts are ordered by position (as elsewhere in this
project); there is no part-index validation. Byte 11 is treated as the MIDI
channel/switch byte only: bits 0-3 are MIDI channel (0-15 = 1-16), bit 4 is
TRACK SW (0=ON,1=OFF). Bits 5-7 must be clear; if set,
`parse_multi()` raises `m.ProtocolError`. `MULTI_INDEX_OFFSET` is replaced by
`MULTI_CHANNEL_OFFSET = 11`.

Two smaller things fall out of the same table:

- **The tail is the pitch-bend ranges**, one per track, `F4~0C : -12~12`.
  `MULTI_TAIL = 16` was derived as "whatever is left over"; it is a real
  field with a real range.
- **MIDI CHANNEL is documented as `1~16`** while the unit holds `00`–`0F`.
  Either the stored value is channel-minus-one or the manual describes the
  display. Not settled here.

### 12.3 What is now decodable

Between TABLE 3, TABLE 4 and the Notes, every field of both Multi messages
has a name and a range. The `0x68` dump yields, per track: program number,
output level, transpose, detune, pan, two effect-send levels, key and
velocity windows, control filter, MIDI channel and track switch — plus a
pitch-bend range. That is the whole of Multi mode, read-only, in one silent
message.

Still open, and now a reading job rather than a guessing job: TABLE 1
(program parameters, 164 bytes) and TABLE 2 (combination parameters, 136
bytes) are on the same page and would name every field of the two bulk dumps
x5ded already decodes by name only.

## §13 — The sysex library's hardware verification — 2026-11-28

The orchestrator-only pass the sysex-db plan requires. One session drove
the unit; the full backup was taken first and the unit was verified back
into its pre-test state at the end.

**The backup, and the reads.** `x5cli backup-full` wrote
`~/temp/x5ded-exports/syxdb-pretest-full-20261128-030026.syx`
(34,624 bytes; 100 programs, 100 combinations, the Multi 0x68 body, the
Multi 0x55 setup and the 0x51 global record; sha256 `07b58107…c0a69`).
`x5cli db-capture` then read both banks into a throwaway library:
200 records, exit 0, 4,950 duplicate warnings — mostly the combination
bank's many `Init Combi` slots, which the fingerprint correctly groups
as one sound. `db-list`'s search, filters and orders work on the real
data, and `db-dedupe --report` independently agrees with the import-time
warnings.

**The gated writes.** One combination (row 101, the unit's own C000)
into C99 — a free `Init Combi` slot — and one program (row 100,
`SlowVoices`, the unit's A099) into A99, both with `--allow-write --yes`.
Each send took its own destination backup
(`~/temp/x5ded-backups/<timestamp>/`) and was verified by the fence's
whole-bank read-back.

**The edit-buffer load is byte-exact — both kinds.** The plan's
decision 4 asked what the edit-mode read-back returns and whether the
unit rewrites any bytes on load. Measured: after
`load_program_edit_buffer` the `0x10` request (current program dump)
returns **the edit buffer, 164/164 bytes identical** to the loaded
record, its own name included — so the program preview's read-back is
trustworthy after all, not merely a comparison of uncertain provenance.
The combination path was already settled (`0x19` reads the combination
edit buffer) and confirmed **136/136 identical**. **The unit rewrites
nothing on edit-buffer load**, for either kind; the preview's exact
comparison is measured, not assumed.

**The audition.** One `audition_notes` phrase (C3/C4/G4/C5) played and
released, note-offs and CC 123 in the `finally`.

**The restore.** A99 and C99 were sent back from the backup
(as one-record `.syx` files through the library's own db-import +
db-send path, so the restore exercised the feature it verified) and
read back by the fence. A final whole-bank re-read of both banks was
**byte-identical to the pre-test backup** — the unit is in its pre-test
state.

## §14 — The sysex library: how the store and its rules were worked out — 2026-11-28

Everything below is the design record, kept separate from §13's measurement.
Where a number appears it is one the code derives from the module that owns
it; the hardware results are in §13 and are not repeated here.

### 14.1 One store, both record kinds

The question was whether to add a second database beside `favorites.db` and
what shape it should have. The answer followed the family's existing store:
one SQLite file, `sysex-library.db`, in the same per-platform data directory
as `favorites.db`, with a `--db PATH` override at every call site and `:memory:`
for tests. One connection per store, `check_same_thread=False`, guarded by the
same `RLock`/`_LockedConnection` pattern the favourites store uses; WAL mode;
a schema version in `PRAGMA user_version` that refuses a *newer* database
rather than guessing at its columns. A `transaction()` context manager keeps
multi-row operations (discard with annotation merge) atomic.

The `records` table carries the raw `BLOB`, the derived name and its folded
key, both fingerprints, source metadata (`syx`/`sqs`/`device`, path, slot,
label), imported timestamp, the four annotation columns, and an `active` flag
for soft hiding. The decision that mattered was the `kind` column: the two
sibling adoptions each shipped one kind and reserved the column for later, but
the instrument has **two** stored, writable record kinds, so both went in from
day one and are validated by their exact sizes (164 and 136 bytes; anything
else is a `ValueError`). A program and a combination never share a duplicate
group. Later kinds — the non-sound ones, if a verified write path ever exists
for them — are a new `kind` value plus at most nullable columns, so no schema
migration is needed; they simply leave the name and digest columns empty.

The library was kept strictly local: it is a store of records and of the
user's own annotations, nothing about a bank's mode or channel, and annotations
never travel in a transfer file.

### 14.2 The fingerprint mask, derived rather than written down

The duplicate checker needed a notion of "same sound" that survives a rename
and survives an FX-only edit, because the instrument carries its effects
*inside* each record. That is the sibling Alesis project's second tier: here
it exists from the start.

The mask is taken from the modules that own each region, not from literals
in the store:

- the **name** is the first `m.NAME_LEN` (10) bytes of either record — the same
  span `dumps.program_name` reads and the layout puts the name first for both
  kinds. Clearing it makes a rename the same sound.
- the **effect block** is the common 29-byte block in `docs/EFFECTS.md` (the
  manual's printed page 181, "11 EFFECT PARAMETER"), placed by
  `effects.block_offset(kind)` — 135 in a program, 11 in a combination — with
  width `effects.EFFECT_BLOCK_SIZE`. Clearing it makes an FX-only edit the same
  sound.

`sound_digest` is SHA-256 over the record with those two half-open ranges
zeroed; `full_digest` hashes the raw record, so a rename changes only the
latter; `fx_bytes` returns just the effect block for the tier comparison. The
offsets live in `x5.effects`, the name length in `x5.messages`, and the block
width beside the effect layout — the store repeats none of them, so a
corrected layout moves the mask with it. The mask is pinned by round-trip
tests that flip the name, flip only an FX byte, flip a sound byte, and walk
every byte of the masked regions; a program and a combination are asserted
never to match.

Two wrong turns were worth avoiding here. Writing `135`, `11`, `10` and `29`
into the checker would make a layout correction silently wrong. And deriving
the stored name with `.strip()` instead of the decoder's trailing-only
`.rstrip()` would silently rewrite the instrument's leading centring — the
name in the store is taken once from `m.decode_name(record[:m.NAME_LEN])` and
never mutated afterwards. Only the display adds a `#n` suffix, and only when
two visible rows share a name (ranked by id); the real name is what reaches
the unit.

### 14.3 Two tiers, and why two kinds

With the sound digest equal, the effect block decides the tier: equal FX is
`full` ("100% duplicate (sound and FX identical)"), different FX is
`fx-only` ("same sound, FX settings differ"), and the report adds "names
differ" when the two names disagree but everything else matched. A
combination's timbre program references are part of the sound and are *not*
masked: a combination pointing elsewhere is a different combination.

The grouping key is `(kind, sound_digest)`, which is why the two kinds were
both admitted up front — a program and a combination of the same digest are
not duplicates, and the kind is the first component of the key. Within a group
the best row is chosen by a deterministic total order: highest rating, then
favourited, then earliest `imported_at`, then lowest id. Discarding the others
merges their annotations into the survivor — `rating = max`, favourite if
either is set, tags and note filled from the discarded row only where the
survivor has none (lists are **never** concatenated), earliest `imported_at`
kept. Erasing a row that is itself the survivor of a merge is unchanged
beyond the delete; the survivor's identity, not its annotation values, is what
moves.

Four policies were adopted as one mutually exclusive CLI group and a four-way
browser choice: bypass, auto-discard full, auto-discard full+FX, and decide
per hit (the default) — with a per-hit warning in the CLI naming the matched
row id, name and tier, and a confirm popup in the browser. A stopped browser
chain offers keep-or-revert of exactly the ids that chain inserted.

### 14.4 Preview: message 1 inside the existing fence

The write sequence is two messages: a parameter dump loads the edit buffer and
a write request stores it, each preceded by a Mode Change into the matching
edit mode. Preview is message 1 only — the `0x40`/`0x49` dump in Program Edit /
Combination Edit mode, with the write request left off — so it stores nothing.
It is acknowledged: the unit answers `DATA LOAD COMPLETED` or refuses with
`DATA LOAD ERROR`, so "the unit took the bytes" is a reply, not an assumption.

The fence was reused rather than rebuilt. The gate is checked on the main
thread before a worker exists; the exchange lock and busy discipline are the
import path's; the play mode is restored in the `finally` the way the write
path restores it; the read-back uses the same bridge reads the write verifier
uses. `i` (send) goes through the existing planner, `WriteConfirmScreen` and
worker, so there is no second writer and no second undo log. Preview and
auto-preview refuse while an import, capture or dedupe chain is live; the
browser modal binds the app's single `EditGate` **object**, not a copy of its
state, so arming with `w` inside it persists after it closes. Auto-preview
fires on highlight through a non-zero 0.5 s debounce, re-checks the gate, the
chain and that `self.app.screen is self` when the timer fires, and skips
quietly when locked while the explicit `l` refuses loudly. Only the named
audition method emits note-ons; the demo logs the edits and the audition
phrase instead of storing or sounding, and the cursor stays silent by default.

### 14.5 The read-back: unestablished, then measured

The one genuine unknown was the **program** edit-buffer read. The combination
side was settled — `0x19` reads the combination edit buffer, which
`bridge.current_combination` already did — but `0x10` reads "the program the
unit is on", and what it returns while Program Edit mode is in force had never
been measured. The honest implementation therefore compared the program
preview against `current_program()` only when the reply was a 164-byte record,
reported any differing offsets by name, and never claimed success over a
read-back it could not yet trust. That was a deliberate hedge, not a finding:
it left the question open for hardware.

The wrong turn to refuse here is the one the sibling runs documented —
treating a firmware rewrite of the loaded bytes as a comparison mismatch to
be excused, or trimming the instrument's leading name centring to make the
comparison look clean. A rewrite must be modelled; the comparison must stay
exact. The orchestrator's hardware pass then answered the question outright:
for both kinds the read-back is byte-exact and the unit rewrites nothing on
load. The numbers, the backup path and the restore are recorded in **§13**;
the hedge in the code is now backed by measurement rather than replacing it.

### 14.6 Wrong turns inherited from the siblings, not re-learned

The sibling `sysex-db` branches paid for several of these, and the plan adopted
the fixes before this run could rediscover them: duck-type an injected store
by its `list_records` surface rather than `isinstance` or `str()`; escape
unit-derived strings with the markup helper at the message build site; assert
screen identity by `type(...).__name__` and patch through the importing
module's binding; carry a fresh token through each chained popup and record
exactly the rows that run inserted; copy the slot's favourite annotations once
on capture, never link them; show `..` in the file picker; keep search
case-insensitive and let `esc` back out search → rating filter → view before
closing; keep an annotation refresh from moving the viewport or firing
auto-preview; start the audition phrase an octave lower; treat an id excluded
by the send filters as a usage error; avoid zero-delay timers; and never touch
the read-only ROM bank in any store verb. Each is a small visibility or safety
rule, and each is cheaper inherited than relearned.

## §15 — The library-backed adoption on hardware — 2026-12-02

The store, codec, browser and `.sqs` reader moved to the `vinsynlib`
library on branch `syxdb-library`; this is the same protocol as §13, run
against the converted code, so the numbers can be compared with the local
implementation's. Unit: X5D/X5DR on U2MIDI Pro (`56:0 -> 56:0`), global
channel 3.

**Backup first.** `x5cli backup-full` wrote
`~/temp/x5ded-exports/x5ded-preadopt-20261202-014706.syx` (34,624 bytes,
sha256 `07b58107557323572db1df30320674bc5ae7ed86791d024412e89ac75f8c0a69`);
the file is the full-unit safety net for everything below.

**Reads.** `db-capture` (library-backed store) inserted 200 records — 100
programs from Bank A and 100 combinations from Bank C — and reported 4,950
duplicate warnings. The count is the data, not a defect: Bank C holds 100
copies of one init combination, and many programs share sounds. No bank
read failed.

**Writes.** With `--allow-write --yes`, `db-send` sent library row 1
(program) to A99 and row 101 (combination) to C99; the existing writer
backed up each destination and verified both by read-back. A99 changed
from `a9798c6b…` before the pass to `a640a031…`, which is exactly the
library row's own full digest — the bytes on the unit are the bytes in
the store. C99's digest is unchanged before and after (`92cd2d34…`)
because row 101 *is* the identical init combination already in C99; the
write still happened and the read-back still verified. That is the one
evidence limit of this pass: Bank C has no distinct combination to send.

**Preview.** The library-backed `X5Previewer` loaded each kind into the
edit buffer, read it back and classified it:
program `verified`, 164 of 164 bytes byte-identical, audition played with
auto-play on; combination `verified`, 136 of 136 bytes byte-identical, no
audition with auto-play off. **The program edit-mode read-back returns the
loaded program byte for byte** — `current_program()` is trustworthy in
Program Edit mode — so the hedge in §14.5 is resolved for the library path
too, and the unit rewrites nothing on load.

**Restore.** The two touched slots were sent back from the pre-test backup
through the record-scoped path (`write_program_record`/`write_combination_record`
with the backup's bytes, read-back verified by the writer). A fresh slot
read matched the pre-test digests exactly: A99 `a9798c6b…`, C99
`92cd2d34…`. The full-unit `restore-full` rewrites all 200 records and did
not finish inside the 300 s window used here; it was superseded by the
targeted restore of the only two slots written, with the full backup still
on disk. Nothing outside A99/C99 was written in this pass.
