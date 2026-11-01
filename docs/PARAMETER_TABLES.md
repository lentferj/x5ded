# X5DR Owner's Manual Parameter Tables (TABLE 1-4)

Transcribed from rendered page images of the X5DR Owner's Manual Appendix,
MIDI Data Format section, printed pages 180-184.

## Source Materials

| Source | File | Contents |
|--------|------|----------|
| Page images | `/tmp/opencode/x5tables/page-180.png` through `page-184.png` | Manual pages 180-184, TABLE 1-4 and NOTE 2-7 layouts |
| Captured records | `/home/lentferj/temp/x5dr-backup/20261030-180508/records.json` | Bank A (100 x 164-byte programs), Bank C (100 x 136-byte combinations) |
| Unit state | `/home/lentferj/temp/x5dr-backup/20261030-142458/unit-state.json` | Multi 0x68 parts (16 x 12 bytes) and 16-byte tail; Multi 0x55 payload |
| Current map | `x5/params.py` | Conservative field map (names and offsets) |

> **Write gate:** program parameter numbers 0–162 and 153 combination
> numbers were verified by safe `0x41` edit-buffer probes
> (`docs/PARAMETER_NUMBERS.md`, `x5/param_change.py`,
> `x5/combination_change.py`). Offsets are hardware-verified; names and
> value ranges here are manual guidance. The shipped editor covers Bank A
> and Bank C; the Multi editor covers the verified part fields in
> `x5/multi_change.py` and writes the live edit buffer only. Shared-byte,
> multi-byte and effect rows without a verified law stay read-only.

## Confidence Levels

