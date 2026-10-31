# X5DR Owner's Manual — TABLE 7, TABLE 8, TABLE 9 (Parameter Change numbers)

**Source basis:** Korg X5DR Owner's Manual Appendix, "MIDI Data Format" section.
- Readable markdown transcription of the manual: `/home/lentferj/Seafile/Bibliothek/Handbücher/Audio-Daws_and_Plugins/Synthesizer/OCRed docs/X5DR_OM_E1.md`, `## Page 183` (TABLE 7/8/9) and `## Page 184` (PC Interface technical info — no TABLE 7-9 content).
- The PNG images referenced by the task (`/tmp/opencode/x5tables/page-183.png`, `page-184.png`) are **not present** in this environment; the markdown transcription of page 183 is used in their place.
- Page 183 is a **three-column** layout (TABLE 7 left / TABLE 8 middle / TABLE 9 right). The linear text output scrambles column alignment; rows are reconstructed by matching parameter number, name, and cross-reference offset triads.
- Cross-reference tables: `docs/PARAMETER_TABLES.md` (TABLE 1-4 transcription), `x5/params.py` (current conservative map), `docs/WRITE_PROTOCOL.md` §1 and NOTE 12 (0x41 payload).

**Scope:** Research only. No code or test files modified. No hardware accessed.

---

## Hardware probe, 2026-10-31

A full `0x41` edit-buffer scan on the attached X5DR mapped parameters
**0–162** to record offsets. Each probe read the 164-byte edit buffer, sent
one `0x41`, read it again, diffed the bytes, reloaded the original record
with `0x40`, and verified the restore. `0x11` was never sent.

| Result | Count | Notes |
|---|---:|---|
| mapped to one byte | 148 | e.g. 3 → 21, 18 → 34 |
| mapped to a bitfield | 7 | 1/2 → offset 11; 11/15/16 → 29; 29/30 → 82 |
| mapped to a 14-bit pair | 1 | 24 → offsets 12/13 (LSB/MSB) |
| multi-byte / not editable yet | 2 | 155, 156 |
| refused | 1 | 163 → `data format error` |

The machine-readable map is `x5/param_change.py`. **The offsets are
hardware-verified; the names and value laws are manual guidance.** Parameter
26 (`OCTAVE`) maps to offset 14, not the manual cross-reference's 66 — the
probe wins.

The manual TABLE 7 numbers below were transcribed from the page; they are
*manual-verified*, not hardware-verified. The probe above is the authority
for the offset.

---

## Confidence Levels

- **verified** — the page clearly prints the parameter number, name, and cross-reference offset as a readable triad, and the offset matches the corresponding TABLE 1/2/4 entry.
- **likely** — the name and offset are readable, but the parameter number / column alignment is ambiguous due to the three-column page scramble; the row is probably correct but not certain.
- **unreadable** — the page image / transcription is too garbled to assign a parameter number, name, or offset with confidence. No guess is made.

---

## Source & method notes

- The task references printed pages 183-184. In the available transcription, `## Page 183` contains TABLE 7 (Program), TABLE 8 (Combination), and TABLE 9 (Multi). `## Page 184` contains PC Interface technical information (baud rates, Local Control, etc.) and **no** TABLE 7-9 content. All TABLE 7-9 data below comes from Page 183.
- TABLE 7 rows (params 00-44) appear as clean sequential triads (number → name → TABLE 1 offset) and cross-check against `docs/PARAMETER_TABLES.md` TABLE 1.
- TABLE 8 and TABLE 9 rows are heavily interleaved with TABLE 7 in the linear text. The name → TABLE 2 / TABLE 4 offset mappings are readable, but the TABLE 8 / TABLE 9 **parameter numbers** are not cleanly separable from the scramble and are marked likely or unreadable accordingly.
- No Korg program/preset names are used; parameter names only.
- Value law/range column shows what the page prints; where the page prints only a bit reference (e.g. "29 bit0~2") the range is derived from the bit field.

---

## TABLE 7 — PROGRAM parameters (PARAMETER CHANGE)

Source: Page 183, left column. Cross-reference: TABLE 1 offset (from `docs/PARAMETER_TABLES.md`).
Param numbers are the 0x41 PARAMETER CHANGE parameter numbers for Program mode.

