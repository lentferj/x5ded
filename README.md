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

Two panes: banks on the left, that bank's programs on the right.

```
 bank           n    #     name        PC
 Bank A         100  A00   Woven Bell  0
▸Bank G (GM)    136  A01   Rusted Pad  1
 Combination    100  A02   Amber Keys  2

 Bank A A02  Amber Keys
 Program Change 2
```

## Support this project

x5ded is free software and always will be. Nothing is behind a paywall, no
feature is withheld, and none of what follows changes that.

But if it has been useful — if it saved you an evening of mapping zones
by hand, or got a library onto a machine that had no way of reading it, or
**best of all, if it has your vintage instrument switched on and in use more often
than it was, and you are having more fun with it** — then please consider
supporting the work.

**Because here is what it has actually cost:**

- **Real machines on a real bench.** Much of what these tools know about these
  formats was measured on hardware rather than read anywhere, because for most
  of it there is nowhere to read it. That needs the machines — the instruments
  themselves — and it puts hours of wear on hardware that has been locked up and
  recovered more than once in the course of it. Some of these instruments were
  bought specifically to add and verify a format; the others were already here,
  because the person doing this is a vintage instrument enthusiast first and the
  projects exist because the instruments were in the room.
- **Dozens — realistically hundreds — of hours of human time.** Format
  reverse-engineering is slow: measure, be wrong, measure again. A single
  parameter law in this README can represent an evening at the bench.
- **AI assistance, which is a paid service**, used heavily throughout and not
  cheap at this volume.

**This is support, not a donation — and the distinction is a legal one, not a
turn of phrase.** The maintainer is based in Germany, where payments like these
are *not* `Spenden` in the tax sense: they count as **taxable income** for the
recipient and are **not tax-deductible** for the giver. So this section is
titled *Support*, deliberately, and no receipt for tax purposes can be issued.
(That is a statement of how it is handled here, not tax advice.)

