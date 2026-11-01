# X5D / X5DR Write-Path Protocol Reference

**Source basis:** Korg X5DR Owner's Manual Appendix "MIDI Data Format" (printed pp. 171–184), cross-checked against the original scan and the GLM re-render; the verified read path in `x5ded` (RESOLUTION_NOTES.md §§4, 9, 11); the function codes and frame format in `x5/messages.py`; the record sizes in `x5/dumps.py`; the request/ACK/NAK handling in `x5/bridge.py`.

**Scope:** Documentation only. No code, no hardware writes. Every claim below is either (a) printed in the manual with page/NOTE reference, (b) measured against a real X5DR and recorded in RESOLUTION_NOTES.md, or (c) explicitly marked *unverified – to be tested on hardware*.

---

## Status, 2026-10-30

Verified on the attached X5DR (write-path branch):

- `0x4E` mode change to Program (2) and Program Edit (3) both answered `0x23`.
- `0x40` Program Parameter Dump answered `0x23`.
- `0x11` Program Write Request answered `0x21`.
- Read-back verified; rename and exact restore verified; undo verified.
- 2026-10-31: a full `0x41` edit-buffer scan mapped program parameters
  0–162 to offsets; 155/156 are multi-byte, 163 was refused. No `0x11` was
  sent during the scan.
- 2026-10-31: `0x19` returned the 136-byte combination edit buffer as 0x49;
  a combination `0x41` scan mapped 153 parameter numbers. `0x1A` stored a
  combination on C99 in the hardware write test and the original was
  restored.

The combination write path is verified on C99 (2026-10-31). The Multi write path remains unverified: 0x68 and 0x41 were exercised only against the edit buffer, and 0x55 has never been sent.

---

## 1. Write-Side Message Table

| Code | Name | Direction | Payload (packed) | Unpacked | Expected Reply | What It Changes |
|------|------|-----------|------------------|----------|----------------|-----------------|
| **0x40** | PROGRAM PARAMETER DUMP | Host → Unit | 188 bytes | 164 bytes | 0x23 (ACK) / 0x24 (NAK) | Loads the **edit buffer**; does **not** write internal memory. Manual p. 179 (13) "Receives this message & data, save them to Edit Buffer". |
| **0x11** | PROGRAM WRITE REQUEST | Host → Unit | 2 bytes (`00 pp`) | — | 0x21 (WRITE COMPLETED) / 0x22 (WRITE ERROR) | **Stores the edit buffer to internal memory** at program `pp` (0–99). Manual p. 178 (11) "Receives this message, writes the data and transmits Func=21 or Func=22". |
| **0x49** | COMBINATION PARAMETER DUMP | Host → Unit | 156 bytes | 136 bytes | 0x23 / 0x24 | Loads the **edit buffer**; does **not** write internal memory. Manual p. 179 (15) "Receives this message & data, save to Edit Buffer". |
| **0x1A** | COMBINATION WRITE REQUEST | Host → Unit | 2 bytes (`00 pp`) | — | 0x21 / 0x22 | **Stores the edit buffer to internal memory** at combination `pp` (0–99). Manual p. 178 (12) "Receives this message, writes the data and transmits Func=21 or Func=22". |
| **0x55** | MULTI SETUP DATA DUMP | Host → Unit | 35 bytes (34 packed + 1 leading) | 29 bytes | 0x23 / 0x24 | Loads the **edit buffer only** (Multi-mode effect settings). The X5DR **does not store Multi setups** to internal memory. Manual p. 177 (17) "Receives this message & data…"; NOTE 6 (p. 180) "MULTI SETUP DATA (IN INTERNAL MEMORY) DUMP FORMAT" but the write direction only loads the buffer. |
| **0x68** | MULTI SETUP DATA(exp) DUMP | Host → Unit | 238 bytes | 208 bytes | 0x23 / 0x24 | Loads the **edit buffer only** (16 part records + 16 pitch-bend ranges). **Not stored** to internal memory. Manual p. 179 (18) "These message & data are not compatible with 05R/W… Receives this message, writes the data and transmits Func=23 or Func=24" — the "writes the data" here means into the edit buffer; no internal Multi memory exists. |
| **0x41** | PARAMETER CHANGE | Host → Unit | 4 bytes: parameter LSB, parameter MSB, value LSB, value MSB | — | 0x23 / 0x24 | Changes a single parameter **in the edit buffer** of the current mode (Program Edit, Combination Edit, or Multi). Manual p. 179 (23), NOTE 12. |
| **0x53** | DRUM KIT PARAMETER CHANGE | Host → Unit | Variable (8-byte packed groups per NOTE 12) | — | 0x23 / 0x24 | Changes a single Drum Kit parameter **in the edit buffer** (Global mode). Manual p. 180 (24). |
| **0x4E** | MODE CHANGE | Host → Unit | 2 bytes (`mode 00`) | — | 0x23 / 0x24 | Changes the unit's operating mode. Manual p. 179 (22) "Receives this message & data, changes the Mode". Mode values: 0=Combination, 1=Combination Edit, 2=Program, 3=Program Edit, 4=Multi, 5=Global (from `x5/messages.py` `Mode` enum; modes 0–4 verified on hardware 2026-10-31, Global 5 untested). |

