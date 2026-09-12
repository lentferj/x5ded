<!--
SPDX-License-Identifier: GPL-2.0-or-later
SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
-->

# x5ded

A terminal browser for the **Korg X5D / X5DR**.

> **Prototype. Its read path works against a real X5DR; parts are still
> unverified.** Discovery, the identity reply, the single-program dump and
> both bulk dumps were exercised on hardware on 2026-09-12. What is *not*
> understood is why the bulk dumps sometimes answer "data format error"
> instead. **Read [DISCLAIMER.md](DISCLAIMER.md) first.**

Two panes: banks on the left, that bank's slots on the right.

```
 bank           n    #     name        PC
 Bank A         100  A00   Woven Bell  0
▸Bank G (GM)    136  A01   Rusted Pad  1
 Combination    100  A02   Amber Keys  2

 Bank A A02  Amber Keys
 Program Change 2
```

## What it does

- **All three banks**: Bank A (100 programs), Bank G (136 General MIDI
  programs), and 100 Combinations.
- **Reads names off the unit, silently.** `r` asks for a whole bank in one
  System Exclusive message. Nothing is selected and nothing sounds.
- **Names from two sources, kept distinct**: a catalog built from your own
  `.syx` dumps, and what the unit says. A name read from hardware shows in
  bold; one that *disagrees* with the catalog gets a `*`.
- **Finds the unit and its global channel by itself.** An X5DR answers a
  Universal Identity Request, and the reply carries the channel it is set
  to — the one number you cannot guess and without which every request is
  met with silence.
- **A CLI** (`x5cli`), most of which needs no unit at all.

### Two numbers that are not the same number

Korg numbers **Bank G from 1** (`G001`–`G136`) while a Program Change counts
from 0, so `G001` goes out as program change **0**. On Bank A and the
combinations the two are equal — which is exactly why conflating them
survives casual testing. x5ded carries both and converts nowhere.

### A program change is not a bank change

The X5D's banks are **not** reached by Bank Select. The bank is chosen on
the unit, and a freshly powered X5D sits in Bank G whatever a sequencer
sends. So "my sequencer only ever plays GM sounds" is the expected behaviour
of an X5D nobody has switched to Bank A, not a fault.

x5ded sends the program change and tells you which bank it assumed, rather
than sending a bank select that would do nothing and reporting success.

## Install

```sh
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e .
```

Needs Python 3.11+, `python-rtmidi` and `textual`.

## Run

```sh
x5ded --demo      # built-in demo device; opens no MIDI ports
x5ded             # find an X5-family unit and adopt its global channel
x5ded --port "U2MIDI Pro:U2MIDI Pro MIDI 1 52:0" --midi-channel 3
```

### Keys

| | |
|---|---|
| arrows, `tab` | move; `tab` switches pane |
| `enter` | send a program change — **it will sound** |
| `r` | read this bank's names from the unit — **silent** |
| `/` | search names |
| `i` | device identity and the unit's global channel |
| `?` / `q` | help / quit |

**Moving the cursor never sends anything**, enforced by a test.

### Command line

```sh
x5cli banks                 # the bank table (no unit needed)
x5cli list A                # one bank's slots (no unit needed)
x5cli find "bell"           # search names (no unit needed)
x5cli ports                 # MIDI ports on this host
x5cli status                # who is there, and on which global channel
x5cli current               # the program the unit is on (silent)
x5cli names A               # read a bank's names (silent)
x5cli select A 12           # send a program change ON THE UNIT
```

## Names are not included

x5ded ships **no** Korg content. The bank table and the numbering are its
own; the names come from your own dumps:

```sh
python3 tools/extract_catalog.py ~/path/to/*.syx
```

That writes `x5/data/catalog.json`, which is gitignored. x5ded works without
it, showing numbers only — and a connected unit can supply every name.

Where two files hold the same bank, the **first wins** and the rest are
reported. Silently keeping whichever was read last would produce a catalog
matching no actual instrument.

## How the dump format was worked out

The Owner's Manual to hand is a scan with no text layer, so the bulk format
was derived from dumps the machine produced, then confirmed on hardware:

- Korg packs **eight bytes for every seven** of data — a high-bits byte
  followed by seven stripped bytes — and a bulk dump has **one more byte**
  before the packing starts. Missing that byte does not fail; it shifts the
  stream and corrupts about one byte in eight, so a program really called
  `Black Duck` decodes as `Black .u.k`. That looks like a character-set
  problem and is not.
- The sizes then come out exact: `2342 × 7 + 6 = 16400 = 100 × 164` for
  programs, `13600 = 100 × 136` for combinations. Two different dumps
  landing exactly is not what a wrong reading does.
- A single-program dump from the unit unpacks to exactly 164 bytes,
  confirming the record size from a second, unrelated message.

`docs/RESOLUTION_NOTES.md` records it in full, including the wrong turns.

## Licence

GPL-2.0-or-later. See [LICENSE](LICENSE) for the copyright notice and
third-party attributions, and [COPYING](COPYING) for the licence text.

Not affiliated with KORG INC.