If the project saved you the work, you can support it through
**[GitHub Sponsors](https://github.com/sponsors/lentferj)** — the *Sponsor*
button at the top of the repository. Payment is handled entirely by GitHub and
Stripe, so bank and tax details are never handed to the person paying.

**Support is not expected, and it is not the only currency.**

- **Bug reports** — ideally with the bank, preset or disk image that produced
  them. A tool's failures are usually specific to one file rather than
  general, and without that file they are very hard to reproduce.
- **Confirmations from hardware that is not on this bench**, which matters more
  here than for a single-machine tool. These tools write for whole *families*
  of instruments, and the bench holds only a subset. Whether a variant accepts
  what we write is genuinely unknown, and several notes say "on this unit" for
  that reason. A "loads fine here too", or a "no, mine refuses it", is worth a
  great deal.
- **Corrections to the reverse-engineering notes.** The wrong turns are
  recorded next to the findings in `docs/RESOLUTION_NOTES.md` — retractions
  included, because a finding that was withdrawn is as useful as one that
  stood. If any of it is wrong in a way that is still costing someone time,
  saying so improves the record.

---

## AI assistance & human authorship

x5ded was built by its human author together with AI assistance. The
**ideas, the project vision, and every feature** came from the human author;
AI assisted with **writing the code and analyzing the binary formats**.
Crucially, the **reverse engineering rests on hands-on human work** — all testing
and verification on real hardware, creating the reference images/banks on those
instruments (disk saves, SysEx probes), and aural A/B comparison of presets —
which is what makes the results correct.
Full account in [DISCLAIMER.md](DISCLAIMER.md).

---

---

## ⚠️ Use at your own risk — back up first

 is provided **as is, with absolutely no warranty and no liability**
for data loss or **hardware damage**. You assume all risk. Full terms:
[DISCLAIMER.md](DISCLAIMER.md).

Before you use this software, **make good, current backups of all your files** —
and of any existing banks on your instrument and storage media. These tools can
write to hardware and storage media; a mistake, a bug, or untested output could
overwrite or corrupt data, or be rejected by hardware. Always test on a spare
unit or emulator **before** connecting irreplaceable equipment.

---

## Quick start

Three ways in, in increasing order of commitment. **If you only want to look
at it, stop after step 2** — that needs no instrument, no MIDI interface and
no cable, and it cannot reach hardware even if some were attached.

### What you need

| for | you need |
|---|---|
| steps 1–3 | Python **3.11 or newer** (`python3 --version`) and a terminal |
| step 4 onward | a Korg X5D or X5DR, a **MIDI DIN cable**, and a MIDI interface with DIN **in and out** — a USB stick that only accepts a USB-MIDI keyboard is not enough |

No Korg names ship with x5ded. Until you read them off your own unit or build
a catalog from your own dumps, the browser shows program **numbers**, which is
perfectly usable — see [Names are not included](#names-are-not-included).

### 1. Get the code and install it

```sh
git clone <this repository>      # or download and unpack it
cd x5ded
git clone https://github.com/lentferj/vinsynlib.git ../vinsynlib

python3 -m venv --system-site-packages .venv
.venv/bin/pip install --no-deps -e ../vinsynlib
.venv/bin/pip install -e .
```

That is the whole install, and it takes **two** checkouts: this one, and
vinsynlib one level up. It puts two commands in the venv: `x5ded`, the
browser, and `x5cli`, which does the same jobs in a pipe.

To work on x5ded rather than just run it, use `make venv` instead — the same
steps plus the development tools and the git hook.

From then on, either **activate the venv** so you can type `x5ded` and `x5cli`
bare:

```sh
. .venv/bin/activate
```

…or write the full path every time, as the examples below do. That works
whether or not you activated anything:

```sh
.venv/bin/x5ded --demo
```

On Windows the same commands use `Scripts` instead of `bin`
(`.venv\Scripts\pip`, and `x5ded.exe` in there).

### 2. Run it with nothing plugged in

```sh
.venv/bin/x5ded --demo
```

`--demo` opens **no MIDI ports at all**. A built-in stand-in instrument
answers in its place, so there is no path by which pressing a key could reach
real hardware.

You should see the two panes from the top of this file. Try:

| press | what happens |
|---|---|
| `tab` | move focus between the banks (left) and the programs (right) |
| `↑` `↓` | move the cursor — **this sends nothing**, ever |
| `r` | read that whole bank's names off the stand-in — silent |
| `/` | search the names |
| `?` | the help screen |
| `q` | quit |

Nothing you do here makes a sound, `enter` included: there is no instrument.

### 3. Drive it from a shell

The same information as text. Three of these need no hardware at all:

```sh
.venv/bin/x5cli banks            # the bank table
.venv/bin/x5cli list A           # Bank A's 100 programs
.venv/bin/x5cli list G           # Bank G's 136
.venv/bin/x5cli find bell        # search the catalog
```

The rest open ports unless you add `--demo`, which substitutes the stand-in
and so lets you try all of them safely:

```sh
.venv/bin/x5cli --demo status    # who is there, and on which global channel
.venv/bin/x5cli --demo names A   # read a bank's names
.venv/bin/x5cli --demo current   # the program the unit is on
.venv/bin/x5cli --demo select A 12
```

That last one is the only command that changes anything, and the only one
that would make a sound against a real instrument. It is worth trying here
first.

### 4. Connect the unit

1. **Cable it.** The unit's `MIDI OUT` → the interface's `IN`; the
   interface's `OUT` → the unit's `MIDI IN`. `THRU` is not used. A DIN cable
   carries one direction only and both are needed: x5ded sends requests and
   listens for the answers.
2. **Power the unit on**, and turn the volume down. Nothing x5ded does on
   startup makes a sound, but `enter` does.
3. **Check the host sees the interface** — not just the instrument:

   ```sh
   .venv/bin/x5cli ports
   ```

   Every MIDI port this host has, inputs and outputs. **Read it rather than
   trusting any example name in this README: ALSA port names carry indices
   that move.** Re-plugging the interface or rebooting renumbers them, and the
   port that was the X5DR in September belonged to a different instrument in
   October. The name itself is rarely informative either — an X5DR on a DIN
   cable sits behind an interface whose name says nothing about it.
4. **Ask who is there.** This is the one command worth running first:

   ```sh
   .venv/bin/x5cli status
   ```

   ```
     probing U2MIDI Pro:U2MIDI Pro MIDI 1 56:0...
   port            U2MIDI Pro:U2MIDI Pro MIDI 1 56:0 -> U2MIDI Pro:U2MIDI Pro MIDI 1 56:0
   manufacturer    0x42  (Korg)
   family          (54, 0)  (X5 family)
   global channel  3
   ```

   The first time, that asks every port on the machine until one answers,
   and remembers which. **Every time after that it asks one port** — the one
   that answered — so a start is a single small message rather than thirty.

   **Read the global channel.** Every System Exclusive request is answered
   only on the channel the unit is set to, and a request on the wrong one is
   met with silence — indistinguishable from a dead cable. x5ded asks the unit
   rather than making you read it off the front panel, so this is only worth
   looking at.

If nothing answered, work down [the troubleshooting
table](#if-something-goes-wrong) before going further.

### 5. Start the browser against the real unit

```sh
.venv/bin/x5ded
```

That opens the remembered port, or sweeps once if there is nothing
remembered yet, and adopts the global channel the unit reports.

If the remembered port has stopped answering — you re-plugged the interface,
say — x5ded says so and stops, rather than quietly sweeping and overwriting
what it had on file. Answer it with `--scan`:

```sh
.venv/bin/x5ded --scan
```

You can also name the port outright — **copy it out of `x5cli ports`, quotes
and all**:

```sh
.venv/bin/x5ded --port "U2MIDI Pro:U2MIDI Pro MIDI 1 56:0"
```

`--port` and `--scan` are two answers to one question, so you cannot pass
both.

Press `i` inside the browser for the same identity report `x5cli status`
prints, plus which banks have names read off the unit. `--device-channel N`
sets the channel by hand and is rarely needed, because the channel is read
from the unit.

**Only one program should drive the unit at a time.** Two at once means two
conversations interleaved on one cable, and neither gets a clean answer.

### 6. Read the names, then play something

**You do not have to do this step.** As the browser comes up it asks the unit
for Bank A and the combinations in the background — silently, in one message
each, selecting nothing — and the names appear in place a moment later. Press
`r` on any bank to ask again now.

What was read is remembered, so the next start already has names on screen
before it has talked to the unit, and a name you changed on the instrument is
picked up on the next run without you asking.

Bank G is the exception throughout: it is read-only General MIDI and the X5D
offers no dump for it, so it is never asked for and `r` on it says so.

Then press `enter` on a program to send a program change. **That will sound.**
It is the only thing in x5ded that does, and it is bound to one key on
purpose.

If the result is always a General MIDI drum kit no matter which program you pick,
that is not a fault: the X5D's banks are chosen **on the unit**, not over
MIDI, and a freshly powered X5D sits in Bank G whatever a sequencer sends.
Choose Bank A on the instrument itself and try again. x5ded tells you which
bank it assumed rather than sending a bank select that would do nothing and
reporting success.

Favourites, tags and notes (`f`, `F`, `t`, `n`) are stored locally and are
never sent to the instrument. [Keys](#keys) has the full list.

### What x5ded writes on your disk

| file | what it is | if you delete it |
|---|---|---|
| `config.toml`, in the directory you run from | the MIDI port that answered and the channel in use | nothing lost; the next start sweeps for the port again, and `--device-channel` is a flag away |
| `x5/data/live.json` | the names last read off the unit, per bank | read them again; until then the browser shows numbers |
| `x5/data/catalog.json` | names built from your own `.syx` dumps | rebuild it, or read the names from the unit |
| `favorites.db`, in your platform's data directory — `~/.local/share/x5ded/favorites.db` on Linux | your favourites, tags, notes and ratings | **your own work. Back this one up** |

The first three are gitignored; none of them is Korg's to redistribute. Note
that the port in `config.toml` is a **cache**, not a setting: if it is ever
wrong, delete it or run with `--scan`.

## If something goes wrong

| what you see | what it means | what to do |
|---|---|---|
| `error: no MIDI backend available (…)` | this host has no MIDI stack, or the venv cannot see it | on Linux, load the ALSA sequencer and check your user may use it: `sudo modprobe snd-seq`, `sudo usermod -aG audio $USER`, then log out and back in. In a container, `/dev/snd` has to be passed through |
| `x5cli ports` prints `(none)` | the same, seen from the other end | as above |
| `nothing answered an Identity Request on the remembered port` | the port saved in `config.toml` is not answering — re-plugged, renumbered, or the unit is off | run with `--scan` to look again and update the file, or name the port with `--port` |
| `2 X5-family units answered: …` | two units are on the chain and x5ded will not pick one for you | name the one you want with `--port` |
| ports are listed, but none of them is the X5D | the host is fine; the cable or the unit is not | check `MIDI OUT → IN` **and** `IN → MIDI IN`, that the unit is on, and that nothing else is holding the port |
| `no X5-family unit answered an Identity Request on any port` | every port was asked and none answered | cable, power, and that **System Exclusive reception is enabled** on the unit |
| `the unit replied 'data format error'` | the unit is there, listening, and **refused** the request | check the global channel and SysEx reception. This is good news next to silence: the cable works |
| a bulk read refuses, sometimes | a known and unexplained fault — see [DISCLAIMER.md](DISCLAIMER.md) | try again, or press `r` on that bank. Mode, recent traffic and timing are all candidates and none has been ruled in |
| `no all program dump came back` (a timeout) | nothing came back, and nothing said no | an interface that cannot carry a message that long drops long System Exclusive, which Korg's own documentation warns about. Try another interface |
| the unit plays a program, but not the one you picked | the bank is chosen on the unit, not over MIDI | choose Bank A on the instrument's own panel |
| every name is a number | no catalog and no names read yet | wait for the startup read, press `r` on Bank A, or [build a catalog](#names-are-not-included) |
| every name in a bank carries a `*` | the catalog and the unit disagree about most of that bank — it was built from a different dump | the status line and `i` name the file it came from; rebuild from a matching dump, or ignore it — [the unit is the baseline](#a-catalog-that-does-not-describe-your-instrument) |
| `could not save the names to …` | the cache could not be written — often a read-only install | the names are on screen all the same; they just will not come back next time |
| `--port` says `no output port named …; have […]` | ALSA renumbered the ports, or that name was this host's and not yours | run `x5cli ports` again and use what it prints now |

## What it does

- **All three banks**: Bank A (100 programs), Bank G (136 General MIDI
  programs), and 100 Combinations.
- **Reads names off the unit, silently.** `r` asks for a whole bank in one
  System Exclusive message. Nothing is selected and nothing sounds.
- **Reads them at startup, in the background, and keeps them.** Every bank
  that can be dumped is asked for once as the window comes up, so the
  common case costs no keypress; what came back is cached and the next
  start has those names on screen *before* it has asked the unit anything.
- **Names from two sources, kept distinct**: a catalog built from your own
  `.syx` dumps, and what the unit says. A name read from hardware shows in
  bold; one that *disagrees* with the catalog gets a `*`.
- **Knows when a disagreement is not per-patch.** If the catalog differs
  from the unit about more than half of a bank — and covers at least half
  that bank — it was built from some other dump, so it is said **once**, in
  words, and the `*` marks are switched off for that bank. A hundred marks
  would say "you changed this patch" a hundred times about a catalog that
  never knew the instrument.
- **Finds the unit and its global channel by itself.** An X5DR answers a
  Universal Identity Request, and the reply carries the channel it is set
  to — the one number you cannot guess and without which every request is
  met with silence.
- **Asks one port, not thirty.** The port that answered is remembered in
  `config.toml`, so a normal start is a single Identity Request to it. Only
  a first run, or `--scan`, sweeps every port on the machine.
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
git clone <this repository>      # wherever these live
cd x5ded
git clone https://github.com/lentferj/vinsynlib.git ../vinsynlib
python3 -m venv --system-site-packages .venv
.venv/bin/pip install --no-deps -e ../vinsynlib
.venv/bin/pip install -e .
```

Needs Python 3.11+, `python-rtmidi` and `textual`, plus **vinsynlib** — the
shared base of this family of terminal instrument tools: the settings cache,
the favourites database, the keymap and legend, the command line and the port
listing. vinsynlib is **not on PyPI**, so it is installed from the sibling
checkout above, and installed *first* so that the second command finds the
requirement already satisfied. `--no-deps` because its dependencies are this
project's too, and a second copy of `textual` in the same venv is a version
skew to diagnose somewhere else. `uv sync` reads the path from
`[tool.uv.sources]` in `pyproject.toml` instead: the checkout has to exist,
but neither `pip` line is needed.

x5ded keeps the settings cache, the favourites database, the legend, the
command-line conventions and the conformance checks in that library, so a
change to any of them happens once rather than in all ten projects. What
stays here is the wire format, the bank table and the meaning of a byte. See
[docs/UX-SPEC.md](../vinsynlib/docs/UX-SPEC.md) for the contract.

To work on x5ded itself, add the pinned development tools and the git hook:

```sh
make venv
```

which is the same commands plus `-r requirements-dev.txt` and
`pre-commit install`.

## Development checks

No AI is involved in these. Every tool runs locally, offline except for
`pip-audit`, and each one either passes or fails the build.

```sh
make check        # everything below, in order; stops at the first failure
```

| target | what it runs |
|---|---|
| `make lint` | `ruff check` and `ruff format --check` |
| `make format` | `ruff format` — **the only target that edits your code** |
| `make typecheck` | `mypy` |
| `make test` | `pytest`, with coverage and a `term-missing` report |
| `make audit` | `pip-audit`, `vulture`, `deptry`, `detect-secrets` |

All configuration lives in `pyproject.toml` (`[tool.ruff]`, `[tool.mypy]`,
`[tool.pytest.ini_options]`, `[tool.vulture]`, `[tool.deptry]`), except
`.pre-commit-config.yaml`, `.secrets.baseline` and `vulture_whitelist.py`.

`git commit` runs ruff (lint and format), mypy and detect-secrets through
pre-commit, so the same rules apply whether you use `make` or not. If your
venv lives elsewhere, `make check PY=/usr/bin/python3 BIN=/usr/local/bin`.

### What is enabled, and what is not

**ruff** — rules `E, F, I, B, S, SIM, UP, C4, PL, RUF, C901`, so it replaces
flake8, isort, black and pyupgrade. Asserts are allowed in `tests/` and
nowhere else. Four rules are switched off project-wide, each because it
disagrees with how this codebase is written: `PLR2004` (comparing against
`0x7F`, `100`, `15` *is* how the wire format is documented), `PLC0415` (the
CLI imports Textual and rtmidi lazily on purpose), `S110`/`S112` (best-effort
teardown on the MIDI path) and `SIM105`.

**mypy** — non-strict, because nothing here was written for it. `x5/banks.py`
and `x5/catalog.py` are fully annotated and are held to the individual checks
`strict` would apply; add a module to that list in `pyproject.toml` once it
qualifies. A new module should not have to be excused.

**pip-audit** — audits what the project declares: `pyproject.toml`'s runtime
dependencies (rendered to a temp file at run time, so it cannot drift) and
`requirements-dev.txt`. It deliberately does *not* audit the whole
environment: the venv inherits the host's site-packages, which reports
vulnerabilities in unrelated system packages and buries the project's own.
`vinsynlib` is filtered out of the runtime list: it is a sibling checkout
rather than a package on an index, so `pip` cannot resolve it and the audit
would fail resolving rather than audit anything. It is this family's own
source, reviewed in this repository, and it carries no third-party dependency
of its own at this layer.

**No coverage threshold.** There is one, of zero percent enforced — the point
is the `term-missing` table, so you can see what is untested. A floor should be
a number someone agreed to, not one a tool invented.

### Existing findings

The pipeline was added to code that did not satisfy it. **Nothing was mass-
fixed**, so that a reformat could not ride along inside an unrelated change.
Every pre-existing finding is baselined instead, and the rules stay on for any
*new* file:

- **ruff** — `per-file-ignores` in `pyproject.toml`, one entry per module,
  listing the rules that module already broke. The bulk of it is `UP006/UP035/
  UP037/UP045`: the code annotates with `typing.Dict` and `typing.Optional`
  throughout, and modernising all of it is one mechanical commit of its own.
- **ruff format** — nothing is deferred. 17 of the 24 modules were not
  `ruff format` clean when the pipeline landed and were reformatted in one
  sweep; before that they sat in `FORMAT_DEFERRED` in the `Makefile` and in
  the `ruff-format` hook's `exclude`, so no commit could smuggle a whole-file
  reformat into an unrelated change. Both lists are now empty and every file
  is checked, including every file added from now on.
- **mypy** — `disable_error_code` per module, one entry per error actually
  raised (10 in total).
- **vulture** — `vulture_whitelist.py`, which currently holds two unused
  imports in the test suite.
- **detect-secrets** — `.secrets.baseline`, currently empty: no secrets, no
  false positives.
- **deptry** — nothing suppressed; it already passed.

### One trap worth knowing about

`detect-secrets scan --baseline <file>` **does not check anything.** In v1.5.0
it merges what it just found into the baseline and rewrites it, printing
nothing and always exiting 0. Used as a check it silently accepts new secrets
*and* records them as accepted. The check is `detect-secrets-hook --baseline`,
which compares and exits 1. That is what `make audit-secrets` and the
pre-commit hook use. To re-baseline deliberately, run
`detect-secrets scan <files> > .secrets.baseline` and review the diff.

## Run

The four forms, without the venv path in front of them:
[Quick start steps 2, 4 and 5](#2-run-it-with-nothing-plugged-in).

```sh
x5ded --demo      # built-in demo device; opens no MIDI ports
x5ded             # open the remembered port, or sweep once to find it
x5ded --scan      # sweep every port now and remember the answer
x5ded --port "U2MIDI Pro:U2MIDI Pro MIDI 1 56:0" --device-channel 3
```

### How a port is chosen

The port that answered is written to `config.toml`, and the next start opens
**that** — one Identity Request, rather than a sweep of every port on the
machine. This is worth spelling out, because the sweep is the obvious way to
do it and is what this did originally:

- It sends an Identity Request to **every** bidirectional port, so on a studio
  box it takes seconds, prints a line per port, and pings every piece of
  hardware on the chain once per launch.
- Once the answer is known there is nothing left to learn from asking again.

So: remembered port if there is one, sweep if there is not, and `--scan` when
the unit has moved to another port — which USB re-enumeration causes
routinely, renumbering ALSA clients out from under a saved name. A remembered
port that stops answering is an **error naming `--scan`**, not a quiet
fallback to sweeping: sweeping anyway would make every later launch silently
take the slow path for a reason nobody asked about, and would overwrite the
file that was just found wrong.

Two units answering is likewise refused rather than resolved. Picking one
would send a program change to an instrument the user did not choose.

Ported from the sibling **rxved**, which found this the hard way.

`x5cli ports` lists what this host actually has. **Those names carry ALSA
indices that move** — a re-plug or a reboot renumbers them, and the port that
was the X5DR in September belonged to a different instrument in October. Run
it rather than trusting an example, or let `x5ded` find the unit itself.

### Keys

| | |
|---|---|
| arrows, `tab` | move; `tab` switches pane |
| `enter` | send a program change — **it will sound** |
| `r` | read this bank's names from the unit — **silent** |
| `/` | search names |
| `i` | device identity and the unit's global channel |
| `[` `]` | send channel down / up |
| `c` | type a channel number (1–16) |
| `f` | mark or unmark this program a favourite — local only |
| `F` | step through all programs → this bank's favourites → every favourite |
| `t` / `n` | tags and a note on a favourite; press `f` first |
| `?` / `q` | help / quit |

**Moving the cursor never sends anything**, enforced by a test. Favourites,
tags and notes live in a local database and are never sent to the instrument.

### Command line

```sh
x5cli banks                 # the bank table (no unit needed)
x5cli list A                # one bank's programs (no unit needed)
x5cli find "bell"           # search names (no unit needed)
x5cli ports                 # MIDI ports on this host
x5cli status                # who is there, and on which global channel
x5cli current               # the program the unit is on (silent)
x5cli names A               # read a bank's names (silent)
x5cli select A 12           # send a program change ON THE UNIT
```

`--scan` and `--config` work here as they do in `x5ded`: `x5cli status`
remembers the port it found, so it is one probe rather than a sweep.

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

### A catalog that does not describe your instrument

The unit is the baseline: what it says is what is in it. The catalog is only
a note of what it looked like when you generated it, and it is entirely
normal for the two to have drifted apart.

When they have drifted *as a whole* — the catalog disagrees about more than
half a bank, and reaches at least half that bank — x5ded says so once and
turns the per-row `*` off for it, rather than marking every row. The `*`
means "you changed this patch"; applied to a catalog from a different
soundset it means nothing and looks like a fault.

The status line names the file the catalog was built from, and `i` lists the
affected banks. Rebuilding the catalog from a dump that matches the unit
clears it by itself — nothing is stored to remember the verdict.

A catalog too thin to judge (say three names out of a hundred) is not called
stale on those three; it is reported as too small to compare, and the rows it
can speak about keep their marks.

## How the dump format was worked out

**It is documented, and it took a year to notice.** The X5/X5D Owner's Manual
carries an Appendix, "MIDI Data Format", on printed pages 171–184 — with a
complete function code list, the byte layout of every request and dump, and
the parameter tables. It is a scan with no text layer, and Korg's *online*
edition omits exactly those pages, so this project spent its first months
deriving from dumps what was written down. Both Multi dump requests were found
that way, on 2026-10-05. `docs/RESOLUTION_NOTES.md` §11 has it.

The bulk format was derived from dumps the machine produced, then confirmed on
hardware:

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

## Dumps x5ded cannot ask for

Bank A, the combinations and now both Multi dumps are requested, and work.

The Multi setup is a routing table for sixteen MIDI channels rather than a
sound, so the browser has no pane for it and does not offer one. It is
reachable from Python:

```python
from x5.bridge import X5Bridge

setup = X5Bridge.connect().multi_setup()  # read-only, silent
```

Two further dumps are documented but not implemented: **global** (`0E 00`)
and **drums** (`0D 00`). A drum kit is a bank of sounds and would fit the
browser; global settings are the unit's MIDI and pedal configuration, which
x5ded deliberately does not read or write.

**`0F 00` would dump the whole instrument at once** — global, drums, both
banks and both multi messages, 35 kB. x5ded does not send it. It is one
message that rewrites everything if it went wrong, and the browser has no use
for the parts it cannot show.

The unit will send any dump from its own front panel as well — `4A MIDI DUMP`,
`Dump Data = <what>`, cursor to `OK?`, press up — and it leaves the MIDI OUT
like any other dump. So recording it needs no protocol knowledge at all:

```sh
python3 tools/capture_syx.py --port "<your port>" --seconds 120 -o multi.syx
```

It opens an **input port only and sends nothing**, so there is no path by
which running it could write to the unit or make a sound. Everything that
arrives is written in order, which matters for Multi: it arrives as *two*
messages and both are needed.

Dumps captured this way are the input `tools/extract_catalog.py` reads.

## Licence

GPL-2.0-or-later. See [LICENSE](LICENSE) for the copyright notice and
third-party attributions, and [COPYING](COPYING) for the licence text.

Not affiliated with KORG INC.