## Bank Select on program selection (Enter)

Enter switches the unit to the matching play mode (Program Play for Bank A/G, Combination Play for combinations), then sends Control Change Bank Select before the Program Change, per the
Owner's Manual "MIDI Bank Select" table: Bank A is CC#0=0/CC#32=0 with PC
0–99; Bank G melodic (G01–G128) is CC#0=56 with PC 0–127; the drum kits
G129–G136 are CC#0=62 with drum program numbers G129:0, G130:16, G131:25,
G132:32, G133:40, G134:64, G135:24, G136:48 (transcribed exactly, including
the non-monotonic G133/G135). Combinations send a bare Program Change.

**The unit must be willing to receive Bank Select.** Global 2C MIDI FILTER
PRG set to NUM receives Program Change but ignores Bank Select (the symptom
is PC numbers landing in the current bank, e.g. drum PCs 0/16/32/48 playing
melodic G01/G17/G33/G49); set it to ENA. The X5DR also ignores both message
types while in Program Edit mode.

### Status Reply Codes (from manual pp. 176–177, 180)

| Code | Name | Meaning |
|------|------|---------|
| **0x21** | WRITE COMPLETED | Program/Combination write request succeeded (internal memory updated). |
| **0x22** | WRITE ERROR | Program/Combination write request failed (e.g., protected, invalid slot). |
| **0x23** | DATA LOAD COMPLETED (ACK) | Parameter dump, Multi dump, Parameter Change, Mode Change, etc. accepted into edit buffer. |
| **0x24** | DATA LOAD ERROR (NAK) | Data dump/change rejected (format error, length mismatch, protected). |
| **0x26** | RECEIVED DATA FORMAT ERROR | SysEx frame malformed (wrong length, bad checksum/packing). |

---

## 2. The Two-Message Write Sequence

The manual describes a **dump → write-request** pair for Programs and Combinations. The sequence is:

```
Host → Unit:  0x40  [164-byte program record, packed to 188 bytes]
Unit → Host:  0x23  (DATA LOAD COMPLETED)   or 0x24 (DATA LOAD ERROR)

Host → Unit:  0x11  [00 pp]   (pp = destination 0–99)
Unit → Host:  0x21  (WRITE COMPLETED)       or 0x22 (WRITE ERROR)
```

Same for Combinations:

```
Host → Unit:  0x49  [136-byte combination record, packed to 156 bytes]
Unit → Host:  0x23 / 0x24

Host → Unit:  0x1A  [00 pp]
Unit → Host:  0x21 / 0x22
```

### Mandatory Wait Between Messages

**Manual p. 177, footnote below the Transmit table (printed page 177):**

> "When transmits series of EX Messages to X5DR, wait until [DATA LOAD COMPLETED] or [WRITE COMPLETED] of Several Messages was received or enough time."

The unit **must** process the first message (load into edit buffer) and reply before the write request is sent. Sending the write request before the ACK/NAK arrives will result in a WRITE ERROR (0x22) or DATA LOAD ERROR (0x24) because the edit buffer does not yet contain the new data.

**Practical rule:** Wait for the reply packet (0x23/0x24 for the dump, 0x21/0x22 for the write) before sending the next message. A fixed delay is not a substitute; the manual explicitly says "wait until … was received".

### Read-Back Verification

