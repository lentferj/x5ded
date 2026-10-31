"""Verified effect-block fields for programs and combinations.

The manual's common effect block is 29 bytes (page 181, "11 EFFECT
PARAMETER"). In a program it starts at offset 135 (134 is reserve); in a
combination it starts at 11. The two effects have an 8-byte parameter body
whose meaning depends on the effect type. Only rows whose name and value law
were readable in the manual are exposed; the rest stays read-only.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "EFFECT_BLOCK_SIZE",
    "EFFECT_NAMES",
    "EFFECT_PARAMS",
    "EffectBlock",
    "EffectParam",
    "block_offset",
]

EFFECT_BLOCK_SIZE = 29

EFFECT_NAMES: dict[int, str] = {
    0: "OFF",
    1: "HALL 1",
    2: "HALL 2",
    3: "HALL 3",
    4: "ROOM 1",
    5: "ROOM 2",
    6: "LIVE STAGE",
    7: "WET PLATE",
    8: "DRY PLATE",
    9: "SPRING",
    10: "EARLY REFLECTION 1",
    11: "EARLY REFLECTION 2",
    12: "EARLY REFLECTION 3",
    13: "STEREO DELAY",
    14: "CROSS DELAY",
    15: "DUAL DELAY",
    16: "MULTI TAP DELAY 1",
    17: "MULTI TAP DELAY 2",
    18: "MULTI TAP DELAY 3",
    19: "STEREO CHORUS 1",
    20: "STEREO CHORUS 2",
    21: "QUADRATURE CHORUS",
    22: "X OVER CHORUS",
    23: "HARMONIC CHORUS",
    24: "SYMPHONIC ENSEMBLE",
    25: "FLANGER 1",
    26: "FLANGER 2",
    27: "X OVER FLANGER",
    28: "EXCITER",
    29: "ENHANCER",
    30: "DISTORTION",
    31: "OVER DRIVE",
    32: "PHASER 1",
    33: "PHASER 2",
    34: "ROTARY SPEAKER",
    35: "AUTO PAN",
    36: "TREMOLO",
    37: "PARAMETRIC EQ",
    38: "CHORUS-DELAY",
    39: "FLANGER-DELAY",
    40: "DELAY/HALL",
    41: "DELAY/ROOM",
    42: "DELAY/CHORUS",
    43: "DELAY/FLANGER",
    44: "DELAY/DISTORTION",
    45: "DELAY/OVERDRIVE",
    46: "DELAY/PHASER",
    47: "DELAY/ROTARY SPEAKER",
}


#: One row of an effect's eight-byte parameter body.
@dataclass(frozen=True)
class EffectParam:
    index: int
    name: str
    minimum: int
    maximum: int
    signed: bool = False


_P = EffectParam
_HALL = (
    _P(0, "REVERB TIME", 0, 0x61),
    _P(2, "HIGH DAMP", 0, 0x53),
    _P(3, "PRE DELAY", 0, 0xC8),
    _P(4, "E.R LEVEL", 0, 99),
    _P(6, "EQ HIGH", -12, 12, True),
    _P(7, "EQ LOW", -12, 12, True),
)
_ROOM = (
    _P(0, "PRE DELAY L", 0, 200),
    _P(1, "PRE DELAY H", 0, 10),
    _P(2, "E.R LEVEL", 1, 10),
    _P(3, "REVERB TIME", 0, 99),
    _P(4, "HIGH DAMP", 0, 99),
    _P(6, "EQ LOW", -12, 12, True),
    _P(7, "EQ HIGH", -12, 12, True),
)
_DELAY = (
    _P(0, "DELAY TIME L", 0, 500),
    _P(2, "FEEDBACK", -99, 99, True),
    _P(3, "HIGH DAMP", 0, 99),
    _P(4, "DELAY TIME R", 0, 500),
    _P(6, "EQ HIGH", -12, 12, True),
    _P(7, "EQ LOW", -12, 12, True),
)
_DUAL_DELAY = (
    _P(0, "DELAY TIME L", 0, 500),
    _P(2, "FEEDBACK L", -99, 99, True),
    _P(3, "HIGH DAMP L", 0, 99),
    _P(4, "DELAY TIME R", 0, 500),
    _P(6, "FEEDBACK R", -99, 99, True),
    _P(7, "HIGH DAMP R", 0, 99),
)
_MULTI_TAP = (
    _P(0, "DELAY TIME 1", 0, 500),
    _P(2, "DELAY TIME 2", 0, 500),
    _P(4, "FEEDBACK", -99, 99, True),
    _P(6, "EQ LOW", -12, 12, True),
    _P(7, "EQ HIGH", -12, 12, True),
)
_CHORUS = (
    _P(0, "MOD DEPTH", 0, 99),
    _P(1, "MOD SPEED", 0, 0xD8),
    _P(4, "DELAY TIME", 0, 200),
    _P(6, "EQ HIGH", -12, 12, True),
    _P(7, "EQ LOW", -12, 12, True),
)
_FLANGER = (
    _P(0, "DELAY TIME", 0, 200),
    _P(1, "MOD DEPTH", 0, 99),
    _P(2, "MOD SPEED", 0, 0xD8),
    _P(3, "RESONANCE", -99, 99, True),
    _P(6, "EQ LOW", -12, 12, True),
    _P(7, "EQ HIGH", -12, 12, True),
)
_EXCITER = (
    _P(0, "BLEND", -99, 99, True),
    _P(1, "EMPHATIC POINT", 1, 10),
    _P(6, "EQ HIGH", -12, 12, True),
    _P(7, "EQ LOW", -12, 12, True),
)
_ENHANCER = (
    _P(0, "HARMONIC DENSITY", 1, 99),
    _P(1, "HOT SPOT", 1, 20),
    _P(2, "STEREO WIDTH", 0, 99),
    _P(3, "DELAY", 1, 99),
    _P(6, "EQ LOW", -12, 12, True),
    _P(7, "EQ HIGH", -12, 12, True),
)
_DISTORTION = (
    _P(0, "DRIVE", 1, 111),
    _P(1, "HOT SPOT", 0, 99),
    _P(2, "RESONANCE", 0, 99),
    _P(3, "OUT LEVEL", 0, 99),
    _P(6, "EQ LOW", -12, 12, True),
    _P(7, "EQ HIGH", -12, 12, True),
)
_PHASER = (
    _P(0, "MOD DEPTH", 0, 99),
    _P(1, "MOD SPEED", 0, 0xD8),
    _P(3, "FEEDBACK", -99, 99, True),
    _P(4, "MANUAL", 0, 99),
)
_ROTARY = (
    _P(0, "VIBRATO DEPTH", 0, 15),
    _P(1, "ACCELERATION", 1, 15),
    _P(2, "SLOW SPEED", 1, 99),
    _P(3, "FAST SPEED", 1, 99),
)
_AUTO_PAN = (
    _P(0, "DEPTH", 0, 99),
    _P(1, "SPEED", 0, 0xD8),
    _P(6, "EQ HIGH", -12, 12, True),
    _P(7, "EQ LOW", -12, 12, True),
)
_PARAMETRIC_EQ = (
    _P(0, "LOW FREQ", 0, 29),
    _P(1, "LOW GAIN", -12, 12, True),
    _P(2, "MID FREQ", 0, 99),
    _P(3, "MID GAIN", -12, 12, True),
    _P(4, "MID WIDTH", 0, 99),
    _P(5, "HIGH FREQ", 0, 29),
    _P(6, "HIGH GAIN", -12, 12, True),
)
_CHORUS_DELAY = (
    _P(0, "DELAY TIME", 0, 50),
    _P(1, "MOD SPEED", 1, 99),
    _P(2, "MOD DEPTH", 0, 99),
    _P(3, "FEEDBACK", -99, 99, True),
    _P(4, "DELAY TIME 2", 0, 450),
    _P(5, "FEEDBACK 2", -99, 99, True),
)
_DELAY_REVERB = (
    _P(0, "DELAY TIME L", 0, 500),
    _P(2, "FEEDBACK", -99, 99, True),
    _P(3, "HIGH DAMP", 0, 99),
    _P(4, "REVERB TIME", 0, 97),
    _P(6, "HIGH DAMP 2", 0, 99),
    _P(7, "PRE DELAY", 0, 150),
)
_DELAY_MOD = (
    _P(0, "DELAY PARAMETER", 0, 500),
    _P(4, "DEPTH", 0, 99),
    _P(5, "SPEED", 0, 0xD8),
    _P(7, "FEEDBACK", -99, 99, True),
)
_DELAY_DIST = (
    _P(0, "DELAY TIME L", 0, 500),
    _P(2, "FEEDBACK", -99, 99, True),
    _P(3, "DRIVE", 1, 111),
    _P(4, "HOT SPOT", 1, 99),
    _P(5, "RESONANCE", 0, 99),
    _P(6, "OUT LEVEL", 1, 99),
)
_DELAY_PHASER = (
    _P(0, "DELAY PARAMETER", 0, 500),
    _P(4, "DEPTH", 0, 99),
    _P(5, "SPEED", 0, 0xD8),
    _P(6, "FEEDBACK", -99, 99, True),
)
_DELAY_ROTARY = (
    _P(0, "DELAY TIME L", 0, 500),
    _P(2, "FEEDBACK", -99, 99, True),
    _P(3, "ACCELERATION", 1, 15),
    _P(4, "SLOW SPEED", 1, 99),
    _P(5, "FAST SPEED", 1, 99),
)

EFFECT_PARAMS: dict[int, tuple[EffectParam, ...]] = {
    1: _HALL,
    2: _HALL,
    3: _HALL,
    4: _ROOM,
    5: _ROOM,
    6: _ROOM,
    7: _ROOM,
    8: _ROOM,
    9: _ROOM,
    10: (
        _P(0, "E.R TIME", 0, 70),
        _P(1, "PRE DELAY", 0, 200),
        _P(6, "EQ HIGH", -12, 12, True),
        _P(7, "EQ LOW", -12, 12, True),
    ),
    11: (
        _P(0, "E.R TIME", 0, 70),
        _P(1, "PRE DELAY", 0, 200),
        _P(6, "EQ HIGH", -12, 12, True),
        _P(7, "EQ LOW", -12, 12, True),
    ),
    12: (
        _P(0, "E.R TIME", 0, 70),
        _P(1, "PRE DELAY", 0, 200),
        _P(6, "EQ HIGH", -12, 12, True),
        _P(7, "EQ LOW", -12, 12, True),
    ),
    13: _DELAY,
    14: _DELAY,
    15: _DUAL_DELAY,
    16: _MULTI_TAP,
    17: _MULTI_TAP,
    18: _MULTI_TAP,
    19: _CHORUS,
    20: _CHORUS,
    21: _CHORUS,
    22: _CHORUS,
    23: _CHORUS,
    24: _CHORUS,
    25: _FLANGER,
    26: _FLANGER,
    27: _FLANGER,
    28: _EXCITER,
    29: _ENHANCER,
    30: _DISTORTION,
    31: _DISTORTION,
    32: _PHASER,
    33: _PHASER,
    34: _ROTARY,
    35: _AUTO_PAN,
    36: _AUTO_PAN,
    37: _PARAMETRIC_EQ,
    38: _CHORUS_DELAY,
    39: _CHORUS_DELAY,
    40: _DELAY_REVERB,
    41: _DELAY_REVERB,
    42: _DELAY_MOD,
    43: _DELAY_MOD,
    44: _DELAY_DIST,
    45: _DELAY_DIST,
    46: _DELAY_PHASER,
    47: _DELAY_ROTARY,
}

# Rows wider than one byte need a verified LSB/MSB pairing before they can
# be edited. Hide them rather than writing a truncating 0-500 value into one
# byte; the other rows of that effect type stay available.
EFFECT_PARAMS = {
    effect_type: tuple(row for row in rows if row.maximum <= 0xFF)
    for effect_type, rows in EFFECT_PARAMS.items()
}

#: The relative offset of the 29-byte effect block in each record type.
_OFFSETS = {"program": 135, "combination": 11}


def block_offset(kind: str) -> int:
    return _OFFSETS[kind]


@dataclass
class EffectBlock:
    raw: bytearray

    def __post_init__(self) -> None:
        if len(self.raw) != EFFECT_BLOCK_SIZE:
            raise ValueError(
                f"effect block must be {EFFECT_BLOCK_SIZE} bytes, got {len(self.raw)}"
            )

    def type(self, slot: int) -> int:
        return self.raw[0 if slot == 1 else 1]

    def type_name(self, slot: int) -> str:
        raw = self.type(slot)
        return EFFECT_NAMES.get(raw, f"type {raw}")

    def params(self, slot: int) -> tuple[EffectParam, ...]:
        return EFFECT_PARAMS.get(self.type(slot), ())

    def _check_slot(self, slot: int) -> None:
        if slot not in (1, 2):
            raise ValueError(f"effect slot must be 1 or 2, got {slot}")

    def param_offset(self, slot: int, index: int) -> int:
        self._check_slot(slot)
        if not 0 <= index <= 7:
            raise ValueError(f"effect parameter index must be 0-7, got {index}")
        return (9 if slot == 1 else 19) + index

    def get_param(self, slot: int, index: int) -> int | None:
        for row in self.params(slot):
            if row.index == index:
                raw = self.raw[self.param_offset(slot, index)]
                return raw - 256 if row.signed and raw >= 128 else raw
        return None

    def set_param(self, slot: int, index: int, value: int) -> None:
        for row in self.params(slot):
            if row.index == index:
                if not row.minimum <= value <= row.maximum:
                    raise ValueError(
                        f"effect {slot} parameter {index} is "
                        f"{row.minimum}-{row.maximum}, got {value}"
                    )
                self.raw[self.param_offset(slot, index)] = value & 0xFF
                return
        raise ValueError(f"effect {slot} parameter {index} is not editable")

    def mod_source(self, slot: int) -> int:
        return self.raw[17 if slot == 1 else 27]

    def mod_amount(self, slot: int) -> int:
        raw = self.raw[18 if slot == 1 else 28]
        return raw - 256 if raw >= 128 else raw

    def set_mod_source(self, slot: int, value: int) -> None:
        if not 0 <= value <= 13:
            raise ValueError(f"mod source must be 0-13, got {value}")
        self.raw[17 if slot == 1 else 27] = value

    def set_mod_amount(self, slot: int, value: int) -> None:
        if not -15 <= value <= 15:
            raise ValueError(f"mod amount must be -15..15, got {value}")
        self.raw[18 if slot == 1 else 28] = value & 0xFF
