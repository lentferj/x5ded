"""Hardware-verified 0x41 combination parameter numbers -> record offsets.

Generated from the 2026-10-31 Combination Edit probe. One-byte unshared
fields are editable; shared bytes keep their bits (0x0F masks) and the
remaining multi-byte fields stay read-only.
"""

from __future__ import annotations

from x5.param_change import ParamChange
from x5.param_change import get_value as _get_value
from x5.param_change import set_value as _set_value

__all__ = [
    "COMBINATION_PARAM_CHANGES",
    "encode_program",
    "get_value",
    "program_bank",
    "program_label",
    "program_number",
    "set_value",
]

COMBINATION_PARAM_CHANGES: dict[int, ParamChange] = {
    0: ParamChange(
        0,
        (40,),
        "TIMBRE 1: PROGRAM",
        "byte",
        0,
        255,
        0,
        235,
        "A00-A99 / G01-G136",
    ),
    1: ParamChange(
        1,
        (52,),
        "TIMBRE 2: PROGRAM",
        "byte",
        0,
        255,
        0,
        235,
        "A00-A99 / G01-G136",
    ),
    2: ParamChange(
        2,
        (64,),
        "TIMBRE 3: PROGRAM",
        "byte",
        0,
        255,
        0,
        235,
        "A00-A99 / G01-G136",
    ),
    3: ParamChange(
        3,
        (76,),
        "TIMBRE 4: PROGRAM",
        "byte",
        0,
        255,
        0,
        235,
        "A00-A99 / G01-G136",
    ),
    4: ParamChange(
        4,
        (88,),
        "TIMBRE 5: PROGRAM",
        "byte",
        0,
        255,
        0,
        235,
        "A00-A99 / G01-G136",
    ),
    5: ParamChange(
        5,
        (100,),
        "TIMBRE 6: PROGRAM",
        "byte",
        0,
        255,
        0,
        235,
        "A00-A99 / G01-G136",
    ),
    6: ParamChange(
        6,
        (112,),
        "TIMBRE 7: PROGRAM",
        "byte",
        0,
        255,
        0,
        235,
        "A00-A99 / G01-G136",
    ),
    7: ParamChange(
        7,
        (124,),
        "TIMBRE 8: PROGRAM",
        "byte",
        0,
        255,
        0,
        235,
        "A00-A99 / G01-G136",
    ),
    8: ParamChange(8, (41,), "TIMBRE 1: OUTPUT LEVEL", "byte", 0, 127, 0, 127, ""),
    9: ParamChange(9, (53,), "TIMBRE 2: OUTPUT LEVEL", "byte", 0, 127, 0, 127, ""),
    10: ParamChange(10, (65,), "TIMBRE 3: OUTPUT LEVEL", "byte", 0, 127, 0, 127, ""),
    11: ParamChange(11, (77,), "TIMBRE 4: OUTPUT LEVEL", "byte", 0, 127, 0, 127, ""),
    12: ParamChange(12, (89,), "TIMBRE 5: OUTPUT LEVEL", "byte", 0, 127, 0, 127, ""),
    13: ParamChange(13, (101,), "TIMBRE 6: OUTPUT LEVEL", "byte", 0, 127, 0, 127, ""),
    14: ParamChange(14, (113,), "TIMBRE 7: OUTPUT LEVEL", "byte", 0, 127, 0, 127, ""),
    15: ParamChange(15, (125,), "TIMBRE 8: OUTPUT LEVEL", "byte", 0, 127, 0, 127, ""),
    16: ParamChange(
        16, (51,), "TIMBRE 1: MIDI CHANNEL / TIMBRE SW", "bit", 0, 0x0F, 1, 16, "", 1
    ),
    17: ParamChange(
        17, (63,), "TIMBRE 2: MIDI CHANNEL / TIMBRE SW", "bit", 0, 0x0F, 1, 16, "", 1
    ),
    18: ParamChange(
        18, (75,), "TIMBRE 3: MIDI CHANNEL / TIMBRE SW", "bit", 0, 0x0F, 1, 16, "", 1
    ),
    19: ParamChange(
        19, (87,), "TIMBRE 4: MIDI CHANNEL / TIMBRE SW", "bit", 0, 0x0F, 1, 16, "", 1
    ),
    20: ParamChange(
        20, (99,), "TIMBRE 5: MIDI CHANNEL / TIMBRE SW", "bit", 0, 0x0F, 1, 16, "", 1
    ),
    21: ParamChange(
        21, (111,), "TIMBRE 6: MIDI CHANNEL / TIMBRE SW", "bit", 0, 0x0F, 1, 16, "", 1
    ),
    22: ParamChange(
        22, (123,), "TIMBRE 7: MIDI CHANNEL / TIMBRE SW", "bit", 0, 0x0F, 1, 16, "", 1
    ),
    23: ParamChange(
        23, (135,), "TIMBRE 8: MIDI CHANNEL / TIMBRE SW", "bit", 0, 0x0F, 1, 16, "", 1
    ),
    24: ParamChange(24, (46,), "TIMBRE 1: KEY WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    25: ParamChange(25, (58,), "TIMBRE 2: KEY WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    26: ParamChange(26, (70,), "TIMBRE 3: KEY WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    27: ParamChange(27, (82,), "TIMBRE 4: KEY WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    28: ParamChange(28, (94,), "TIMBRE 5: KEY WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    29: ParamChange(29, (106,), "TIMBRE 6: KEY WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    30: ParamChange(30, (118,), "TIMBRE 7: KEY WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    31: ParamChange(31, (130,), "TIMBRE 8: KEY WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    32: ParamChange(
        32, (47,), "TIMBRE 1: KEY WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    33: ParamChange(
        33, (59,), "TIMBRE 2: KEY WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    34: ParamChange(
        34, (71,), "TIMBRE 3: KEY WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    35: ParamChange(
        35, (83,), "TIMBRE 4: KEY WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    36: ParamChange(
        36, (95,), "TIMBRE 5: KEY WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    37: ParamChange(
        37, (107,), "TIMBRE 6: KEY WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    38: ParamChange(
        38, (119,), "TIMBRE 7: KEY WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    39: ParamChange(
        39, (131,), "TIMBRE 8: KEY WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    40: ParamChange(40, (48,), "TIMBRE 1: VEL WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    41: ParamChange(41, (60,), "TIMBRE 2: VEL WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    42: ParamChange(42, (72,), "TIMBRE 3: VEL WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    43: ParamChange(43, (84,), "TIMBRE 4: VEL WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    44: ParamChange(44, (96,), "TIMBRE 5: VEL WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    45: ParamChange(45, (108,), "TIMBRE 6: VEL WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    46: ParamChange(46, (120,), "TIMBRE 7: VEL WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    47: ParamChange(47, (132,), "TIMBRE 8: VEL WINDOW TOP", "byte", 0, 127, 0, 127, ""),
    48: ParamChange(
        48, (49,), "TIMBRE 1: VEL WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    49: ParamChange(
        49, (61,), "TIMBRE 2: VEL WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    50: ParamChange(
        50, (73,), "TIMBRE 3: VEL WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    51: ParamChange(
        51, (85,), "TIMBRE 4: VEL WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    52: ParamChange(
        52, (97,), "TIMBRE 5: VEL WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    53: ParamChange(
        53, (109,), "TIMBRE 6: VEL WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    54: ParamChange(
        54, (121,), "TIMBRE 7: VEL WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    55: ParamChange(
        55, (133,), "TIMBRE 8: VEL WINDOW BOTTOM", "byte", 0, 127, 0, 127, ""
    ),
    56: ParamChange(56, (42,), "TIMBRE 1: TRANSPOSE", "byte", 0, 127, 0, 127, ""),
    57: ParamChange(57, (54,), "TIMBRE 2: TRANSPOSE", "byte", 0, 127, 0, 127, ""),
    58: ParamChange(58, (66,), "TIMBRE 3: TRANSPOSE", "byte", 0, 127, 0, 127, ""),
    59: ParamChange(59, (78,), "TIMBRE 4: TRANSPOSE", "byte", 0, 127, 0, 127, ""),
    60: ParamChange(60, (90,), "TIMBRE 5: TRANSPOSE", "byte", 0, 127, 0, 127, ""),
    61: ParamChange(61, (102,), "TIMBRE 6: TRANSPOSE", "byte", 0, 127, 0, 127, ""),
    62: ParamChange(62, (114,), "TIMBRE 7: TRANSPOSE", "byte", 0, 127, 0, 127, ""),
    63: ParamChange(63, (126,), "TIMBRE 8: TRANSPOSE", "byte", 0, 127, 0, 127, ""),
    64: ParamChange(64, (43,), "TIMBRE 1: DETUNE", "byte", 0, 127, 0, 127, ""),
    65: ParamChange(65, (55,), "TIMBRE 2: DETUNE", "byte", 0, 127, 0, 127, ""),
    66: ParamChange(66, (67,), "TIMBRE 3: DETUNE", "byte", 0, 127, 0, 127, ""),
    67: ParamChange(67, (79,), "TIMBRE 4: DETUNE", "byte", 0, 127, 0, 127, ""),
    68: ParamChange(68, (91,), "TIMBRE 5: DETUNE", "byte", 0, 127, 0, 127, ""),
    69: ParamChange(69, (103,), "TIMBRE 6: DETUNE", "byte", 0, 127, 0, 127, ""),
    70: ParamChange(70, (115,), "TIMBRE 7: DETUNE", "byte", 0, 127, 0, 127, ""),
    71: ParamChange(71, (127,), "TIMBRE 8: DETUNE", "byte", 0, 127, 0, 127, ""),
    72: ParamChange(
        72, (50,), "TIMBRE 1: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    73: ParamChange(
        73, (62,), "TIMBRE 2: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    74: ParamChange(
        74, (74,), "TIMBRE 3: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    75: ParamChange(
        75, (86,), "TIMBRE 4: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    76: ParamChange(
        76, (98,), "TIMBRE 5: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    77: ParamChange(
        77, (110,), "TIMBRE 6: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    78: ParamChange(
        78, (122,), "TIMBRE 7: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    79: ParamChange(
        79, (134,), "TIMBRE 8: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    80: ParamChange(
        80, (50,), "TIMBRE 1: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    81: ParamChange(
        81, (62,), "TIMBRE 2: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    82: ParamChange(
        82, (74,), "TIMBRE 3: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    83: ParamChange(
        83, (86,), "TIMBRE 4: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    84: ParamChange(
        84, (98,), "TIMBRE 5: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    85: ParamChange(
        85, (110,), "TIMBRE 6: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    86: ParamChange(
        86, (122,), "TIMBRE 7: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    87: ParamChange(
        87, (134,), "TIMBRE 8: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    88: ParamChange(
        88, (50,), "TIMBRE 1: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    89: ParamChange(
        89, (62,), "TIMBRE 2: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    90: ParamChange(
        90, (74,), "TIMBRE 3: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    91: ParamChange(
        91, (86,), "TIMBRE 4: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    92: ParamChange(
        92, (98,), "TIMBRE 5: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    93: ParamChange(
        93, (110,), "TIMBRE 6: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    94: ParamChange(
        94, (122,), "TIMBRE 7: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    95: ParamChange(
        95, (134,), "TIMBRE 8: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    96: ParamChange(
        96, (50,), "TIMBRE 1: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    97: ParamChange(
        97, (62,), "TIMBRE 2: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    98: ParamChange(
        98, (74,), "TIMBRE 3: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    99: ParamChange(
        99, (86,), "TIMBRE 4: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    100: ParamChange(
        100, (98,), "TIMBRE 5: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    101: ParamChange(
        101, (110,), "TIMBRE 6: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    102: ParamChange(
        102, (122,), "TIMBRE 7: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    103: ParamChange(
        103, (134,), "TIMBRE 8: CONTROL FILTER / others", "uncertain", 0, 127, 0, 0, ""
    ),
    104: ParamChange(104, (44,), "TIMBRE 1: A:B PAN", "byte", 0, 127, 0, 127, ""),
    105: ParamChange(105, (56,), "TIMBRE 2: A:B PAN", "byte", 0, 127, 0, 127, ""),
    106: ParamChange(106, (68,), "TIMBRE 3: A:B PAN", "byte", 0, 127, 0, 127, ""),
    107: ParamChange(107, (80,), "TIMBRE 4: A:B PAN", "byte", 0, 127, 0, 127, ""),
    108: ParamChange(108, (92,), "TIMBRE 5: A:B PAN", "byte", 0, 127, 0, 127, ""),
    109: ParamChange(109, (104,), "TIMBRE 6: A:B PAN", "byte", 0, 127, 0, 127, ""),
    110: ParamChange(110, (116,), "TIMBRE 7: A:B PAN", "byte", 0, 127, 0, 127, ""),
    111: ParamChange(111, (128,), "TIMBRE 8: A:B PAN", "byte", 0, 127, 0, 127, ""),
    112: ParamChange(
        112,
        (45,),
        "TIMBRE 1: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    113: ParamChange(
        113,
        (57,),
        "TIMBRE 2: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    114: ParamChange(
        114,
        (69,),
        "TIMBRE 3: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    115: ParamChange(
        115,
        (81,),
        "TIMBRE 4: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    116: ParamChange(
        116,
        (93,),
        "TIMBRE 5: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    117: ParamChange(
        117,
        (105,),
        "TIMBRE 6: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    118: ParamChange(
        118,
        (117,),
        "TIMBRE 7: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    119: ParamChange(
        119,
        (129,),
        "TIMBRE 8: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    120: ParamChange(
        120,
        (45,),
        "TIMBRE 1: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    121: ParamChange(
        121,
        (57,),
        "TIMBRE 2: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    122: ParamChange(
        122,
        (69,),
        "TIMBRE 3: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    123: ParamChange(
        123,
        (81,),
        "TIMBRE 4: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    124: ParamChange(
        124,
        (93,),
        "TIMBRE 5: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    125: ParamChange(
        125,
        (105,),
        "TIMBRE 6: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    126: ParamChange(
        126,
        (117,),
        "TIMBRE 7: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    127: ParamChange(
        127,
        (129,),
        "TIMBRE 8: SEND D LEVEL / SEND C LEVEL",
        "uncertain",
        0,
        127,
        0,
        0,
        "",
    ),
    136: ParamChange(
        136,
        (11, 13, 14, 20, 21, 22, 23, 24, 26, 27),
        "offset 11",
        "multi",
        0,
        0,
        0,
        0,
        "",
    ),
    137: ParamChange(
        137,
        (12, 15, 16, 30, 31, 32, 33, 34, 35, 36, 37),
        "offset 12",
        "multi",
        0,
        0,
        0,
        0,
        "",
    ),
    138: ParamChange(138, (19,), "offset 19", "uncertain", 0, 127, 0, 0, ""),
    139: ParamChange(139, (19,), "offset 19", "uncertain", 0, 127, 0, 0, ""),
    140: ParamChange(140, (17,), "offset 17", "uncertain", 0, 127, 0, 0, ""),
    141: ParamChange(141, (18,), "offset 18", "uncertain", 0, 127, 0, 0, ""),
    142: ParamChange(142, (17,), "offset 17", "uncertain", 0, 127, 0, 0, ""),
    143: ParamChange(143, (18,), "offset 18", "uncertain", 0, 127, 0, 0, ""),
    146: ParamChange(146, (19,), "offset 19", "uncertain", 0, 127, 0, 0, ""),
    147: ParamChange(147, (28,), "offset 28", "byte", 0, 127, 0, 127, ""),
    148: ParamChange(148, (29,), "offset 29", "byte", 0, 127, 0, 127, ""),
    149: ParamChange(149, (20,), "offset 20", "byte", 0, 127, 0, 127, ""),
    150: ParamChange(150, (21,), "offset 21", "byte", 0, 127, 0, 127, ""),
    151: ParamChange(151, (22,), "offset 22", "byte", 0, 127, 0, 127, ""),
    152: ParamChange(152, (23,), "offset 23", "byte", 0, 127, 0, 127, ""),
    153: ParamChange(153, (24,), "offset 24", "byte", 0, 127, 0, 127, ""),
    154: ParamChange(154, (26,), "offset 26", "byte", 0, 127, 0, 127, ""),
    155: ParamChange(155, (27,), "offset 27", "byte", 0, 127, 0, 127, ""),
    156: ParamChange(156, (13, 14), "offset 13", "multi", 0, 0, 0, 0, ""),
    158: ParamChange(158, (38,), "offset 38", "byte", 0, 127, 0, 127, ""),
    159: ParamChange(159, (39,), "offset 39", "byte", 0, 127, 0, 127, ""),
    160: ParamChange(160, (30, 31), "offset 30", "multi", 0, 0, 0, 0, ""),
    161: ParamChange(161, (34, 35), "offset 34", "multi", 0, 0, 0, 0, ""),
    162: ParamChange(162, (32,), "offset 32", "byte", 0, 127, 0, 127, ""),
    163: ParamChange(163, (33,), "offset 33", "byte", 0, 127, 0, 127, ""),
}


# The combination transpose/detune fields use the same 8-bit two's-complement
# law as their program counterparts. The probe confirmed -24/-50 and the
# positive clamps on 2026-10-31.
_SIGNED_FIELDS: dict[int, tuple[int, int, str]] = {
    **dict.fromkeys(range(56, 64), (-24, 24, "E8~18 : 24~24")),
    **dict.fromkeys(range(64, 72), (-50, 50, "CE~32 : 50~50")),
}
for _number, (_minimum, _maximum, _range_text) in _SIGNED_FIELDS.items():
    _change = COMBINATION_PARAM_CHANGES[_number]
    COMBINATION_PARAM_CHANGES[_number] = ParamChange(
        _change.number,
        _change.offsets,
        _change.name,
        "signed",
        0,
        0,
        _minimum,
        _maximum,
        _range_text,
    )


_PROGRAM_FIELDS: frozenset[int] = frozenset(range(8))


def get_value(record: bytes | bytearray, number: int) -> int | None:
    if number in _PROGRAM_FIELDS:
        change = COMBINATION_PARAM_CHANGES[number]
        return int(record[change.offsets[0]])
    return _get_value(record, number, COMBINATION_PARAM_CHANGES)


def set_value(record: bytearray, number: int, value: int) -> None:
    if number in _PROGRAM_FIELDS:
        change = COMBINATION_PARAM_CHANGES[number]
        if not change.minimum <= value <= change.maximum:
            raise ValueError(
                f"parameter {number} is {change.minimum}-{change.maximum}, got {value}"
            )
        record[change.offsets[0]] = value
        return
    _set_value(record, number, value, COMBINATION_PARAM_CHANGES)


def program_bank(value: int) -> str | None:
    """Return ``"A"`` or ``"G"`` for an encoded combination program byte."""
    if 0 <= value <= 99:
        return "A"
    if 100 <= value <= 235:
        return "G"
    return None


def program_number(value: int) -> int:
    """Decode an encoded byte to the bank's program change (A: value; G: value-100)."""
    bank = program_bank(value)
    if bank == "A":
        return value
    if bank == "G":
        return value - 100
    raise ValueError(f"combination program byte out of range: {value}")


def program_label(value: int, catalog=None) -> str:
    """Render an encoded program byte as the TUI does (``A03``, ``G080``...)."""
    bank = program_bank(value)
    if bank is None:
        if value == 255:
            return "OFF (unverified)"
        return f"unmapped {value}"
    pc = program_number(value)
    label = f"A{value:02d}" if bank == "A" else f"G{pc + 1:03d}"
    name = ""
    if catalog is not None:
        try:
            name = catalog.display_name(bank, pc)
        except Exception:
            name = ""
    if name:
        return f"{label} - {name}"
    return label


def encode_program(bank_id: str, program_change: int) -> int:
    """Encode a (bank, program_change) pair to the combination program byte."""
    if bank_id == "A":
        if not 0 <= program_change <= 99:
            raise ValueError(f"Bank A program change out of range: {program_change}")
        return program_change
    if bank_id == "G":
        if not 0 <= program_change <= 135:
            raise ValueError(f"Bank G program change out of range: {program_change}")
        return 100 + program_change
    raise ValueError(f"unknown bank id: {bank_id!r}")
