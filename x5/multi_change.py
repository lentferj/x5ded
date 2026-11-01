"""Verified Multi edit-buffer fields, keyed by 0x41 parameter number.

The parameter-number scan is in ``docs/MULTI_PARAMETER_NUMBERS.md``. The
editor exposes only fields whose offset, width and value law were probed:
the 16 part levels, pans, transposes, detunes, SEND C/D nibbles,
pitch-bend ranges, and the read-only parameter block 0-15. The Multi body
is an edit buffer only; the X5DR does not store it.

The map has 160 entries including the synthetic channel/switch ids.
"""

from __future__ import annotations

from x5.param_change import ParamChange
from x5.param_change import get_value as _get_value
from x5.param_change import set_value as _set_value

__all__ = ["MULTI_PARAM_CHANGES", "get_value", "set_value"]

MULTI_PARAM_CHANGES: dict[int, ParamChange] = {}


def _add(  # noqa: PLR0913
    number: int,
    offset: int,
    name: str,
    kind: str,
    *,
    shift: int = 0,
    mask: int = 0x7F,
    minimum: int = 0,
    maximum: int = 127,
    range_text: str = "",
    display_offset: int = 0,
) -> None:
    MULTI_PARAM_CHANGES[number] = ParamChange(
        number,
        (offset,),
        name,
        kind,
        shift,
        mask,
        minimum,
        maximum,
        range_text,
        display_offset,
    )


for _part in range(16):
    _prefix = f"PART {_part + 1}:"
    # The 0x41 probe for this block changed the part-index byte as well, so
    # it is not safe to expose until the field is isolated.
    _add(_part, 10 + 12 * _part, f"{_prefix} PROG CHANGE FILTER", "uncertain", mask=0)
    _add(16 + _part, 1 + 12 * _part, f"{_prefix} LEVEL", "byte")
    _add(
        32 + _part,
        4 + 12 * _part,
        f"{_prefix} PANPOT",
        "byte",
        maximum=30,
        range_text="00~1E",
    )
    # The probe isolated the two nibbles: 48+part moves bits 4-7, while
    # 64+part moves bits 0-3 and leaves the other nibble untouched.
    _add(
        48 + _part,
        5 + 12 * _part,
        f"{_prefix} SEND C",
        "bit",
        shift=4,
        mask=0x0F,
        maximum=10,
        range_text="bit4~7",
    )
    _add(
        64 + _part,
        5 + 12 * _part,
        f"{_prefix} SEND D",
        "bit",
        shift=0,
        mask=0x0F,
        maximum=10,
        range_text="bit0~3",
    )
    _add(
        80 + _part,
        2 + 12 * _part,
        f"{_prefix} TRANSPOSE",
        "signed",
        minimum=-24,
        maximum=24,
        range_text="E8~18",
    )
    _add(
        96 + _part,
        3 + 12 * _part,
        f"{_prefix} DETUNE",
        "signed",
        minimum=-50,
        maximum=50,
        range_text="CE~32",
    )
    _add(
        112 + _part,
        192 + _part,
        f"{_prefix} PITCH BEND RANGE",
        "signed",
        minimum=-12,
        maximum=12,
        range_text="F4~0C",
    )

for _part in range(16):
    _add(
        200 + _part,
        11 + 12 * _part,
        f"PART {_part + 1}: MIDI CHANNEL (1-16)",
        "bit",
        shift=0,
        mask=0x0F,
        minimum=1,
        maximum=16,
        range_text="bits 0-3 · 1-16",
        display_offset=1,
    )
    _add(
        300 + _part,
        11 + 12 * _part,
        f"PART {_part + 1}: TRACK SWITCH (0=ON, 1=OFF)",
        "bit",
        shift=4,
        mask=0x01,
        minimum=0,
        maximum=1,
        range_text="bit 4",
    )

for _part in range(16):
    _add(
        400 + _part,
        12 * _part,
        f"PART {_part + 1}: PROGRAM",
        "byte",
        minimum=0,
        maximum=127,
        range_text="0-127; bank follows the channel Bank Select",
    )

# Parameter 9 touched two bytes in the probe; keep it read-only.
MULTI_PARAM_CHANGES[9] = ParamChange(
    9, (108, 118), "PART 10: two-byte field (unverified)", "multi", 0, 0, 0, 0, ""
)


def get_value(record: bytes | bytearray, number: int) -> int | None:
    return _get_value(record, number, MULTI_PARAM_CHANGES)


def set_value(record: bytearray, number: int, value: int) -> None:
    _set_value(record, number, value, MULTI_PARAM_CHANGES)
