<!--
SPDX-License-Identifier: GPL-2.0-or-later
SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
-->

# x5ded

A terminal browser for the **Korg X5D / X5DR**.

![The two-pane browser, in demo mode](docs/screenshots/browser.svg)

Two panes: banks on the left, that bank's programs on the right.

## ⚠️ Use at your own risk — back up first

x5ded is provided **as is, with absolutely no warranty and no liability** for
data loss or **hardware damage**. You assume all risk. Full terms:
[DISCLAIMER.md](DISCLAIMER.md).

**x5ded writes only when you arm the gate.** It can rename a program or
combination and restore a backup; the gate is locked by default and every
write is backed up, confirmed, read back and undoable. It never writes Bank G
(ROM). Program and combination parameters are verified and editable where
the map says so; effect editing covers the verified rows in
`docs/EFFECTS.md`. Multi editing is live-only: the X5DR does not store
Multi setups. The rest of this family
can write more, and the same caution applies to those tools. A mistake, a bug
or untested output could still overwrite or corrupt data, or be rejected by
hardware.

Before you use any of these tools, **make good, current backups of all your
files** — and of any existing banks on your instrument and storage media.
Always test on a spare unit or emulator **before** connecting irreplaceable
equipment.

## What it does

- **All three banks**: Bank A (100 programs), Bank G (136 General
  MIDI programs), and 100 Combinations. The browser also has a live **Multi**
  view for the 16-part setup; it is not a stored bank.
- **A local sysex library**: import `.syx`/`.sqs` files, capture whole
  banks off the unit, preview rows in the edit buffer, and find duplicates
  by sound — nothing reaches the instrument unless you send it.
- **Initialise a bank from its template**: `N` overwrites the selected bank
  (A or Combinations) with `Init Voice` / `Init Combi`, backed up and
  verified per slot.
- **Preview with optional audition**: `l` loads the edit buffer without
  storing; `p` toggles the short C3/C4/G4/C5 phrase. Auto-preview on
  cursor move is opt-in with `a`.
- **Reads names off the unit, silently.** `r` asks for a whole bank in one
  System Exclusive message. Nothing is selected and nothing sounds. `S` reads
  every bank the unit can dump in one run.
- **Reads them at startup, in the background, and keeps them.** Every bank
  that can be dumped is asked for once as the window comes up, so the common
  case costs no keypress; what came back is cached and the next start has
  those names on screen *before* it has asked the unit anything.
- **Names from two sources, kept distinct**: a catalog built from your own
  `.syx` dumps, and what the unit says. A name read from hardware shows in
  bold; one that *disagrees* with the catalog gets a `*`.
- **Knows when a disagreement is not per-patch.** If the catalog differs from
  the unit about more than half of a bank — and covers at least half that bank
  — it was built from some other dump, so it is said **once**, in words, and
  the `*` marks are switched off for that bank. A hundred marks would say "you
  changed this patch" a hundred times about a catalog that never knew the
  instrument.
- **Finds the unit and its global channel by itself.** An X5DR answers a
  Universal Identity Request, and the reply carries the channel it is set to —
  the one number you cannot guess and without which every request is met with
  silence.
- **Asks one port, not thirty.** The port that answered is remembered, so a
  normal start is a single Identity Request to it. Only a first run, or
  `--scan`, sweeps every port on the machine.
- **Favourites, ratings, tags and notes**, stored locally and never sent to
  the instrument. `V` filters the list by rating.
- **Writes when you arm the gate.** `E` renames a program or combination;
  `P` edits verified parameters on Bank A (152 editable; 11 read-only)
  and Bank C (93 editable; 60 read-only);
  `b` backs up the current bank; `z`/`Z` undo.
  Every write is backed up, confirmed, read back and recorded.
  `--allow-write` starts armed; `w` toggles.
- **Switches the unit's play mode remotely.** Press `M` and choose
  Combination, Program or Multi; `x5cli mode combi|pro|multi` does the same
  from a terminal. The unit does not report its current mode, so the app
  remembers the last one it requested.
- **A CLI** (`x5cli`), most of which needs no unit at all.

## What you need

| for | you need |
|---|---|
| the demo and the CLI | Python **3.11 or newer** and a terminal |
| the real instrument | a Korg X5D or X5DR, a **MIDI DIN cable**, and a MIDI interface with DIN **in and out** — a USB stick that only accepts a USB-MIDI keyboard is not enough |