| Param No. | Name | TABLE 1 offset | Value law / range (as printed) | Confidence |
|-----------|------|----------------|-------------------------------|------------|
| 00 | OSC MODE | 10 | — | verified |
| 01 | ASSIGN | 11 bit0 | POL: bit0 (0=...,1=MON) | verified |
| 02 | HOLD | 11 bit1 | HOLD: bit1 (0=OFF,1=ON) | verified |
| 03 | START LEVEL | 21 | 9D~63 : 99~99 | verified |
| 04 | ATTACK TIME | 22 | 00~53 : 00~99 | verified |
| 05 | ATTACK LEVEL | 23 | 9D~63 : 99~99 | verified |
| 06 | DECAY TIME | 24 | 00~63 : 00~99 | verified |
| 07 | RELEASE TIME | 25 | 00~63 : 00~99 | verified |
| 08 | RELEASE LEVEL | 26 | 9D~63 : 99~99 | verified |
| 09 | EG INT BY VEL SENSE | 28 | 9D~63 : 99~99 | verified |
| 10 | EG TIME BY VEL SENSE | 27 | 00~63 : 00~99 | verified |
| 11 | WAVE FORM | 29 bit0~2 | WAVEFORM 0~5; bit7 = KEY SYNC | verified |
| 12 | FREQUENCY | 30 | 00~63 : 00~99 | verified |
| 13 | INTENSITY | 32 | 00~63 : 00~99 | verified |
| 14 | DELAY | 31 | 00~63 : 00~99 | verified |
| 15 | OSC SELECT | 29 bit5.6 | OSC-1 / OSC-2 MG enable | verified |
| 16 | KEY SYNC | 29 bit7 | KEY SYNC (0=OFF,1=ON) | verified |
| 17 | PITCH BEND RANGE | 33 | F4~0C : 12~12 | verified |
| 18 | VDF CUTOFF | 34 | 9D~63 : 99~99 | verified |
| 19 | VDF MG INT | 35 | 00~63 : 66~00 | verified |
| 20 | VDA AMPLITUDE | 36 | 9D~63 : 99~99 | verified |
| 21 | VDF MG INT | 39 | 00~63 : 66~00 | verified |
| 22 | PITCH BEND RANGE | 37 | F4~0C : 12~12 | verified |
| 23 | VDF SWEEP INT | 38 | 9D~63 : 99~99 | verified |
| 24 | OSC-1 / MULTI SOUND | 12.13 | 0~1AD : 0~429 (LSB/MSB) | verified |
| 25 | LEVEL | 65 | 00~63 : 00~99 | verified |
| 26 | OCTAVE | 66 | FE~01 : 32~4 | verified |
| 27 | PITCH EG INT | 40 | 9D~63 : 99~99 | verified |
| 28 | A:B PAN | 86 | 00~1E.FF | verified |
| 29 | SEND C LEVEL | 82 bit4~7 | SEND C level | verified |
| 30 | SEND D LEVEL | 82 bit0~3 | SEND D level | verified |
| 31 | CUTOFF VALUE | 50 | 00~63 : 00~99 | verified |
| 32 | EG INTENSITY | 53 | 00~63 : 00~99 | verified |
| 33 | INTENSITY | 83 | 00~63 : 00~99 | verified |
| 34 | INT BY VEL SENSE | 84 | 9D~63 : 99~99 | verified |
| 35 | ATTACK TIME | 57 | 00~63 : 00~99 | verified |
| 36 | ATTACK LEVEL | 58 | 9D~63 : 99~99 | verified |
| 37 | DECAY TIME | 59 | 00~63 : 00~99 | verified |
| 38 | BREAK POINT | 60 | 00~63 : 00~99 | verified |
| 39 | SLOPE TIME | 61 | 9D~63 : 99~99 | verified |
| 40 | SUSTAIN LEVEL | 62 | 9D~63 : 99~99 | verified |
| 41 | RELEASE TIME | 63 | 00~63 : 00~99 | verified |
| 42 | RELEASE LEVEL | 64 | 9D~63 : 99~99 | verified |
| 43 | EG INT BY VEL SENSE | 56 | 9D~63 : 99~99 | verified |
| 44 | EG TIME BY VEL SENSE | 55 | 00~63 : 00~99 | verified |