- **verified** — parameter name, offset, width, and range read from the manual AND cross-checked against captured hardware records.
- **likely** — parameter name, offset, width, and range read from the manual (or from the manual's cross-reference tables on page 183), but not independently cross-checked against captured records for every field.
- **unreadable** — the page image is too garbled/ambiguous to assign a name, offset, width, or meaning. No guess is made.

> Note on OCR artifacts: several parameter names in the manual show OCR-style misreads in the page images (e.g. "SIART" for "START", "LEYEL" for "LEVEL", "TAYE" for "WAVE", "HOD" for "MOD"). Where the intended spelling is unambiguous, the corrected spelling is used and the original image reading is noted. Where it is ambiguous, the field is marked unreadable.

---

## Cross-checks Performed

| # | Field | Offset | Width | Source | Result |
|---|-------|--------|-------|--------|--------|
| 1 | Program name | 0 | 10 bytes | Bank A records 0 and 1 | **Pass** — decodes as non-blank ASCII; structurally matches the captured names |
| 2 | Combination name | 0 | 10 bytes | Bank C record 0 | **Pass** — decodes as non-blank ASCII; structurally matches the captured name |
| 3 | Multi channel/switch | byte 11 of each 12-byte part | 1 byte | TABLE 4: bits 0-3 MIDI CH (1-16), bit 4 TRACK SW (0=ON,1=OFF) | **Pass** — validated (bits 5-7 clear); parts ordered by position |

No Korg program/preset names appear in this document. Parameter names from the manual are used only.

---

## TABLE 1 — PROGRAM PARAMETERS (164 bytes, offsets 0-163)

Source: page 180, left and middle columns. Each row is 1 byte wide unless noted.

| Offset | Width | Name | Value range / encoding | Confidence |
|--------|-------|------|------------------------|------------|
| 0 | 10 | PROGRAM NAME | ASCII, 20~7F (space-padded) | **verified** (Bank A cross-check) |
| 10 | 1 | OSCILLATOR | 01~02 (#1) | likely |
| 11 | 1 | ASSIGN | bit0 = POL (0=...,1=MON); bit1 = HOLD (0=OFF,1=ON) | likely |
| 12 | 1 | OSC-1 / M.D.SOUND (LSB) | 0~1AD : 0~429 | likely |
| 13 | 1 | OSC-1 M.D.SOUND (MSB) | (#2) | likely |
| 14 | 1 | OSC-1 OCTAVE | FE~01 : 32~4 | likely |
| 15 | 1 | OSC-2 / M.D.SOUND (LSB) | 0~1AD : 0~429 | likely |
| 16 | 1 | OSC-2 MULT SOUND (MSB) | FE~01 : 32~4 | likely |
| 17 | 1 | OSC-2 OCTAVE | FE~01 : 32~4 | likely |
| 18 | 1 | INTERVAL | F4~0C : 12~12 | likely |
| 19 | 1 | DETUNE | CE~32 : 50~50 | likely |
| 20 | 1 | DELAY START | 00~63 : 00~99 | likely |
| 21 | 1 | START LEVEL (image: "SIART LEVEL") | 9D~63 : 99~99 | likely |
| 22 | 1 | ATTACK TIME | 00~53 : 00~99 | likely |
| 23 | 1 | ATTACK LEVEL | 9D~63 : 99~99 | likely |
| 24 | 1 | DECAY TIME | 00~63 : 00~99 | likely |
| 25 | 1 | RELEASE TIME | 00~63 : 00~99 | likely |
| 26 | 1 | RELEASE LEVEL | 9D~63 : 99~99 | likely |
| 27 | 1 | TIME VELOCITY SENSE | 9D~63 : 99~99 | likely |
| 28 | 1 | LEVEL VELOCITY SENSE (image: "LEYEL VELOCITY SENSE") | 9D~63 : 99~99 | likely |
| 29 | 1 | OSC-1 MG ENABLE / OSC-2 MG ENABLE / KEY SYNC | bit5 = MG1 (0=OFF,1=ON); bit6 = MG2 (0=OFF,1=ON); bit7 = KEY SYNC (0=OFF,1=ON) | likely |
| 30 | 1 | FREQUENCY | 00~63 : 00~99 | likely |
| 31 | 1 | DELAY | 00~63 : 00~99 | likely |
| 32 | 1 | INTENSITY | 00~63 : 00~99 | likely |
| 33 | 1 | PITCH BEND RANGE | F4~0C : 12~12 | likely |
| 34 | 1 | VDF CUTOFF | 9D~63 : 99~99 | likely |
| 35 | 1 | VDF MG INT | 00~63 : 66~00 | likely |
| 36 | 1 | VDA AMPLITUDE | 9D~63 : 99~99 | likely |
| 37 | 1 | PITCH BEND RANGE | F4~0C : 12~12 | likely |
| 38 | 1 | VDF SWEEP INT | 9D~63 : 99~99 | likely |
| 39 | 1 | VDF HG INT | 00~63 : 00~99 | likely |
| 40 | 1 | PITCH EG INT | 9D~63 : 99~99 | likely |
| 41 | 1 | WAVE FORM (image: "TAYE. FORM") / KEY SYNC | bit0~2 = WAVEFORM (0~5); bit7 = KEY SYNC (0=OFF,1=ON) | likely |
| 42 | 1 | FREQUENCY | 00~63 : 00~99 | likely |
| 43 | 1 | DELAY | 00~63 : 00~99 | likely |
| 44 | 1 | FADE IN | 00~63 : 00~99 | likely |
| 45 | 1 | INTENSITY | 00~63 : 00~99 | likely |
| 46 | 1 | FREQ MOD BY XBD TRK | 9D~63 : 99~99 | likely |
| 47 | 1 | INTENSITY MOD BY AT (image: "INTENSITY HOD BY AT") | 00~53 : 00~99 | likely |
| 48 | 1 | INTENSITY MOD BY MW | 00~63 : 00~99 | likely |
| 49 | 1 | FREQ MOD BY AT+MW | 00~09 : 0~9 | likely |
| 50 | 1 | CUTOFF VALUE | 00~63 : 00~99 | likely |
| 51 | 1 | KBD TRACK KEY | 00~7F : C:1~69 | likely |
| 52 | 1 | CUTOFF KBD TRACK | 9D~63 : 99~99 | likely |
| 53 | 1 | EG INTENSITY | 00~63 : 00~99 | likely |
| 54 | 1 | EG TIME KBD TRACK | 00~63 : 00~99 | likely |
| 55 | 1 | EG TIME VEL SENSE | 00~63 : 00~99 | likely |
| 56 | 1 | EG INT VEL SENSE | 9D~63 : 99~99 | likely |
| 57 | 1 | ATTACK TIME | 00~63 : 00~99 | likely |
| 58 | 1 | ATTACK LEVEL | 9D~63 : 99~99 | likely |
| 59 | 1 | DECAY TIME | 00~63 : 00~99 | likely |
| 60 | 1 | BREAK POINT | 00~63 : 00~99 | likely |
| 61 | 1 | SLOPE TIME | 9D~63 : 99~99 | likely |
| 62 | 1 | SUSTAIN LEVEL | 9D~63 : 99~99 | likely |
| 63 | 1 | RELEASE TIME | 00~63 : 00~99 | likely |
| 64 | 1 | RELEASE LEVEL | 9D~63 : 99~99 | likely |
| 65 | 1 | OSCILLATOR LEVEL | 00~63 : 00~99 | likely |
| 66 | 1 | KBD TRACK KEY | 00~7F : C:1~69 | likely |
| 67 | 1 | AMP KBD TRACK INT | 9D~63 : 99~99 | likely |
| 68 | 1 | AMP VELOCITY SENSE | 9D~63 : 99~99 | likely |
| 69 | 1 | EG TIME KBD TRACK | 00~63 : 00~99 | likely |
| 70 | 1 | EG TIME VEL SENSE | 00~63 : 00~99 | likely |
| 71 | 1 | ATTACK TIME | 00~63 : 00~99 | likely |
| 72 | 1 | ATTACK LEVEL | 00~63 : 00~99 | likely |
| 73 | 1 | DECAY TIME | 00~63 : 00~99 | likely |
| 74 | 1 | BREAK POINT | 00~63 : 00~99 | likely |
| 75 | 1 | SLOPE TIME | 00~63 : 00~99 | likely |
| 76 | 1 | SUSTAIN LEVEL | 00~63 : 0~99 | likely |
| 77 | 1 | RELEASE TIME | 00~63 : 66~00 | likely |
| 78 | 1 | F EG TIME K.T SW&POL | bit0~7 (*4) | likely |
| 79 | 1 | F EG TIME VEL SW&POL | bit0~7 (*4) | likely |
| 80 | 1 | A EG TIME K.T SW&POL | bit0~7 (*4) | likely |
| 81 | 1 | A EG TIME VEL SWBPOL | bit0~7 | likely |
| 82 | 1 | SEND D LEVEL / SEND C LEVEL | bit0~3 = SEND D (0~-1); bit4~7 = SEND C (~-9) | likely |
| 83 | 1 | INTENSITY | 00~63 : 00~99 | likely |
| 84 | 1 | VELOCITY SENSE | 9D~63 : 99~99 | likely |
| 85 | 1 | F-1,A-1 KBD TRACK MODE | (#5) | likely |
| 86 | 1 | LA:B PAN | 00~1E.FF | likely |
| 87 | 1 | OSC-2 PARAMETERS | SAME AS OSC-1 (40~86) | likely |
| 88-132 | 45 | — | not readable in page image | **unreadable** |
| 133 | 1 | (RESERVE) | 00 | likely |
| 134-163 | 30 | EFFECT PARAMETERS | *11 (effect parameter sub-structure; individual byte meanings not readable) | likely |

**TABLE 1 summary:** 1 verified (name), 109 likely, 45 unreadable (offsets 88-132).

---

## TABLE 2 — COMBINATION PARAMETERS (136 bytes, offsets 0-135)

Source: page 180, right column. Each row is 1 byte wide unless noted.

| Offset | Width | Name | Value range / encoding | Confidence |
|--------|-------|------|------------------------|------------|
| 0 | 10 | COMBINATION NAME | ASCII, 20~7F (space-padded) | **verified** (Bank C cross-check) |
| 10 | 1 | (RESERVE) | 00 | likely |
| 11-39 | 29 | EFFECT PARAMETERS | *11 (effect parameter sub-structure) | likely |
| 40 | 1 | TIMBRE 1: PROGRAM NO. | — | likely |
| 41 | 1 | TIMBRE 1: OUTPUT LEVEL | 00~7F : 00~127 | likely |
| 42 | 1 | TIMBRE 1: TRANSPOSE | E8~18 : 24~24 | likely |
| 43 | 1 | TIMBRE 1: DETUNE | CE~32 : 50~50 | likely |
| 44 | 1 | TIMBRE 1: A:B PAN | 00~1E.FF | likely |
| 45 | 1 | TIMBRE 1: SEND D LEVEL / SEND C LEVEL | bit0~3 = SEND D (0~9,PRG); bit4~7 = SEND C (0~9,PRG) | likely |
| 46 | 1 | TIMBRE 1: KEY WINDOW TOP | 00~7F : C:1~G9 | likely |
| 47 | 1 | TIMBRE 1: KEY WINDOW BOTTOM | 00~7F : C:1~G9 | likely |
| 48 | 1 | TIMBRE 1: VEL WINDOW TOP | 01~7F : 01~127 | likely |
| 49 | 1 | TIMBRE 1: VEL WINDOW BOTTOM | 01~7F : 01~127 | likely |
| 50 | 1 | TIMBRE 1: CONTROL FILTER / others | bit0 = PROGRAM CHANGE FILTER; bit1 = DAMPER FILTER; bit2 = AFTER TOUCH FILTER; bit3 = CONTROL CHANGE FILTER (*8) | likely |
| 51 | 1 | TIMBRE 1: MIDI CHANNEL / TIMBRE SW | bit0~3 = MIDI CH (1~16); bit4 = TIMBRE SW (0=ON,1=OFF) | likely |
| 52-135 | 84 | TIMBRE 2-8 PARAMETERS | SAME AS TIMBRE 1 (40~51) x 7 | likely |

**TABLE 2 summary:** 1 verified (name), 126 likely, 0 unreadable.

> Note: Offsets 52-135 contain timbre parameters for timbres 2 through 8. Each timbre uses the same 12-byte layout as timbre 1 (offsets 40-51), repeated 7 times. Page 183's cross-reference table (TABLE 8) lists param-change numbers mapping to these offsets, confirming the 12-byte-per-timbre stride but with some ambiguity about whether offsets 128-135 of timbre 8 are reserved.

---

## TABLE 3 — MULTI SETUP (29 bytes, offsets 0-28)

Source: page 180, far right column (MULTISETUPDATA). Page 181-182 continue with effect parameter sub-detail.

| Offset | Width | Name | Value range / encoding | Confidence |
|--------|-------|------|------------------------|------------|
| 0 | 1 | EFFECT PARAMETERS | *11 (effect type number; sub-parameters detailed on pages 181-182) | likely |
| 1-28 | 28 | — | not readable in page image | **unreadable** |

**TABLE 3 summary:** 0 verified, 1 likely, 28 unreadable.

> The manual labels row 00 as "EFFECT PARAMETERS" with a cross-reference marker (*11). Pages 181-182 show the sub-parameter layout for each effect type (e.g., delay time, feedback, EQ high/low), but the mapping of TABLE 3's remaining 28 bytes to specific effect parameters is not legible in the page images.

---

## TABLE 4 — MULTI SETUP EXPANDED (208 bytes, offsets 0-207)

Structure: 16 part records x 12 bytes (offsets 0-191) + 16 tail bytes (offsets 192-207).

Source: TABLE 4 itself is not shown as a readable table on pages 180-184. Field meanings come from page 183's cross-reference table "MULTI1 PARAMETERS ... (Param No. in TABLE 4)" and from the captured 0x68 dump.

### Part record template (12 bytes, repeated for parts 0-15 at offset 12*part)

| Part byte | Width | Name | Value range / encoding | Confidence |
|-----------|-------|------|------------------------|------------|
| 0 | 1 | PROGRAM NO. | Bank A 0-99 (exposed); Bank G encoding unverified | likely (page 183 cross-ref: `00+12n`) |
| 1 | 1 | LEVEL | — | likely (page 183 cross-ref: `01+12n`) |
| 2 | 1 | TRANSPOSE | — | likely (page 183 cross-ref: `02+12n`) |
| 3 | 1 | DETUNE | — | likely (page 183 cross-ref: `03+12n`) |
| 4 | 1 | PANPOT | 00~1E.FF | likely (page 183 cross-ref: `04+12n`) |
| 5 | 1 | SEND C LEVEL / SEND D LEVEL | bit4~7 = SEND C; bit0~3 = SEND D | likely (page 183 cross-ref: `05+12n`) |
| 6-9 | 4 | — | not covered by cross-reference | **unreadable** |
| 10 | 1 | PROG CHANGE FILTER | bit0 | likely (page 183 cross-ref: `10+12n bit0`) |
| 11 | 1 | MIDI CHANNEL / TRACK SW | bit0~3 = MIDI CH (1~16, 0-15 stored); bit4 = TRACK SW (0=ON,1=OFF); bits 5-7 must be 0 | **verified** (TABLE 4) |

### Tail (16 bytes, offsets 192-207)

| Tail byte | Width | Name | Value range / encoding | Confidence |
|-----------|-------|------|------------------------|------------|
| 192+n (n=0..15) | 1 | PITCH BEND RANGE | — | likely (page 183 cross-ref: `192+n`; captured: mostly 0x02, part 9 = 0x00) |

**TABLE 4 summary:** 16 verified (MIDI channel/switch byte 11), 144 likely (8 per part x 16 + 16 tail), 64 unreadable (4 per part x 16).

> Captured 0x68 part records all share the pattern `?? 7f 00 00 ?? ?? 7f 00 7f 01 bf ??` where byte 0 is 0x00 (or 0x80 for part 9), byte 4 is 0x0F (or 0x1F for part 9), byte 5 is 0x22 (or 0xA0 for part 9), and byte 11 is the MIDI channel/switch byte (default `0x00`-`0x0F` for channels 1-16, track switch on). The tail is `02 02 02 02 02 02 02 02 00 02 02 02 02 02 02 02` (part 9 = 0x00). These captured values are consistent with the page-183 cross-reference but the manual does not label bytes 6-9 or the high bits of byte 10.

---

## Cross-Check Results

### 1. Program name (TABLE 1, offset 0, width 10) vs Bank A

| Bank A index | Hex (first 10 bytes) | Decoded |
|--------------|---------------------|---------|
| 0 | 426967537472696e6773 | non-blank ASCII |
| 1 | 526f636b204f6e212121 | non-blank ASCII |

**Result: Verified.** The name field at offset 0, width 10, is ASCII
space-padded and matches the captured Bank A records structurally. The
captured names themselves are not reproduced here.

### 2. Combination name (TABLE 2, offset 0, width 10) vs Bank C

| Bank C index | Hex (first 10 bytes) | Decoded |
|--------------|---------------------|---------|
| 0 | 536f6c6172466c617265 | non-blank ASCII |

**Result: Verified.** The name field at offset 0, width 10, matches the
captured Bank C record structurally. The captured name itself is not
reproduced here.

### 3. Multi channel/switch (TABLE 4, part byte 11) vs captured 0x68 dump

| Part | Captured byte 11 | Meaning (TABLE 4) | Match |
|------|-----------------|-------------------|-------|
| 0 | 0x00 | CH 1, TRACK SW ON | Yes |
| 1 | 0x01 | CH 2, TRACK SW ON | Yes |
| ... | ... | ... | Yes |
| 9 | 0x09 | CH 10, TRACK SW ON | Yes |
| ... | ... | ... | Yes |
| 15 | 0x0f | CH 16, TRACK SW ON | Yes |

**Result: Verified.** Byte 11 is MIDI channel/switch (bits 0-3, bit 4); bits 5-7 clear. Parts are ordered by position. On a default unit the low nibbles appear ascending, but this is not a part index.

---

## Counts Summary

| Table | Total bytes | Verified fields | Likely fields | Unreadable fields |
|-------|-------------|-----------------|---------------|-------------------|
| TABLE 1 (Program) | 164 | 1 (name, offset 0) | 109 | 45 (offsets 88-132) |
| TABLE 2 (Combination) | 136 | 1 (name, offset 0) | 126 | 0 |
| TABLE 3 (Multi Setup) | 29 | 0 | 1 (offset 0) | 28 (offsets 1-28) |
| TABLE 4 (Multi Setup Exp) | 208 | 16 (MIDI CH/TRACK SW byte 11 x16, bits 5-7 clear) | 144 | 64 (bytes 6-9 x16) |
| **Total** | **537** | **18** | **380** | **137** |

---

## What Is Verified, and What Is Not

### Safe to write (verified)

1. **Program name** (TABLE 1, offset 0, width 10) — **verified**. ASCII,
   space-padded. This is what the rename command writes.
2. **Combination name** (TABLE 2, offset 0, width 10) — **verified**. ASCII,
   space-padded. This is what the rename command writes.
3. **Multi MIDI channel/TRACK SW** (TABLE 4, part byte 11) — **verified**.
   Bits 0-3 = MIDI channel (0-15), bit 4 = TRACK SW (0=ON,1=OFF); bits 5-7
   must be clear. Parts are ordered by position, not by this byte.

### Research only, not safe to write yet

The remaining rows are marked **likely** or **unreadable**. They are a
transcription for the next research pass, not a parameter law:

- TABLE 1 parameter rows (oscillator, VDF/VDA, EG, effects) — likely, not
  cross-checked against a controlled change on the unit.
- TABLE 2 timbre rows — likely, not cross-checked.
- TABLE 3 — unreadable except offset 0.
- TABLE 4 part fields and tail — likely/unreadable.

**Do not ship a parameter editor that writes these offsets until each field
has been verified against the unit.** A wrong offset is a corrupted patch,
and "the backup can undo it" is not a substitute for knowing the byte.

### Next verification step

The safe way to promote a row is a controlled change on the front panel:
read the record, change one parameter, read it again, and confirm which byte
moved. That is a manual bench task; it is not guessed here.

---

## File Changed

- Created: `docs/PARAMETER_TABLES.md` (this document)

No code files were modified. `x5/params.py`, tests, and all other code remain unchanged. This is research only.