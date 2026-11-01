# X5DR Multi parameter numbers — hardware probe

Verified on 2026-10-31 against the X5DR in **Multi mode (4)**.
The probe uses only the edit buffer: it reads the 208-byte Multi body
with `0x33` (`0x68` reply), sends one `0x41`, reads again, and reloads
the original body with `0x68`. It never sends `0x11` or `0x1A`, so it
cannot store anything to internal memory. The Multi setup is not stored
by the X5DR at all.

The body is 16 twelve-byte part records followed by a 16-byte tail.
Parameter numbers 0–127 map to one byte (except 9, which touches two);
128–143 proved to be aliases of the 0–15 block (137 maps to byte 118);
144–162 did not change at any tested value; 163 was refused with `data
format error`.

| Parameter range | Record offsets | Notes |
|---|---|---|
| 0–8 | `10 + 12n` | part byte 10 |
| 9 | `108`, `118` | multi-byte; read-only |
| 10–15 | `130 + 12n` | part byte 10 |
| 16–31 | `1 + 12n` | part byte 1 |
| 32–47 | `4 + 12n` | part byte 4 |
| 48–63 | `5 + 12n` | part byte 5 |
| 64–79 | `5 + 12n` | same bytes as 48–63; shared, read-only |
| 80–95 | `2 + 12n` | part byte 2 |
| 96–111 | `3 + 12n` | part byte 3 |
| 112–127 | `192 + n` | tail byte `0–15` |
| 128–143 | same as 0–15 (137 -> 118) | aliases; do not edit |
| 144–162 | — | no change at 0, 2, 64 or 127; unmapped |
| 163 | — | refused (`data format error`) |

For a range row, `n` is the offset **within** that row: `n = parameter −
first parameter in the row`. For example, parameter 17 is `1 + 12 × (17 −
16) = 13`, and parameter 127 is tail byte `192 + (127 − 112) = 207`.

## Editor

The live editor is `x5/multi_change.py`. It edits the verified part Bank A
program, level, pan, transpose, detune, SEND C/D, pitch-bend, MIDI channel
and ON/OFF fields. The Bank A picker uses the main catalog names; `F` filters to favourites,
`V` applies the rating filter, and `f` edits the selected row's favourite.
The Multi window also has its own `w` write-gate toggle. Bank G
selection is not exposed because its Multi program-byte encoding is not yet
verified. Parameter numbers 0–15 and 9 stay read-only. The MIDI channel is
bits 0–3 (0–15 = 1–16) and the track switch is bit 4 (0=ON, 1=OFF) of part
byte 11. There is no store operation: the X5DR keeps Multi only in the edit
buffer.

## Shared and unresolved fields

Parameters 48–63 and 64–79 share byte `5 + 12n`, but the probe isolated
the split: 48–63 move bits 4–7 and 64–79 move bits 0–3, leaving the other
nibble untouched. Both nibbles are editable (0–10; values above 10 clamp).
Parameters 0–15 and 9 remain read-only, and 144–162 and the alias block
128–143 are not exposed.

## Reproduction

```sh
.venv/bin/python tools/probe_multi.py --start 0 --end 163 \
    --value 1 --out /tmp/multi-parameters.json
```

`tools/probe_multi.py` restores the original Multi body after every
probe and raises if the read-back does not match. It is a diagnostic
tool, not part of `make check`.