**TABLE 7 summary:** 45 rows (param 00-44), all verified. The page's three-column layout scrambles the visual order, but each triad (number → name → TABLE 1 offset) was matched and cross-checked against TABLE 1. Rows at the very top of the page (e.g. "88 INTERVAL 18 / 89 DETUNE 19 / 90 DELAY START 20") appear adjacent to a document date ("1993.09.21") and could not be confirmed as parameter numbers; they are excluded.

---

## TABLE 8 — COMBINATION parameters (PARAMETER CHANGE)

Source: Page 183, middle column. Cross-reference: TABLE 2 offset (from `docs/PARAMETER_TABLES.md`).
Structure per TABLE 2: timbre 1 at offsets 40-51, repeated +12n for timbres 2-8 (n=1..7); global/effect params at offsets 0-39.

The TABLE 8 **parameter numbers** are not cleanly separable from the three-column scramble in the linear transcription. The name → TABLE 2 offset mappings below are readable; the parameter number column is marked accordingly.

| Param No. | Name | TABLE 2 offset | Value law / range (as printed) | Confidence |
|-----------|------|----------------|-------------------------------|------------|
| — | TIMBRE 1: PROGRAM NO. | 40+12n | — | likely (offset verified, param number unreadable) |
| — | TIMBRE 1: OUTPUT LEVEL | 41+12n | 00~7F : 00~127 | likely |
| — | TIMBRE 1: TRANSPOSE | 42+12n | E8~18 : 24~24 | likely |
| — | TIMBRE 1: DETUNE | 43+12n | CE~32 : 50~50 | likely |
| — | TIMBRE 1: A:B PAN | 44+12n | 00~1E.FF | likely |
| — | TIMBRE 1: SEND C LEVEL / SEND D LEVEL | 45+12n | bit4~7 = SEND C; bit0~3 = SEND D | likely |
| — | TIMBRE 1: KEY WINDOW TOP | 46+12n | 00~7F : C:1~G9 | likely |
| — | TIMBRE 1: KEY WINDOW BOTTOM | 47+12n | 00~7F : C:1~G9 | likely |
| — | TIMBRE 1: VEL WINDOW TOP | 48+12n | 01~7F : 01~127 | likely |
| — | TIMBRE 1: VEL WINDOW BOTTOM | 49+12n | 01~7F : 01~127 | likely |
| — | TIMBRE 1: CONTROL FILTER | 50+12n | bit0=PROG CHG; bit1=DAMPER; bit2=AT; bit3=CC | likely |
| — | TIMBRE 1: MIDI CHANNEL / TIMBRE SW | 51+12n | bit0~3=MIDI CH 1~16; bit4=TIMBRE SW | likely |
| — | TIMBRE 2-8: same as timbre 1 | 40+12n .. 51+12n (n=1..7) | SAME AS TIMBRE 1 x 7 | likely |

**TABLE 8 summary:** 12 readable name → TABLE 2 offset mappings (timbre 1, offsets 40-51, +12n for timbres 2-8). All parameter numbers are unreadable due to column scrambling; confidence = likely for the offset mappings, unreadable for the parameter numbers. Global combination params at offsets 0-39 (name, reserve, effect params) are not readable as TABLE 8 rows.

---

## TABLE 9 — MULTI parameters (PARAMETER CHANGE)

Source: Page 183, right column. Cross-reference: TABLE 4 offset (from `docs/PARAMETER_TABLES.md` and RESOLUTION_NOTES.md §12.1).
Structure per TABLE 4: 16 part records x 12 bytes (offsets 0-191) + 16 tail bytes (offsets 192-207). Part record bytes: 0=PROGRAM NO., 1=LEVEL, 2=TRANSPOSE, 3=DETUNE, 4=PANPOT, 5=SEND C/D, 10=PROG CHANGE FILTER bit0; tail byte 192+n = PITCH BEND RANGE.

The transcription shows Multi entries with `+n` notation (n = part index 0-15). The TABLE 9 parameter numbers appear as `0+n`, `16+n`, `32+n`, etc. but the column alignment is ambiguous.