After a successful write (0x21), the only way to confirm the internal memory changed is to **request a dump** of that slot (0x10 for current program, or 0x1C/0x1D for the full bank) and compare the name/data. The write reply (0x21) only confirms the write operation completed; it does not echo the data.

---

## 3. What Is Stored and What Is Not

| Operation | Edit Buffer | Internal Memory (Bank A / Combi) | Bank G (ROM) |
|-----------|-------------|----------------------------------|--------------|
| 0x40 Program Parameter Dump | **Yes** (loads) | No | N/A (read-only) |
| 0x11 Program Write Request | No (source) | **Yes** (stores buffer to `pp`) | **Never** — Bank G is ROM (manual p. 3: "Bank G contains 136 General MIDI (GM) compatible Programs. You can store your own Programs in Bank A.") |
| 0x49 Combination Parameter Dump | **Yes** (loads) | No | N/A |
| 0x1A Combination Write Request | No (source) | **Yes** (stores buffer to `pp`) | N/A (Combinations only 0–99) |
| 0x55 Multi Setup Data Dump | **Yes** (loads) | **No** — X5DR has no internal Multi setup storage | N/A |
| 0x68 Multi Setup Data(exp) Dump | **Yes** (loads) | **No** | N/A |
| 0x41 / 0x53 Parameter Change | **Yes** (single parameter) | No | N/A |
| 0x4E Mode Change | N/A (mode switch) | No | N/A |

**Key point:** The Multi messages (0x55, 0x68) **only load the edit buffer**. The X5DR does not have non-volatile storage for Multi setups; they are lost on power-off. The manual's DATA DUMP page sends both 0x55 and 0x68 together (NOTE 7, p. 180: "At first transmits [MULTI SETUP DATA] and next transmits [MULTI SETUP DATA(exp)]"), but there is no corresponding write request for Multi.

---

## 4. Mode Requirements and Open Questions

The manual's Function Code List (printed p. 172, "2-5 System Exclusive Messages — Function Code List") has columns **G, C, P, M** indicating in which modes each message is *received* (O = yes, blank = no). The OCR of that table is partially legible; the following is reconstructed from the manual text and the OCR fragments.

| Code | Manual Receive Modes (G/C/P/M) | Likely Required Mode for Write | Verification Status |
|------|--------------------------------|--------------------------------|---------------------|
| 0x40 Program Parameter Dump | O in P (Program) | **Program Edit mode (3)** — verified on 2026-10-30 (`0x40` -> `0x23`). | **Verified — 2026-10-30** |
| 0x11 Program Write Request | O in P | **Program Edit mode (3)** — verified on 2026-10-30 (`0x11` -> `0x21`). | **Verified — 2026-10-30** |
| 0x49 Combination Parameter Dump | O in C | Combination Edit mode (1). | **Verified in Combination Edit on 2026-10-31** |
| 0x1A Combination Write Request | O in C | Combination Edit mode (1). | **Verified on C99, 2026-10-31** |
| 0x55 Multi Setup Data Dump | O in M | **Multi mode (4)** — the buffer is the Multi setup. | **Unverified — never sent as of 2026-10-31** |
| 0x68 Multi Setup Data(exp) Dump | O in M | **Multi mode (4)**. | **Verified in Multi mode on 2026-10-31 for edit-buffer load/read-back (not stored)** |
| 0x41 Parameter Change | O in P, C, M | The current edit mode (Program Edit, Combination Edit, or Multi). | **Verified in Program Edit, Combination Edit and Multi on 2026-10-31** |
| 0x53 Drum Kit Parameter Change | O in G | **Global mode (5)** — Drum Kits are edited in Global. | **Unverified — test on hardware** |
| 0x4E Mode Change | O in all (G, C, P, M) | Any mode; changes the mode. | **Verified for modes 0–4 on 2026-10-31; Global (5) untested** |

**Do not guess.** The mode columns in the manual's table are the authoritative source, but the OCR is not reliable enough to transcribe them with certainty. These cells are marked *unverified* and must be tested against a real X5DR before any write code uses them.

---

## 5. The Write Set Still Never Sent

As of 2026-10-31, `0x11`, `0x19`, `0x1A`, `0x4E` and `0x41` have all been sent by x5ded: `0x11`/`0x1A`/`0x4E` by the write fence, `0x19` by the combination read, and `0x41` by the edit-buffer probes (never as a store). The only write-side code still never sent is:

