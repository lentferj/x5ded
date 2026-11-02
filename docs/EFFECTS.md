# X5DR effect block

The common effect block is 29 bytes, transcribed from the Owner's Manual
page 181 ("11 EFFECT PARAMETER") and cross-checked against captured records.

## Where the block lives

| Record | Effect block offset | Notes |
|---|---:|---|
| Program | 135 | offset 134 is reserve; block ends at 163 |
| Combination | 11 | block ends at 39 |
| Multi `0x55` | 0 | not exposed by the current editor |

## Block layout

| Relative offset | Field |
|---:|---|
| 0 | Effect 1 type (0 = OFF, 1–47) |
| 1 | Effect 2 type (0 = OFF, 1–47) |
| 2–5 | 1L / 1R / 2L / 2R balance |
| 6–7 | Output 3 / 4 pan |
| 8 | Effect 1 routing bits |
| 9–16 | Effect 1 parameter body (8 bytes) |
| 17 | Effect 1 mod source (0–13) |
| 18 | Effect 1 mod amount (−15..15) |
| 19–26 | Effect 2 parameter body (8 bytes) |
| 27 | Effect 2 mod source (0–13) |
| 28 | Effect 2 mod amount (−15..15) |

The editor exposes FX1/FX2 type rows plus the per-type parameter rows and mod
source/amount that the manual makes readable. Changing a type writes the
whole record through the normal backup/read-back fence; the parameter bytes
are kept and the unit reinterprets them for the new type. Effects are stored
per program (Bank A) or per combination (Bank C).

## Effect types

`x5/effects.py` carries the names 0–47 (OFF, Hall, Room, delays, chorus,
flanger, distortion, rotary, EQ, combined delay effects). Effect parameters
are type-specific 8-byte rows; rows that the manual did not make readable
are not exposed. Rows whose printed range needs two bytes (for example a
500 ms delay) are hidden until their LSB/MSB pairing is verified.

## Hardware status

`make hardware-write-test` edits one verified program row on A99 and one
verified combination row on C99, reads each back and restores the original
record in `finally`. If the slot uses an effect type without verified rows,
the test skips and says so. No effect type is changed by that test. The test
proves persistence and restore of the block slice; the block placement comes
from the manual and the 0x41 record cross-check, not from this test alone.