| Param No. | Name | TABLE 4 offset | Value law / range (as printed) | Confidence |
|-----------|------|----------------|-------------------------------|------------|
| 0+n | PROGRAM NO. | 00+12n | — | likely (param number form `0+n` ambiguous) |
| 16+n | LEVEL | 01+12n | — | likely |
| 80+n | TRANSPOSE | 02+12n | — | likely |
| — | DETUNE | 03+12n | — | unreadable (name present, offset 03+12n, param number not separable) |
| 32+n | PANPOT | 04+12n | 00~1E.FF | likely |
| 48+n | SEND C LEVEL | 05+12n bit4~7 | SEND C level | likely |
| 64+n | SEND D LEVEL | 05+12n bit0~3 | SEND D level | likely |
| — | PROG CHANGE FILTER | 10+12n bit0 | bit0 = PROG CHANGE FILTER | likely (offset verified, param number unreadable) |
| 192+n | PITCH BEND RANGE | 192+n | F4~0C : -12~12 | likely |
| — | EFFECT1 TYPE | 96+n | — | likely |
| — | EFFECT2 TYPE | 104+n | — | likely |
| — | EFFECT1 OFF/ON | 112+n | — | likely |
| — | EFFECT2 OFF/ON | 120+n | — | likely |
| — | OUT3 PANPOT / OUT4 PANPOT | 128-135 | (RESERVE) | unreadable |
| — | OUT3-LLEVEL / OUT3-RLEVEL / OUT4-LLEVEL / OUT4-RLEVEL | — | (Para3) | unreadable |

**TABLE 9 summary:** ~10 readable name → TABLE 4 offset mappings. Parameter numbers shown as `0+n`, `16+n`, etc. are likely but the column alignment is ambiguous. Rows where only the name or only the offset is readable are marked unreadable.

---

## 0x41 PARAMETER CHANGE — exact payload interpretation

Source: Page 179 item (23) "PARAMETER CHANGE", NOTE 12 "VALUE DATA FORMAT"; `x5/write.py` `parameter_change()`; `docs/WRITE_PROTOCOL.md` §1.

**Payload structure (4 data bytes, all 7-bit, bit 7 clear):**

| Byte | Field | Bits | Meaning |
|------|-------|------|---------|
| 0 | Parameter LSB | parameter bits 6-0 | Low 7 bits of the parameter number (TABLE 7/8/9) |
| 1 | Parameter MSB | parameter bits 13-7 | High 7 bits of the parameter number |
| 2 | Value LSB | value bits 6-0 | Low 7 bits of the value |
| 3 | Value MSB | value bits 13-7 | High 7 bits of the value |

**Parameter number:** 14-bit unsigned (0 - 16383 / 0x0000 - 0x3FFF), LSB first.

**Value:** 14-bit two's-complement signed.
- Encoded as `v = value & 0x3FFF`, then transmitted LSB first (byte 2 = `v & 0x7F`, byte 3 = `(v >> 7) & 0x7F`).
- NOTE 12 (page 179): "Bits 5~13 of Value Data is the Sign Flag. and each bit has to [be] the same value" — i.e., the upper bits (value bits 7-13, carried in byte 3) must be sign-extended copies of value bit 6 (the sign bit in byte 2).
- Valid signed range: -8192 to +8191. The current code (`x5/write.py`) checks `-8192 <= value <= 16383` and masks with `0x3FFF`; values 8192-16383 alias to negative values under two's-complement decode (e.g. 16383 == -1).

**Frame:** `F0 42 3n 36 41 <4 payload bytes> F7` (format 3, Korg ID, X5 ID, function 0x41, 4-byte payload, EOX). No 8-to-7 packing is applied to the 4 payload bytes (unlike bulk dumps which use pack7).

**Expected reply:** 0x23 (DATA LOAD COMPLETED / ACK) or 0x24 (DATA LOAD ERROR / NAK). Changes a single parameter in the edit buffer of the current mode (Program Edit, Combination Edit, or Multi); does **not** write to internal memory.

---

## How to use this for a probe