No Korg names ship with x5ded. Until you read them off your own unit or build
a catalog from your own dumps, the browser shows program **numbers**, which is
perfectly usable — see [Names are not included](#names-are-not-included).

## Install

You need Python 3.11 or newer. Check it first:

```sh
python3 --version
```

On Windows, use `py --version` or `python --version` instead, and use
`py` wherever this page says `python3`.

### 1. Get the code

On the project's repository page, press **Code** and copy the clone URL. Then:

```sh
git clone <the clone URL you copied>
cd x5ded
```

If you do not use git, press **Code → Download ZIP**, unpack the folder, and
open a terminal in it. The commands below are the same.

### 2. Make a virtual environment and install

A virtual environment is a private Python folder for this project, so its
packages do not interfere with anything else on your machine.

```sh
python3 -m venv .venv
.venv/bin/pip install -e .
```

On Windows:

```bat
py -m venv .venv
.venv\Scripts\pip install -e .
```

That is the whole install. It puts two commands in the venv: `x5ded`, the
browser, and `x5cli`, which does the same jobs in a pipe. `vinsynlib`, the
shared base of this family, comes from PyPI with everything else.

From then on, either **activate the venv** so you can type `x5ded` and `x5cli`
bare:

```sh
. .venv/bin/activate          # Windows: .venv\Scripts\activate
```

…or write the full path every time, as the examples below do. That works
whether or not you activated anything:

```sh
.venv/bin/x5ded --demo
```

To work on x5ded itself rather than just run it, use `make venv` instead — the
same steps plus the development tools and the git hook.

## Try it without an instrument

```sh
.venv/bin/x5ded --demo
```

`--demo` opens **no MIDI ports at all**. A built-in stand-in instrument
answers in its place, so there is no path by which pressing a key could reach
real hardware.

You should see the two panes from the screenshot at the top. Try:

| press | what happens |
|---|---|
| `tab` | move focus between the banks (left) and the programs (right) |
| `↑` `↓` | move the cursor — **this sends nothing**, ever |
| `r` | read that whole bank's names off the stand-in — silent |
| `S` | read every dumpable bank in one run — silent (the demo browser refuses it: its names are invented) |
| `/` | search the names |
| `V` | filter the list by rating |
| `?` | the help screen |
| `q` | quit |

![Search over both name sources](docs/screenshots/search.svg)

With no names at all — no catalog and no cache — x5ded offers one scan pass instead of opening on
numbers. The demo refuses it on purpose, because its names are invented:

![The scan offer, shown once when there is no name catalog](docs/screenshots/scan-offer.svg)

Nothing you do here makes a sound, `enter` included: there is no instrument.
The full key list is under [Keys](#keys).

The same information as text, with no hardware:

```sh
.venv/bin/x5cli banks            # the bank table
.venv/bin/x5cli list A           # Bank A's 100 programs
.venv/bin/x5cli list G           # Bank G's 136
.venv/bin/x5cli find bell        # search the catalog
```

The commands that need a unit accept `--demo` too, so you can try them safely:

```sh
.venv/bin/x5cli --demo status    # who is there, and on which global channel
.venv/bin/x5cli --demo names A   # read a bank's names
.venv/bin/x5cli --demo scan      # read A and C; Bank G is skipped
.venv/bin/x5cli --demo current   # the program the unit is on
.venv/bin/x5cli --demo select A 12
```

That last one is the only command that changes anything, and the only one
that would make a sound against a real instrument. It is worth trying here
first.

## Connect the unit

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
   rather than making you read it off the front panel.

If nothing answered, work down [the troubleshooting
table](#if-something-goes-wrong) before going further.

## Start the browser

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

`--port` and `--scan` are two answers to one question; `--port` takes
precedence if both are given.

Press `i` inside the browser for the same identity report `x5cli status`
prints, plus which banks have names read off the unit. `--device-channel N`
sets the channel by hand and is rarely needed, because the channel is read
from the unit.

![The device report: port, manufacturer, family and the unit's global channel](docs/screenshots/device.svg)

**Only one program should drive the unit at a time.** Two at once means two
conversations interleaved on one cable, and neither gets a clean answer.

## Read the names, then play something

**You do not have to do this step.** The browser paints the local catalog
immediately, then asks the unit for Bank A and the Combinations in the
background — silently, one message each, selecting nothing. The browser is
usable while that runs, and the names appear in place when they arrive. Press
`r` on any bank to ask again now.

What was read is remembered, so the next start already has names on screen
before it has talked to the unit, and a name you changed on the instrument is
picked up on the next run without you asking.

Press `S` to read **every** bank the unit can dump in one run. Bank A and the
Combinations are read silently, one bulk message each. Bank G is read-only
General MIDI and the X5D offers no dump for it, so it is skipped and the
status line says so.

Then press `enter` on a program to send a program change. **That will sound.**
It is the only thing in the main browser that does, and it is bound to one key
on purpose. The [sysex library](#sysex-library) can also sound, but only when
you opt in to its audition toggle.

If the result is always a General MIDI drum kit no matter which program you
pick, check the bank: a freshly powered X5D sits in Bank G whatever a
sequencer sends. x5ded sends Bank Select before every Program Change (Bank A:
CC#0=0/CC#32=0, Bank G: CC#0=56, drums G129-136: CC#0=62 with the manual's
drum program numbers), so Enter now switches the bank as well.

Favourites, ratings, tags and notes (`f`, `*`, `t`, `n`) are stored locally and
are never sent to the instrument. `V` filters the list by rating.
[Keys](#keys) has the full list.

![The favourites view for the current bank](docs/screenshots/favourites-bank.svg)

![The rating filter](docs/screenshots/rating-filter.svg)

## Writing (locked by default)

x5ded can write, but only when you arm it. The gate is locked at startup;
`--allow-write` starts it armed, and `w` toggles it. The status line always
says which state it is in.

What is shipped:

- **Rename a program or combination.** Press `E` on a slot, type a new name,
  then confirm. The flow backs up the slot first, shows the target and the
  backup path, writes, and reads the record back. If the read-back does not
  match, it says so and does not claim success.
- **Edit program or combination parameters.** Press `P` on a Bank A or C
  slot to list the verified parameters. Press `w` inside the list to arm the
  write gate, pick an editable row, and enter a value.
- **Edit Combination timbres.** On a Bank C slot, press `C`. The eight
  timbres start collapsed; **Enter** expands/collapses one and **`c`**
  expands/collapses all. Fields: program (`A03 - Name` / `G080 - Name`),
  level, pan, MIDI channel, key-window top/bottom and velocity-window
  top/bottom. Choosing a **PROGRAM** row opens the program browser with
  `f`, `F` and `V` favourites/rating filtering. `+`/`-` step a numeric field
  directly; Esc from a field and `q` from the picker return to the
  Combination editor. The top row sets one MIDI channel for all eight
  timbres at once, preserving each switch bit. A progress window covers the
  read and re-read after a cancel. `+`/`-` use the gate and backup/read-back,
  but skip the per-step confirmation screen. The record stores the program byte only (A00-A99 =
  0-99, G01-G136 = 100-235). The same backup,
  confirmation, read-back and undo fence applies. `x5cli params A 12` lists
  them; `x5cli set A 12 18 42 --allow-write` writes one. Bank C uses the
  same commands: `x5cli params C 0`, `x5cli set C 0 0 12 --allow-write`.
  Signed fields use their signed ranges (for example VDF CUTOFF, -99..99).
  Parameters whose shared-byte bit layout is still ambiguous are listed but
  read-only.
- **Switch the unit's mode.** Press `M` and choose Combination, Program or
  Multi. The panel's mode is not reported back, so the app remembers the
  last mode it requested. `x5cli mode combi`, `x5cli mode pro` and
  `x5cli mode multi` do the same remotely. A mode change can discard an
  unsaved edit buffer on the unit; it does not store anything.
- **Edit the live Multi setup.** Press `m`, or choose the **Multi (live)**
  row in the browser and press Enter. The 16 parts start collapsed; **Enter**
  expands or collapses the part under the cursor and **`c`** expands or
  collapses all of them. Each part shows its MIDI channel, ON/OFF switch,
  Bank A or G program, level, pan, transpose, detune, SEND C/D and pitch bend.
  Enter on the program row opens the A/G sound list; **`F`** switches
  between all sounds and favourites, **`V`** sets the rating filter, and
  **`f`** toggles the favourite on the selected row. **`w`** toggles the
  write gate inside the Multi window. `x5cli multi`
  lists the 16 parts; `x5cli set-multi 1 channel 4 --allow-write` and
  `x5cli set-multi 1 switch 1 --allow-write` edit the channel/switch. The
  unit does not store Multi setups, so the change is lost on power-off.
- **Edit FX type and parameters.** Press `x` on a Bank A or C slot; press
  `w` inside the list to arm the write gate. The list
  is ordered so each FX section starts with its TYPE row (choose the effect
  from the 48 types; the parameter bytes are kept), followed by that type's
  verified parameter rows. `x5cli fx A 12` lists the rows; `x5cli set-fx A 12 1 0 42
  --allow-write` writes a parameter. The whole record is backed up and
  verified. Effects live per program (Bank A) or per combination (Bank C);
  Bank G is ROM, and Multi has its separate `0x55` effect block, not this
  editor.
- **Back up a bank.** Press `b` to save the current bank's raw records to
  `~/temp/x5ded-backups/<timestamp>/`, or use `x5cli backup A`.
- **Export selected slots or favourites.** Press `e`, choose the selected
  slot, the active favourites, or the whole current bank, and give a `.syx`
  path. The file is written only after every read succeeds. Selected and
  favourite exports use one 0x40/0x49 message per record in source order and
  therefore carry no slot number; import assigns them in file order or
  appends them. `x5cli export favourites --file favs.syx`,
  `x5cli export selected A 12 C 3 --file picked.syx` and
  `x5cli export bank A --file bank-a.syx` do the same without a cursor.
- **Full backup.** Press `B` to read Bank A, Bank C, the Multi 0x68 body,
  the Multi 0x55 setup and the global 0x51 dump into one ordinary `.syx`
  file. It is read-only and needs no write gate. Per-program and
  per-combination FX data are inside their records; the Multi effect setup
  is the 0x55 block. `x5cli backup-full --file full.syx` does the same.
- **Import.** Press `I`, choose a `.syx` or `.sqs` file, then choose a whole
  source bank, selected records, or append to the trailing free slots.
  Selected import opens a mapping window: source records on the left, target
  slots on the right. The file browser remembers its last folder across
  repeated `I` calls and across restarts, and lists `..` as the first row
  whenever the folder has a parent: `enter` on it goes up, like `backspace`,
  with the cursor still starting on the first real entry, and a filter hides
  it. `a` assigns the current source to the current target,
  `u` removes it, `tab` switches panes, and `i` imports all assignments in one
  plan. The write gate and a confirmation are required. A destination bank is
  backed up once before the first record is written, and every record is read
  back and verified by the bridge. Imported names are shown immediately,
  without a separate `r` read. Active favourite marks on overwritten slots
  are cleared; their annotations remain dormant and return when re-favourited.
  When a file contains both Combinations and programs, importing Combinations
  asks whether to import the referenced Bank A programs too. Only the
  referenced programs are selected. A second choice keeps their source slots
  or packs them into free Bank A slots and rewrites the Combinations to the
  new targets. `x5cli import file.syx --list` describes the source;
  `--bank-index N`, `--selected A:0=5`, `--append`, and
  `--programs keep|free` select a mode; `--allow-write --yes` are both
  required for a write. `--cut` drops records that do not fit when appending.
  Before writing Bank A, x5ded reads Bank C and warns when a target program
  slot is used by a non-init Combination, naming the combination and timbre.
  The warning is shown in the confirmation (and in the CLI before writing) but
  does not block the import; the destination bank backup is still taken first.
- **Restore a full backup.** Press `R`, or use
  `x5cli restore-full full.syx --allow-write --yes`. Bank A and C records are
  restored through the normal backup/verify fence; the Multi 0x68 body is
  loaded into the edit buffer (the unit does not store it). The Multi 0x55
  setup is backed up but is not written, because that write path is
  unverified. Global settings are in the file but have no verified write
  path, so restore reports them as untouched.
- **Initialise Bank A or the Combination bank.** With Bank A or Combination
  selected, press `N` to open the Init Bank window. Press `w` there to arm
  the write gate, then `ctrl+s` or `y` to start. Bank A is replaced with its
  `Init Voice` template renamed `Init Voice`; the Combination bank is
  replaced with its `Init Combi` template renamed `Init Combi`. Only the
  10-byte name is changed; all other template bytes are preserved. The
  template is found in the selected bank if present; otherwise x5ded asks
  for a `.syx`/`.sqs` file containing one. The selected bank is backed up
  first, a progress window reports n/100 while every record is written with
  read-back, and each successful slot gets an undo entry. Active favourite
  marks on replaced slots are cleared; their tags and notes stay dormant and
  return if the slot is favourited again. Initialising Bank A also warns when
  a Combination uses any of the programs being replaced. `x5cli init-bank --bank A|C
  --allow-write --yes` does the same; use `--template-file FILE` or
  `--template-slot N` to choose the template.
- **Restore a JSON bank backup.** `x5cli restore <file> --allow-write` backs
  up the current bank first, then writes the blocks back and verifies each
  one. This is the per-bank JSON envelope from `b` / `x5cli backup`, not the
  full `.syx` backup.
- **Undo.** `z` re-sends the previous bytes; `Z` re-sends every recorded
  change, newest first. A failed revert is reported and does not claim to
  have worked.
The editors and the fences they share:

| | |
|---|---|
| ![Program parameters](docs/screenshots/params.svg) <br> **Parameters.** `P` lists the verified fields; read-only ones say so. | ![Combination timbres](docs/screenshots/combination.svg) <br> **Combination timbres.** `C` opens the eight collapsed Timbres. |
| ![The live Multi editor](docs/screenshots/multi.svg) <br> **Multi.** `m`, 16 parts collapsed, edit buffer only. | ![FX parameters](docs/screenshots/fx.svg) <br> **FX.** `x`, the TYPE row first, then that type's verified fields. |
| ![The Init Bank window](docs/screenshots/init-bank.svg) <br> **Init Bank.** `N`; `w` arms the gate, then `ctrl+s` or `y`. | ![The write confirmation](docs/screenshots/write-confirm.svg) <br> **Write fence.** Target, what will be replaced, backup path. |

**What is deliberately not shipped:** effect rows without a verified manual
law. Program and combination offsets are
hardware-verified
([docs/PARAMETER_NUMBERS.md](docs/PARAMETER_NUMBERS.md),
`x5/param_change.py`, `x5/combination_change.py`). Combination fields whose
shared byte has no verified bit layout stay read-only, as do the two
multi-byte program parameters (155 and 156). The Multi editor covers the
verified part fields in `x5/multi_change.py`; unresolved part bytes stay
read-only. The FX editor covers the verified rows in `x5/effects.py`.
Multi is an edit buffer only: the X5DR does not store it and the setup is
lost on power-off. A guessed offset is a corrupted patch, so those remain
read-only.

The protocol reference, including the two-message write sequence and the
mode change, is in [docs/WRITE_PROTOCOL.md](docs/WRITE_PROTOCOL.md).

## Sysex library

x5ded can keep a **local library** of records, separate from what is on the
instrument and from transfer files. It holds the two stored, writable kinds —
programs (164 bytes) and combinations (136 bytes) — each with your own
favourite mark, rating, tags and note. Import records from a `.syx`/`.sqs`
file, read them off the unit, send a library row back to a slot, and find
duplicates by sound. Nothing goes to the instrument unless you ask, and
annotations never travel in a `.syx`.

The store, fingerprint/tier rules, browser and `.sqs` container are the shared
`vinsynlib` library, bound to x5ded's codec and device adapters; the
adoption record is in [docs/SYXDB-ADOPTION.md](docs/SYXDB-ADOPTION.md).

The store is one SQLite file, `sysex-library.db`, in the same per-platform data
directory as `favorites.db` (`~/.local/share/x5ded/` on Linux,
`~/Library/Application Support/x5ded/` on macOS, `%LOCALAPPDATA%\x5ded\` on
Windows). Every `db-*` command accepts `--db PATH` to use another file;
`:memory:` works too. Deleting the file loses the library and all its
annotations — it is your own work, so back it up like `favorites.db`.

Press `L` in the main browser to open the library. Its keys are in
[Keys](#keys); the commands below are in [Command line](#command-line).

![The sysex library browser, over a small in-memory store of invented rows](docs/screenshots/library.svg)

### Duplicates: the name and the FX block are masked

Two records are compared by a **sound fingerprint**: a hash of the whole
record with the **name** cleared (the first 10 bytes, using the same length the
decoder uses) and the **29-byte common effect block** cleared. The block's
position comes from the verified effect layout — 135 in a program, 11 in a
combination — and neither the offsets nor the size is written into the checker
by hand, so a corrected layout moves the fingerprint with it. A rename is
therefore the same sound, and so is a change that only touches FX. A second,
raw fingerprint keeps the name, so a rename changes that one; the sound one is
what duplicates are grouped by. A program and a combination never compare as
duplicates of each other.

That gives two tiers on a same-sound hit:

| tier | the report says | meaning |
|---|---|---|
| full | `100% duplicate (sound and FX identical)` | sound and FX both match — the name may differ, and the report then says so |
| fx-only | `same sound, FX settings differ` | the sound matches but the effect block does not |

Rows are grouped by (kind, sound fingerprint). A dedupe scan keeps the **best**
row of each group — highest rating, then favourited, then earliest added, then
lowest id — and a discard carries the others' annotations into the survivor:
the higher rating, favourited if either was, the earliest added date, and
tags/notes only where the survivor has none. Tags are never concatenated.
Identical names are told apart by row id: a `#n` suffix is added only when the
browser renders two visible rows with the same name, and never reaches a
record or the instrument. Stored names keep their leading spaces — only
trailing padding is stripped, as everywhere else in x5ded.

Four duplicate policies, shared by import, capture and the browser:

| policy | flag | what happens |
|---|---|---|
| bypass | `--no-dupe-check` | no check and no warnings; insert everything |
| auto-discard full | `--discard-full` | silently skip full hits, keep everything else |
| auto-discard full + FX | `--discard-sound` | also skip fx-only hits |
| decide per hit (default) | none | CLI keeps the record and prints a warning naming the matched row id, name and tier; the browser asks per hit |

### Preview, and hearing it

`l` loads the focused library row into the unit's **edit buffer** without
storing it. It sends message 1 of the two-message write sequence — a parameter
dump in the matching edit mode — and leaves the write request off. The unit
answers `DATA LOAD COMPLETED` (or refuses the load), so "it took the bytes" is
known from the reply, not guessed. A read-back then compares the buffer with
the record and names any differing offsets. For both record kinds the
comparison is **byte-exact and measured** on hardware — the unit rewrites no
bytes on load; the findings are in `docs/RESOLUTION_NOTES.md`, §13. The play
mode is restored afterwards.

Preview is an armed action: it is behind the `w` write gate, checked before any
work starts, and is refused while an import, capture or dedupe run is active.
It stores nothing, so no destination backup is needed, but the unit's mode and
edit buffer do change, so the same fence applies. Cursor movement stays silent
unless you opt in: `a` turns on auto-preview on cursor move (0.5 s debounce,
off by default) and `p` turns on audition notes (also off by default); both
choices are remembered, and auto-preview skips quietly when the gate is locked
or a dialog is open while the explicit `l` refuses loudly. With `p` on, the
preview plays the short phrase C3 / C4 / G4 / C5 at velocity 100 while still in
edit mode, with every note-off and an all-notes-off message at the end. It is
the only way the browser makes a sound besides `enter`.

### Commands

`db-import FILE [FILE...]` reads programs and combinations out of every source
bank in the file(s) and inserts them. `--bank-index N` (also `--bank`) picks a
source bank; the duplicate-policy flags above apply; `--dry-run` lists the
inserts and hits without creating a store. `db-list` searches and filters with
`--search RE` (case-insensitive regex), `--kind program|combination`,
`--favs`, `--non-favs`, `--rating-at-least N`, `--rating-exactly N`,
`--order id|name|rating|added` and `--inactive` (show discarded rows), and
names the row id, kind, name, rating, favourite, source and a fingerprint
prefix.
`db-fav ID`, `db-rate ID STARS` (0–5), `db-tag ID TAGS` and `db-note ID TEXT`
annotate one row and validate the id first. `db-capture [--bank A|C]` reads the
named bank off the unit (both when the flag is omitted) into the library as a
device read — no write gate; it copies each slot's favourite/rating/tags/note
once from the favourites store, and `--favorites PATH` points that store (a
demo run without it never opens the real one). A failed bank read is named and
the other bank still lands; the command exits non-zero if any bank failed. Bank
G is never captured. `db-dedupe` is a report by default; `--report` is explicit,
and `--discard-full` / `--discard-sound` discard the non-best rows of every
group, merging annotations as above. `db-send` writes to the unit through the
same planner, backup, read-back and undo path as file import — there is no
second writer. `--program ID=DST` and `--combination ID=DST` are repeatable;
`--append` fills trailing free slots with the selection filters
(`--search`, `--kind`, `--favs`, `--non-favs`, `--rating-at-least`,
`--rating-exactly`), and `--cut` drops what does not fit. An id excluded by the
filters is a usage error. `--dry-run` prints the plan without a device; a real
write needs `--allow-write --yes`.

## What x5ded writes on your disk

| file | what it is | if you delete it |
|---|---|---|
| `config.toml` in the per-user config directory — `~/.config/x5ded/config.toml` on Linux, `~/Library/Application Support/x5ded/config.toml` on macOS, `%LOCALAPPDATA%\x5ded\config.toml` on Windows | the MIDI port that answered and the channel in use | nothing lost; the next start sweeps for the port again, and `--device-channel` is a flag away |
| `live-names.json` beside `favorites.db` — `~/.local/share/x5ded/live-names.json` on Linux, `~/Library/Application Support/x5ded/live-names.json` on macOS, `%LOCALAPPDATA%\x5ded\live-names.json` on Windows | the names last read off the unit, per bank | read them again; until then the browser shows numbers |
| `x5/data/catalog.json` in this checkout | names built from your own `.syx` dumps | rebuild it, or read the names from the unit |
| `favorites.db` in the platform data directory | your favourites, tags, notes and ratings | **your own work. Back this one up** |
| `sysex-library.db` in the platform data directory, beside `favorites.db` | the imported/captured library — programs and combinations — with their local favourites, ratings, tags and notes | **your own work. Back this one up** |
| `~/temp/x5ded-backups/<timestamp>/*.json` | backups you make with `b` or `x5cli backup` | **your own data. Keep it** |
| `~/temp/x5ded-exports/*.syx` | selected/favourite exports, full backups and restored sources | **your own data. Keep it** |

The config, live-names and catalog are disposable caches; none of them is
Korg's to redistribute. The favourites database, the sysex library and the
backups are your own work. The port in `config.toml` is a **cache**, not a
setting: if it is ever wrong, delete it or run with `--scan`.

An older x5ded kept the names in `x5/data/live.json`. If that file exists, the
new sidecar is filled from it once and the old file is left alone.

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
| `the unit replied 'data load error'` on `x5cli current` | the unit refuses the current-program dump in its current mode | choose Program mode on the unit, or ignore it; the bank and Multi reads are unaffected |
| `write gate is locked` | you tried to rename or restore without arming the gate | press `w`, or start with `--allow-write` |
| `the unit replied 'write error'` during a rename | the unit refused the store — protection, mode or a bad destination | nothing was stored; check the global channel and Memory Protect, then try again |
| `the unit replied 'data load error'` during a rename | the unit refused the record before the store | nothing was stored; check the mode and SysEx reception |
| `rename: ...` / `backup: ...` | the read, backup or read-back failed | the message names the step; the unit may still hold the old bytes |
| a bulk read refuses, sometimes | a known and unexplained fault — see [DISCLAIMER.md](DISCLAIMER.md) | try again, or press `r` on that bank. Mode, recent traffic and timing are all candidates and none has been ruled in |
| `no all program dump came back` (a timeout) | nothing came back, and nothing said no | an interface that cannot carry a message that long drops long System Exclusive, which Korg's own documentation warns about. Try another interface |
| the unit plays a program, but not the one you picked | the unit ignores Bank Select, or the bank follows an older Bank Select | check Global 2C MIDI FILTER PRG: NUM receives Program Change but ignores Bank Select; set it to ENA. Enter sends Bank Select + Program Change |
| every name is a number | no catalog and no names read yet | wait for the startup read, press `r` on Bank A, press `S`, or [build a catalog](#names-are-not-included) |
| every name in a bank carries a `*` | the catalog and the unit disagree about most of that bank — it was built from a different dump | the status line and `i` name the file it came from; rebuild from a matching dump, or ignore it — [the unit is the baseline](#a-catalog-that-does-not-describe-your-instrument) |
| `could not save the names to …` | the cache could not be written — often a read-only install; the error is silent by design | the names stay on screen but will not survive a restart |
| `--port` says `no output port named …; have […]` | ALSA renumbered the ports, or that name was this host's and not yours | run `x5cli ports` again and use what it prints now |

## Keys

| | |
|---|---|
| arrows, `tab` | move; `tab` switches pane |
| `enter` | send a program change — **it will sound** |
| `r` | read this bank's names from the unit — **silent** |
| `S` | read every dumpable bank — **silent**; Bank G is skipped |
| `/` | search names |
| `i` | device identity and the unit's global channel |
| `[` `]` | send channel down / up |
| `c` | choose a channel number (1–16) |
| `f` | mark or unmark this program a favourite — local only |
| `F` | step through all programs → this bank's favourites → every favourite |
| `*` | set the favourite's star rating |
| `V` | filter the list by rating |
| `t` / `n` | tags and a note on a favourite; press `f` first |
| `E` | rename the slot — **writes; gate + confirm + backup** |
| `P` | edit a verified program or combination parameter — **writes; gate + confirm + backup** |
| `C` | edit the eight Combination timbres — **writes; gate + confirm + backup** |
| `M` | switch the unit between Combination, Program and Multi — **remote control** |
| `m` | edit the live Multi setup — **edit buffer only; gate + confirm** |
| `x` | edit verified FX parameters — **writes; gate + confirm + backup** |
| `b` | back up the current bank — **reads only** |
| `e` | export the selected slot, favourites or current bank — **reads only** |
| `B` | full backup to one `.syx` — **reads only** |
| `I` | import a `.syx`/`.sqs` — **writes; gate + confirm + backup** |
| `L` | open the sysex library browser |
| `R` | restore a full backup — **writes; gate + confirm + backup** |
| `N` | initialise the selected bank (A or Combinations) from its Init template — **writes; gate + confirm + backup** |
| `z` / `Z` | undo the last write / undo all — **writes** |
| `w` | arm or lock the write gate |
| `?` / `q` | help / quit |

In the sysex library (`L`), these keys act on the focused library row:

| | |
|---|---|
| `f` / `*` / `t` / `n` | favourite, rating, tags, note on that row — local only |
| `/` | search the library by name (regex) |
| `V` | rating filter |
| `v` | cycle views: all → favourites only → non-favourites only |
| `s` | cycle sort: id → name → rating → added |
| `I` | import `.syx`/`.sqs` records into the library — offline |
| `c` | capture Banks A and C off the unit into the library — **reads only** |
| `D` | dedupe scan — discard keeps the best row and merges annotations |
| `i` | send the selection to the unit — **writes; gate + confirm + backup** |
| `l` | preview the focused row in the edit buffer — **gated; stores nothing** |
| `a` | toggle auto-preview on cursor move — off by default |
| `p` | toggle audition notes with preview — off by default |
| `w` | arm or lock the write gate (the same one the browser uses) |
| `E` | erase the focused row — danger confirmation |
| `esc` / `q` | back out one layer at a time — search → rating filter → view — then close |

**Moving the cursor never sends anything**, enforced by a test — in the main
browser and, by default, in the [sysex library](#sysex-library), where preview
on cursor move is opt-in. Favourites, ratings, tags and notes live in a local
database and are never sent to the instrument. `E`, `z` and `Z` are refused
while the write gate is locked.

![The help screen](docs/screenshots/help.svg)

## Command line

```sh
x5cli banks                 # the bank table (no unit needed)
x5cli list A                # one bank's programs (no unit needed)
x5cli find "bell"           # search names (no unit needed)
x5cli ports                 # MIDI ports on this host
x5cli status                # who is there, and on which global channel
x5cli current               # the program the unit is on (silent)
x5cli names A               # read a bank's names (silent)
x5cli scan                  # read A and C; Bank G is skipped (silent)
x5cli select A 12           # send a program change ON THE UNIT
x5cli backup A              # back up Bank A (read-only)
x5cli backup A 12           # back up one slot (read-only)
x5cli rename A 12 --name "New Name" --allow-write  # WRITE a new name
x5cli params A 12                                  # list the verified parameters
x5cli set A 12 18 42 --allow-write                 # WRITE parameter 18 = 42
x5cli restore <file> --allow-write                 # WRITE the JSON backup back
x5cli export favourites --file favs.syx            # read-only .syx
x5cli export selected A 12 C 3 --file picked.syx   # read-only .syx
x5cli export bank A --file bank-a.syx              # read-only full bank
x5cli backup-full --file full.syx                  # read-only whole unit
x5cli import file.syx --list                       # parse only
x5cli import file.syx --bank-index 0 --allow-write --yes
x5cli import file.syx --selected A:0=5 --allow-write --yes
x5cli import file.syx --append --cut --allow-write --yes
x5cli import file.syx --selected C:0=99 --programs free --allow-write --yes
x5cli import file.syx --selected C:0=99 --programs keep --allow-write --yes
x5cli restore-full full.syx --allow-write --yes   # WRITE A/C + Multi edit buffer
x5cli init-bank --bank A --allow-write --yes      # WRITE 100 Init Voice programs
x5cli init-bank --bank C --allow-write --yes      # WRITE 100 Init Combi combinations
x5cli init-bank --bank A --template-file templates.syx --allow-write --yes

# sysex library (see "Sysex library" above; --db PATH overrides the store)
x5cli db-import a.syx b.syx --bank-index 0 --no-dupe-check --dry-run --db lib.db
x5cli db-import file.syx --discard-full --db lib.db
x5cli db-import file.syx --discard-sound --db lib.db
x5cli db-list --search "bell" --kind program --rating-at-least 3 --order rating --db lib.db
x5cli db-list --favs --rating-exactly 5 --inactive --db lib.db
x5cli db-list --non-favs --db lib.db
x5cli db-fav 12 --db lib.db                     # toggle a row's favourite
x5cli db-rate 12 5 --db lib.db                  # rate 0-5
x5cli db-tag 12 "tag1,tag2" --db lib.db
x5cli db-note 12 "a note" --db lib.db
x5cli db-capture --bank A --discard-full --db lib.db      # device read; no gate
x5cli db-capture --bank C --no-dupe-check --favorites favs.db --db lib.db
x5cli db-dedupe --report --db lib.db            # the default: list only
x5cli db-dedupe --discard-full --db lib.db
x5cli db-dedupe --discard-sound --db lib.db
x5cli db-send --program 12=5 --combination 30=99 --allow-write --yes --db lib.db
x5cli db-send --append --favs --rating-at-least 4 --cut --allow-write --yes --db lib.db
x5cli db-send --search "bell" --kind program --non-favs --rating-exactly 5 --dry-run --db lib.db
```

`--scan` and `--config` work here as they do in `x5ded`: `x5cli status`
remembers the port it found, so it is one probe rather than a sweep.
`--live-names` points the name cache somewhere else; `--live` is the old
spelling and still works.

`--version` prints the x5ded version; the `--help` footer names both x5ded and
the `vinsynlib` it is running on, which is what a support report needs.

## Transfer files

All transfer files are plain concatenated X5 SysEx messages. A MidiQuest
`.sqs` container is read by scanning its bytes for X5 frames, so the same
reader handles both extensions.

| file | contents |
|---|---|
| selected/favourite export | one 0x40 program or 0x49 combination parameter dump per record, in source order; no slot number |
| full bank export | one 0x4C All Program or 0x4D All Combination dump |
| full backup | 0x4C (Bank A), 0x4D (Bank C), 0x68 (Multi 0x68 body), 0x55 (Multi setup), 0x51 (global) |
| library import | the same 0x4C/0x4D banks and individual 0x40/0x49 records, read into `sysex-library.db` — the file is not written back and annotations stay local |

Import reads 0x4C/0x4D full or partial banks, individual 0x40/0x49 records,
and the 0x51/0x55/0x68 payloads. A whole-bank import keeps the source slot
numbers; slotless records are assigned in file order. Append uses the trailing run of free slots and never overwrites an occupied
slot; a slot is free when its name is blank/whitespace, or exactly `Init Voice`
for a program / `Init Combi` for a combination (case-insensitive). `--cut`
drops the records that do not fit. Bank G is ROM and is never
exported, imported or written.

![Assigning imported records to destination slots](docs/screenshots/import-mapping.svg)

The sysex library uses these same shapes, not a new one: `db-import` reads them
into the local store, `db-capture` reads whole 0x4C/0x4D banks off the unit, and
`db-send` writes the selected rows as individual 0x40/0x49 dumps in id order.

The 0x51 global record has no verified write path, so a full restore leaves
it untouched and says so. Multi is an edit buffer: 0x68 can be loaded into
the edit buffer, but the unit does not store it, so the result is lost on
power-off. The 0x55 setup is backed up but is not written (unverified).

When importing Combinations, `--programs keep` imports only the Bank A records
those Combinations reference into their original slots. `--programs free`
packs those referenced records into free Bank A slots and rewrites the
Combination records to the new targets. Source programs not referenced by a
selected Combination are not imported.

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

## A catalog that does not describe your instrument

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

## How the X5D works

### Two numbers that are not the same number

Korg numbers **Bank G from 1** (`G001`–`G136`) while a Program Change counts
from 0, so `G001` goes out as program change **0**. On Bank A and the
combinations the two are equal — which is exactly why conflating them
survives casual testing. x5ded carries both and converts nowhere.

### Selecting a sound also selects its bank

The browser's **MSB**, **LSB** and **PC** columns show the actual Bank Select
CC#0/CC#32 and Program Change that Enter sends; combinations show `—` for the
Bank Select cells because they use a bare Program Change.

Enter sends Bank Select (CC#0/CC#32) followed by the Program Change, per the
Owner's Manual: Bank A is CC#0=0/CC#32=0 with PC 0-99, Bank G melodic is
CC#0=56 with PC 0-127, and the drum kits G129-136 are CC#0=62 with the
manual's drum program numbers (0, 16, 25, 32, 40, 64, 24, 48). A freshly
powered X5D still sits in Bank G whatever a sequencer sends, so "my sequencer
only ever plays GM sounds" remains the expected behaviour of an untouched
unit — but Enter now switches banks explicitly.

## Development checks

```sh
make check        # ruff, mypy, pytest, pip-audit, vulture, deptry, detect-secrets
make test         # pytest with coverage, term-missing
make hardware-test  # read-only tests against a real X5D/X5DR (opt-in)
make hardware-write-test  # opt-in write probe; A99/C99, restores
make screenshots  # capture the demo screens into docs/screenshots/
```

`git commit` runs the same lint, type and secret checks through pre-commit.
CI runs `make check` on Linux, macOS and Windows for Python 3.11–3.13; it never
runs the hardware tests. `make hardware-test` is read-only and silent, and
skips with a reason when no unit is attached. `make hardware-write-test` is
opt-in twice (`--hardware` and `X5DED_HW_WRITE=1`), writes only A99 and C99,
and restores the original bytes in `finally`.

What is suppressed and why, the optional `cairosvg` converter, and the
detect-secrets trap are in [docs/QUALITY_CHECKS.md](docs/QUALITY_CHECKS.md).

## Technical notes

### How the dump format was worked out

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

### Dumps x5ded cannot ask for

Bank A, the combinations and both Multi dumps are requested, and work.

The Multi setup is a routing table for sixteen MIDI channels rather than a
sound, but the browser has a live Multi pane (`m`) for editing it. It is
also reachable from Python:

```python
from x5.bridge import X5Bridge

setup = X5Bridge.connect().multi_setup()  # read-only, silent
```

Two further dumps are documented but not implemented: **drums** (`0D 00`).
A drum kit is a bank of sounds and would fit the browser. The global dump
(`0E 00`) is read for the full backup and restore report, but has no
verified write path.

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

### Writing, and why the editor stops where it does

The write sequence is documented in
[docs/WRITE_PROTOCOL.md](docs/WRITE_PROTOCOL.md): a parameter dump loads the
edit buffer, a write request stores it, and the unit answers with an ACK or a
refusal. The shipped write path uses `0x40`/`0x11` for programs and
`0x49`/`0x1A` for combinations, preceded by a Mode Change to the matching
edit mode and followed by a read-back. The Multi `0x55`/`0x68` messages load
the edit buffer only; the X5DR does not store Multi setups.

The program parameter numbers were verified by a `0x41` edit-buffer scan:
[docs/PARAMETER_NUMBERS.md](docs/PARAMETER_NUMBERS.md) and
`x5/param_change.py`. Parameters 0–162 map to offsets; 152 are editable, 11
are read-only (8 shared-byte fields, 1 fourteen-bit LSB, and 2 multi-byte),
and 163 was refused.

The combination scan is in `x5/combination_change.py`: 93 editable, 55
unresolved read-only and 5 multi-byte. The Multi editor is in
`x5/multi_change.py`; parameter numbers 0–127 are mapped, 128–143 are
aliases, 144–162 did not change, and 163 was refused. Multi writes use the
`0x68` edit buffer only and are lost on power-off. The FX block layout and
verified rows are in `docs/EFFECTS.md` and `x5/effects.py`.

The probe tools never send `0x11` or `0x1A`; they cannot store. A guessed
offset is a corrupted patch, and a backup is a safety net, not a substitute
for knowing the byte.

## Licence

GPL-2.0-or-later. See [LICENSE](LICENSE) for the copyright notice and
third-party attributions, and [COPYING](COPYING) for the licence text.

Not affiliated with KORG INC.

---

## AI assistance & human authorship

x5ded was built by its human author together with AI assistance. The
**ideas, the project vision, and every feature** came from the human author;
AI assisted with **writing the code and analyzing the binary formats**.
Crucially, the **reverse engineering rests on hands-on human work** — all
testing and verification on real hardware, creating the reference images and
banks on those instruments (bank dumps, SysEx probes), and aural A/B
comparison of presets — which is what makes the results correct.
Full account in [DISCLAIMER.md](DISCLAIMER.md).

## Support this project

x5ded is free software and always will be. Nothing is behind a paywall, no
feature is withheld, and none of what follows changes that.

But if it has been useful — if it saved you an evening of mapping zones
by hand, or got a library onto a machine that had no way of reading it, or
**best of all, if it has your vintage instrument switched on and in use more
often than it was, and you are having more fun with it** — then please
consider supporting the work.

**Because here is what it has actually cost:**

- **Real machines on a real bench.** Much of what these tools know about these
  formats was measured on hardware rather than read anywhere, because for most
  of it there is nowhere to read it. That needs the machines — the instruments
  themselves — and it puts hours of wear on hardware that has been locked up
  and recovered more than once in the course of it. Some of these instruments
  were bought specifically to add and verify a format; the others were already
  here, because the person doing this is a vintage instrument enthusiast first
  and the projects exist because the instruments were in the room.
- **Dozens — realistically hundreds — of hours of human time.** Format
  reverse-engineering is slow: measure, be wrong, measure again. A single
  parameter law in this project's notes can represent an evening at the bench.
- **AI assistance, which is a paid service**, used heavily throughout and not
  cheap at this volume.

**This is support, not a donation — and the distinction is a legal one, not a
turn of phrase.** The maintainer is based in Germany, where payments like
these are *not* `Spenden` in the tax sense: they count as **taxable income**
for the recipient and are **not tax-deductible** for the giver. So this
section is titled *Support*, deliberately, and no receipt for tax purposes can
be issued. (That is a statement of how it is handled here, not tax advice.)

If the project saved you the work, you can support it through
**[GitHub Sponsors](https://github.com/sponsors/lentferj)** — the *Sponsor*
button at the top of the repository. Payment is handled entirely by GitHub and
Stripe, so bank and tax details are never handed to the person paying.

**Support is not expected, and it is not the only currency.**

- **Bug reports** — ideally with the bank, preset or disk image that produced
  them. A tool's failures are usually specific to one file rather than
  general, and without that file they are very hard to reproduce.
- **Confirmations from hardware that is not on this bench**, which matters
  more here than for a single-machine tool. These tools write for whole
  *families* of instruments, and the bench holds only a subset. Whether a
  variant accepts what we write is genuinely unknown, and several notes say
  "on this unit" for that reason. A "loads fine here too", or a "no, mine
  refuses it", is worth a great deal.
- **Corrections to the reverse-engineering notes.** The wrong turns are
  recorded next to the findings in `docs/RESOLUTION_NOTES.md` — retractions
  included, because a finding that was withdrawn is as useful as one that
  stood. If any of it is wrong in a way that is still costing someone time,
  saying so improves the record.