- **0x53** DRUM KIT PARAMETER CHANGE

**Principle:** *Knowing a code is not a reason to send it.* The read path was verified by receiving dumps the unit *voluntarily sent* (or answered to read-only requests). The write path changes the instrument's state. Until each message is tested on hardware with a scratch slot and a backup, it remains **untested protocol knowledge**, not a validated operation. (Applied to the remaining set above.)

---

## 6. Safe First Write Checklist

Before sending any write-side message for the first time:

1. **Backup** — Capture the full state: All Program dump (0x1C), All Combination dump (0x1D), Global dump (0x0E), both Multi dumps (0x06, 0x33). Save as `.syx` files.
2. **Scratch slot** — Pick an unused Program slot in Bank A (e.g., A99) and an unused Combination slot (e.g., C99). Verify they are overwritable by reading them first.
3. **Gate** — Disable Exclusive reception in Global mode (EXCL = DIS) to confirm the unit *ignores* write messages, then re-enable (EXCL = ENA) for the actual test.
4. **Single message** — Send **one** write-side message per session. Start with 0x40 (Program Parameter Dump) to a known-good buffer read-back, not 0x11.
5. **Read-back** — After each write-side message that should succeed (0x21/0x23), immediately request the corresponding dump: 0x10/0x40 for the current program, 0x19/0x49 for the current combination, or 0x1C/0x1D for the whole banks. Verify the data matches what was sent.
6. **Restore** — If anything is wrong, reload the backup `.syx` files via the unit's DATA LOAD page (front panel) or by sending the bulk dumps back (0x4C, 0x4D, 0x51, 0x55, 0x68) — **but note**: sending bulk dumps back is also untested write traffic.
7. **One session** — Do not chain multiple write experiments in one power cycle. Power-cycle the unit between tests to reset the edit buffer to a known state.

---

## 7. Manual Citations and Ambiguities

| Claim | Manual Reference | OCR Status |
|-------|------------------|------------|
| Frame format `F0 42 3n 36 <fn> [data] F7` | p. 171 "3. MIDI Exclusive Format" items (1)–(21) | Clear |
| Function code list (24 codes) | p. 172 "2-5 System Exclusive Messages — Function Code List" | **Partially legible**; mode columns (G/C/P/M) are scrambled in OCR. Use PDF page 177 (original) or 178 (GLM) directly. |
| 0x40 Program Parameter Dump = 164 bytes → 188 packed | p. 180 NOTE 2: "164Bytes = 7×23+3 → 8×23+(1+3) = 188Bytes" | Clear |
| 0x11 Program Write Request payload `00 pp` | p. 178 (11) | Clear |
| 0x49 Combination Parameter Dump = 136 bytes → 156 packed | p. 180 NOTE 4: "136Bytes = 7×19+3 → 8×19+(1+3) = 156Bytes" | Clear |
| 0x1A Combination Write Request payload `00 pp` | p. 178 (12) | Clear |
| 0x55 Multi Setup Data Dump = 29 bytes → 34 packed | p. 180 NOTE 6: "29Bytes = 7×4+1 → 8×4+(1+1) = 34Bytes" | Clear |
| 0x68 Multi Setup Data(exp) Dump = 208 bytes → 238 packed | p. 180 NOTE 7: "208Bytes = 7×29+5 → 8×29+(1+5) = 238Bytes" | Clear |
| 0x41 Parameter Change format (4-byte parameter/value pair) | p. 179 (23), p. 180 NOTE 12 | Clear; program and combination numbers verified 2026-10-31; Multi 0–127 mapped, see `docs/MULTI_PARAMETER_NUMBERS.md`. |
| 0x53 Drum Kit Parameter Change format (8-byte groups, NOTE 12) | p. 180 (24), NOTE 12 | Clear structure; parameter numbers need TABLE 10 (unread image). |
| 0x4E Mode Change payload `mode 00` | p. 179 (22), NOTE 11 | Mode values from `x5/messages.py` `Mode` enum; **not verified against manual table**. |
| ACK/NAK codes 0x21–0x24, 0x26 | p. 176–177 Transmit/Receive tables, p. 180 (27)–(30) | Clear |
| "Wait for ACK/NAK between messages" | p. 177 footnote: "wait until [DATA LOAD COMPLETED] or [WRITE COMPLETED] … was received or enough time" | Clear |
| Bank G is ROM, not writable | p. 3 "You can store your own Programs in Bank A" (implying G is not writable); p. 177 Program Change table: Bank G 01–136 only received, no write column | Clear |
| Multi setups not stored internally | p. 177 (17)–(18) describe only "Edit Buffer" for Multi; no "Internal Memory" write path for 0x55/0x68 | Inferred from absence of write request; **verify on hardware** |
| 0x0F ALL DATA DUMP REQUEST returns everything (35311 bytes) | p. 178 (10), NOTE 10: "35311Bytes … 11.3 Sec" | **Not sent, not tested** — too large for many interfaces. |