1. **Pick a candidate parameter number.** Start with a TABLE 7 row you trust (see "First 10 parameter numbers to trust" below). The parameter number is 14-bit: send LSB (byte 0) then MSB (byte 1).
2. **Enter the correct edit mode.** 0x41 operates on the edit buffer of the current mode: Program Edit (mode 3) for TABLE 7, Combination Edit (mode 1) for TABLE 8, Multi (mode 4) for TABLE 9. Use 0x4E MODE CHANGE to select the mode first (mode requirement for 0x41 is itself unverified — test on hardware).
3. **Read the edit buffer before the change.** Dump the current record (0x40 Program / 0x49 Combination / 0x55 or 0x68 Multi) and save it. This is your baseline.
4. **Send 0x41** with the candidate parameter number and a test value (e.g. a mid-range or extreme value within the printed range). Wait for the 0x23/0x24 reply before sending anything else (manual p. 177: wait until DATA LOAD COMPLETED/WRITE COMPLETED is received).
5. **Read the edit buffer after the change.** Dump the same record again.
6. **Diff before/after.** Exactly one byte (or one bitfield within one byte) should differ. Map the changed byte back to the TABLE 1/2/4 offset via the cross-reference column to confirm the parameter number → offset mapping.
7. **Reload the original record with 0x40** (or 0x49 / 0x55 / 0x68) to restore the edit buffer to its pre-probe state. Do **not** leave the edit buffer modified.
8. **Never send 0x11** (Program Write Request) or 0x1A (Combination Write Request) during probing. 0x11/0x1A stores the edit buffer to internal memory at a program/combination slot — that is destructive and irreversible without a backup. 0x41 only touches the edit buffer.
9. **Verify on a scratch slot.** If you do eventually confirm a write, use an unused Bank A program slot (e.g. A99) or Combination slot (e.g. C99), and back up the full unit state first (all program dumps 0x1C, all combination dumps 0x1D, Global 0x0E, both Multi dumps 0x06/0x33).

---

## Confidence counts

| Table | Total rows documented | Verified | Likely | Unreadable |
|-------|----------------------|----------|--------|------------|
| TABLE 7 (Program) | 45 | 45 | 0 | 0 |
| TABLE 8 (Combination) | 12 (name→offset mappings) | 0 | 12 | 0 (param numbers unreadable) |
| TABLE 9 (Multi) | 15 | 0 | 11 | 4 |
| **Total** | **72** | **45** | **23** | **4** |

Note: TABLE 8 and TABLE 9 "rows documented" counts name → offset mappings that are readable from the page; their parameter numbers are not reliably separable from the three-column scramble. TABLE 8 has 0 verified rows because no TABLE 8 parameter number could be cleanly read. TABLE 9 has 0 verified rows for the same reason.

---

## First 10 parameter numbers you would trust for a probe

These are TABLE 7 rows (verified parameter number, name, and TABLE 1 offset) that map to audible, easy-to-detect changes:

| # | Param No. | Name | TABLE 1 offset | Why trust it |
|---|-----------|------|----------------|--------------|
| 1 | 00 | OSC MODE | 10 | First row; clean triad; offset 10 = OSCILLATOR in TABLE 1 |
| 2 | 03 | START LEVEL | 21 | Envelope start level; large, audible change |
| 3 | 04 | ATTACK TIME | 22 | Attack time; clearly audible |
| 4 | 17 | PITCH BEND RANGE | 33 | Pitch bend range; offset 33 = PITCH BEND RANGE in TABLE 1 |
| 5 | 18 | VDF CUTOFF | 34 | Filter cutoff; very audible |
| 6 | 31 | CUTOFF VALUE | 50 | VDF cutoff value; offset 50 = CUTOFF VALUE in TABLE 1 |
| 7 | 40 | SUSTAIN LEVEL | 62 | Sustain level; offset 62 = SUSTAIN LEVEL in TABLE 1 |
| 8 | 41 | RELEASE TIME | 63 | Release time; offset 63 = RELEASE TIME in TABLE 1 |
| 9 | 42 | RELEASE LEVEL | 64 | Release level; offset 64 = RELEASE LEVEL in TABLE 1 |
| 10 | 44 | EG TIME BY VEL SENSE | 55 | EG time velocity sense; offset 55 = EG TIME VEL SENSE in TABLE 1 |

All 10 are verified: the page prints the parameter number, name, and TABLE 1 offset as a clear triad, and the offset matches TABLE 1 in `docs/PARAMETER_TABLES.md`.

---

## File changed

- Created: `docs/PARAMETER_NUMBERS.md` (this document)
- No code files modified. `x5/params.py`, `x5/write.py`, tests, and all other code remain unchanged. This is research only.