### Where the OCR Is Ambiguous

- **Function Code List mode columns (G/C/P/M)** — The three-column table layout scrambles in OCR. Use the original PDF (page 177) or the GLM PDF (page 178) directly. The markdown transcription is unreliable for this table.
- **TABLE 1 (Program parameters, 164 bytes), TABLE 2 (Combination, 136 bytes), TABLE 7–10 (Parameter Change numbers)** — All are unread images. The record *sizes* are confirmed; the *field layouts* are not.
- **TABLE 3 (Multi Setup Data, 29 bytes)** — Legible in PDF: one block "EFFECT PARAMETERS" bytes 00–28. Confirmed in RESOLUTION_NOTES.md §12.1.
- **TABLE 4 (Multi Setup Data Expanded, 208 bytes)** — Legible in PDF: 16×12-byte track records + 16-byte pitch-bend tail. Confirmed in RESOLUTION_NOTES.md §12.1.

---

## 8. Open Questions for Hardware Testing

1. **Mode requirement for 0x40/0x11:** Answered for programs — Program Edit mode (3) is required and verified on 2026-10-30 (`0x40` -> `0x23`, `0x11` -> `0x21`). Whether Program Play mode (2) would also work remains untested; the fence uses Program Edit.
2. **Mode requirement for 0x49/0x1A:** Answered: Combination Edit mode (1); both verified on 2026-10-31.
3. **Mode requirement for 0x55/0x68:** Answered for 0x68 in Multi mode (4) on 2026-10-31. 0x55 itself has not been sent.
4. **0x4E Mode Change:** Modes 0–4 are verified on 2026-10-31; Global (5) remains untested.
5. **0x41 Parameter Change:** Program Edit with numbers 0–162, Combination Edit with 153 mapped numbers, and Multi with 0–127 are verified on 2026-10-31.
6. **Write protection:** Does the unit have a "Memory Protect" Global setting that blocks 0x11/0x1A? (Manual p. 152 mentions "Memory Protect" in Global mode.)
7. **0x55/0x68 write-back:** If the edit buffer is loaded via 0x55/0x68, does the front-panel DATA DUMP page then send the updated data? (I.e., is the edit buffer the source for the dump page?)
8. **Bulk write-back:** Sending 0x4C (All Program Dump) or 0x4D (All Combination Dump) *to* the unit — does it accept them? The manual lists them as Transmitted only (p. 177), but the Function Code List shows them as Received in some modes (columns have O marks).

---

## 9. Cross-References in This Repository

- `x5/messages.py` — `Function` enum (all codes), `Mode` enum, `frame()`/`parse()`, `mode_change()`, request builders for read path only.
- `x5/dumps.py` — `PROGRAM_RECORD=164`, `COMBINATION_RECORD=136`, `MULTI_RECORD=12`, `MULTI_TAIL=16`, `parse_bulk()`, `parse_multi()`, `parse_program_dump()`.
- `x5/bridge.py` — `X5Bridge.request()` (handles ACK/NAK/ERROR replies), `_send()`, `SEND_GAP`, timeouts.
- `docs/RESOLUTION_NOTES.md` — §4 (record size derivation), §6 (unit answers back), §8 (priming bug), §9 (re-verification), §10 (Multi capture), §11 (manual function code list found), §12 (TABLE 3/4 read, `parse_multi` bug).
- `TODO.md` — Tracks write-path items (search for "write" or "0x11", "0x1A", "0x41", "0x53", "0x4E").

---

*End of WRITE_PROTOCOL.md*