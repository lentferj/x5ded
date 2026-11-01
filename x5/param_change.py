"""Hardware-verified 0x41 parameter numbers -> program record offsets.

Generated from the 2026-10-31 edit-buffer probe. Every entry 0-162
was confirmed by a one-byte (or pair) change on the X5DR; 163 was
refused with data format error. The names come from the manual and
are guidance; the offsets are the verified part.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

__all__ = [
    "PROGRAM_PARAM_CHANGES",
    "ParamChange",
    "get_value",
    "set_value",
]


@dataclass(frozen=True, slots=True)
class ParamChange:
    """One 0x41 parameter: number, record offsets, name and value law."""

    number: int
    offsets: tuple[int, ...]
    name: str
    kind: str  # "byte" | "bit" | "pair" | "multi"
    shift: int = 0
    mask: int = 0x7F
    minimum: int = 0
    maximum: int = 127
    range_text: str = ""
    #: Added to the raw value for display, and subtracted on write. The Multi
    #: channel uses this to show 1-16 while the wire stores 0-15.
    display_offset: int = 0


PROGRAM_PARAM_CHANGES: dict[int, ParamChange] = {
    0: ParamChange(0, (10,), "OSC MODE", "byte", 0, 127, 0, 127, "10"),
    1: ParamChange(1, (11,), "ASSIGN", "bit", 0, 1, 0, 1, "11 bit0"),
    2: ParamChange(2, (11,), "HOLD", "bit", 1, 1, 0, 1, "11 bit1"),
    3: ParamChange(3, (21,), "START LEVEL", "byte", 0, 127, 0, 127, "21"),
    4: ParamChange(4, (22,), "ATTACK TIME", "byte", 0, 127, 0, 127, "22"),
    5: ParamChange(5, (23,), "ATTACK LEVEL", "byte", 0, 127, 0, 127, "23"),
    6: ParamChange(6, (24,), "DECAY TIME", "byte", 0, 127, 0, 127, "24"),
    7: ParamChange(7, (25,), "RELEASE TIME", "byte", 0, 127, 0, 127, "25"),
    8: ParamChange(8, (26,), "RELEASE LEVEL", "byte", 0, 127, 0, 127, "26"),
    9: ParamChange(9, (28,), "EG INT BY VEL SENSE", "byte", 0, 127, 0, 127, "28"),
    10: ParamChange(10, (27,), "EG TIME BY VEL SENSE", "byte", 0, 127, 0, 127, "27"),
    11: ParamChange(11, (29,), "WAVE FORM", "bit", 0, 7, 0, 7, "29 bit0~2"),
    12: ParamChange(12, (30,), "FREQUENCY", "byte", 0, 127, 0, 127, "30"),
    13: ParamChange(13, (32,), "INTENSITY", "byte", 0, 127, 0, 127, "32"),
    14: ParamChange(14, (31,), "DELAY", "byte", 0, 127, 0, 127, "31"),
    15: ParamChange(15, (29,), "OSC SELECT", "bit", 5, 3, 0, 3, "29 bit5.6"),
    16: ParamChange(16, (29,), "KEY SYNC", "bit", 7, 1, 0, 1, "29 bit7"),
    17: ParamChange(17, (33,), "PITCH BEND RANGE", "byte", 0, 127, 0, 127, "33"),
    18: ParamChange(18, (34,), "VDF CUTOFF", "byte", 0, 127, 0, 127, "34"),
    19: ParamChange(19, (35,), "VDF MG INT", "byte", 0, 127, 0, 127, "35"),
    20: ParamChange(20, (36,), "VDA AMPLITUDE", "byte", 0, 127, 0, 127, "36"),
    21: ParamChange(21, (39,), "VDF MG INT", "byte", 0, 127, 0, 127, "39"),
    22: ParamChange(22, (37,), "PITCH BEND RANGE", "byte", 0, 127, 0, 127, "37"),
    23: ParamChange(23, (38,), "VDF SWEEP INT", "byte", 0, 127, 0, 127, "38"),
    24: ParamChange(
        24, (12, 13), "OSC-1 / MULTI SOUND", "pair", 0, 0, 0, 16383, "12.13"
    ),
    25: ParamChange(25, (65,), "LEVEL", "byte", 0, 127, 0, 127, "65"),
    26: ParamChange(26, (14,), "OCTAVE", "byte", 0, 127, 0, 127, "14"),
    27: ParamChange(27, (40,), "PITCH EG INT", "byte", 0, 127, 0, 127, "40"),
    28: ParamChange(28, (86,), "A:B PAN", "byte", 0, 127, 0, 127, "86"),
    29: ParamChange(29, (82,), "SEND C LEVEL", "bit", 4, 15, 0, 15, "82 bit4~7"),
    30: ParamChange(30, (82,), "SEND D LEVEL", "bit", 0, 15, 0, 15, "82 bit0~3"),
    31: ParamChange(31, (50,), "CUTOFF VALUE", "byte", 0, 127, 0, 127, "50"),
    32: ParamChange(32, (53,), "EG INTENSITY", "byte", 0, 127, 0, 127, "53"),
    33: ParamChange(33, (83,), "INTENSITY", "byte", 0, 127, 0, 127, "83"),
    34: ParamChange(34, (84,), "INT BY VEL SENSE", "byte", 0, 127, 0, 127, "84"),
    35: ParamChange(35, (57,), "ATTACK TIME", "byte", 0, 127, 0, 127, "57"),
    36: ParamChange(36, (58,), "ATTACK LEVEL", "byte", 0, 127, 0, 127, "58"),
    37: ParamChange(37, (59,), "DECAY TIME", "byte", 0, 127, 0, 127, "59"),
    38: ParamChange(38, (60,), "BREAK POINT", "byte", 0, 127, 0, 127, "60"),
    39: ParamChange(39, (61,), "SLOPE TIME", "byte", 0, 127, 0, 127, "61"),
    40: ParamChange(40, (62,), "SUSTAIN LEVEL", "byte", 0, 127, 0, 127, "62"),
    41: ParamChange(41, (63,), "RELEASE TIME", "byte", 0, 127, 0, 127, "63"),
    42: ParamChange(42, (64,), "RELEASE LEVEL", "byte", 0, 127, 0, 127, "64"),
    43: ParamChange(43, (56,), "EG INT BY VEL SENSE", "byte", 0, 127, 0, 127, "56"),
    44: ParamChange(44, (55,), "EG TIME BY VEL SENSE", "byte", 0, 127, 0, 127, "55"),
    45: ParamChange(
        45, (79,), "F EG TIME VEL SW&POL", "byte", 0, 127, 0, 127, "bit0~7 (*4)"
    ),
    46: ParamChange(
        46, (79,), "F EG TIME VEL SW&POL", "byte", 0, 127, 0, 127, "bit0~7 (*4)"
    ),
    47: ParamChange(
        47, (79,), "F EG TIME VEL SW&POL", "byte", 0, 127, 0, 127, "bit0~7 (*4)"
    ),
    48: ParamChange(
        48, (79,), "F EG TIME VEL SW&POL", "byte", 0, 127, 0, 127, "bit0~7 (*4)"
    ),
    49: ParamChange(
        49,
        (51,),
        "TIMBRE 1: MIDI CHANNEL / TIMBRE SW",
        "byte",
        0,
        127,
        0,
        127,
        "bit0~3 = MIDI CH (1~16); bit4 = TIMBRE SW (0=ON,1=OFF)",
    ),
    50: ParamChange(
        50, (85,), "F-1,A-1 KBD TRACK MODE", "byte", 0, 127, 0, 127, "(#5)"
    ),
    51: ParamChange(
        51, (52,), "CUTOFF KBD TRACK", "byte", 0, 127, 0, 127, "9D~63 : 99~99"
    ),
    52: ParamChange(
        52, (54,), "EG TIME KBD TRACK", "byte", 0, 127, 0, 127, "00~63 : 00~99"
    ),
    53: ParamChange(
        53, (78,), "F EG TIME K.T SW&POL", "byte", 0, 127, 0, 127, "bit0~7 (*4)"
    ),
    54: ParamChange(
        54, (78,), "F EG TIME K.T SW&POL", "byte", 0, 127, 0, 127, "bit0~7 (*4)"
    ),
    55: ParamChange(
        55, (78,), "F EG TIME K.T SW&POL", "byte", 0, 127, 0, 127, "bit0~7 (*4)"
    ),
    56: ParamChange(
        56, (78,), "F EG TIME K.T SW&POL", "byte", 0, 127, 0, 127, "bit0~7 (*4)"
    ),
    57: ParamChange(57, (71,), "ATTACK TIME", "byte", 0, 127, 0, 127, "00~63 : 00~99"),
    58: ParamChange(58, (72,), "ATTACK LEVEL", "byte", 0, 127, 0, 127, "00~63 : 00~99"),
    59: ParamChange(59, (73,), "DECAY TIME", "byte", 0, 127, 0, 127, "00~63 : 00~99"),
    60: ParamChange(60, (74,), "BREAK POINT", "byte", 0, 127, 0, 127, "00~63 : 00~99"),
    61: ParamChange(61, (75,), "SLOPE TIME", "byte", 0, 127, 0, 127, "00~63 : 00~99"),
    62: ParamChange(62, (76,), "SUSTAIN LEVEL", "byte", 0, 127, 0, 127, "00~63 : 0~99"),
    63: ParamChange(63, (77,), "RELEASE TIME", "byte", 0, 127, 0, 127, "00~63 : 66~00"),
    64: ParamChange(
        64, (68,), "AMP VELOCITY SENSE", "byte", 0, 127, 0, 127, "9D~63 : 99~99"
    ),
    65: ParamChange(
        65, (70,), "EG TIME VEL SENSE", "byte", 0, 127, 0, 127, "00~63 : 00~99"
    ),
    66: ParamChange(
        66, (81,), "A EG TIME VEL SWBPOL", "byte", 0, 127, 0, 127, "bit0~7"
    ),
    67: ParamChange(
        67, (81,), "A EG TIME VEL SWBPOL", "byte", 0, 127, 0, 127, "bit0~7"
    ),
    68: ParamChange(
        68, (81,), "A EG TIME VEL SWBPOL", "byte", 0, 127, 0, 127, "bit0~7"
    ),
    69: ParamChange(
        69, (81,), "A EG TIME VEL SWBPOL", "byte", 0, 127, 0, 127, "bit0~7"
    ),
    70: ParamChange(
        70, (66,), "KBD TRACK KEY", "byte", 0, 127, 0, 127, "00~7F : C:1~69"
    ),
    71: ParamChange(
        71, (85,), "F-1,A-1 KBD TRACK MODE", "byte", 0, 127, 0, 127, "(#5)"
    ),
    72: ParamChange(
        72, (67,), "AMP KBD TRACK INT", "byte", 0, 127, 0, 127, "9D~63 : 99~99"
    ),
    73: ParamChange(
        73, (69,), "EG TIME KBD TRACK", "byte", 0, 127, 0, 127, "00~63 : 00~99"
    ),
    74: ParamChange(
        74, (80,), "A EG TIME K.T SW&POL", "byte", 0, 127, 0, 127, "bit0~7 (*4)"
    ),
    75: ParamChange(
        75, (80,), "A EG TIME K.T SW&POL", "byte", 0, 127, 0, 127, "bit0~7 (*4)"
    ),
    76: ParamChange(
        76, (80,), "A EG TIME K.T SW&POL", "byte", 0, 127, 0, 127, "bit0~7 (*4)"
    ),
    77: ParamChange(
        77, (80,), "A EG TIME K.T SW&POL", "byte", 0, 127, 0, 127, "bit0~7 (*4)"
    ),
    78: ParamChange(
        78, (41,), "TIMBRE 1: OUTPUT LEVEL", "byte", 0, 127, 0, 127, "00~7F : 00~127"
    ),
    79: ParamChange(
        79, (42,), "TIMBRE 1: TRANSPOSE", "byte", 0, 127, 0, 127, "E8~18 : 24~24"
    ),
    80: ParamChange(
        80,
        (45,),
        "TIMBRE 1: SEND D LEVEL / SEND C LEVEL",
        "byte",
        0,
        127,
        0,
        127,
        "bit0~3 = SEND D (0~9,PRG); bit4~7 = SEND C (0~9,PRG)",
    ),
    81: ParamChange(
        81, (43,), "TIMBRE 1: DETUNE", "byte", 0, 127, 0, 127, "CE~32 : 50~50"
    ),
    82: ParamChange(82, (44,), "TIMBRE 1: A:B PAN", "byte", 0, 127, 0, 127, "00~1E.FF"),
    83: ParamChange(
        83, (41,), "TIMBRE 1: OUTPUT LEVEL", "byte", 0, 127, 0, 127, "00~7F : 00~127"
    ),
    84: ParamChange(
        84, (46,), "TIMBRE 1: KEY WINDOW TOP", "byte", 0, 127, 0, 127, "00~7F : C:1~G9"
    ),
    85: ParamChange(
        85,
        (49,),
        "TIMBRE 1: VEL WINDOW BOTTOM",
        "byte",
        0,
        127,
        0,
        127,
        "01~7F : 01~127",
    ),
    86: ParamChange(
        86,
        (47,),
        "TIMBRE 1: KEY WINDOW BOTTOM",
        "byte",
        0,
        127,
        0,
        127,
        "00~7F : C:1~G9",
    ),
    87: ParamChange(
        87, (48,), "TIMBRE 1: VEL WINDOW TOP", "byte", 0, 127, 0, 127, "01~7F : 01~127"
    ),
    88: ParamChange(88, (18,), "INTERVAL", "byte", 0, 127, 0, 127, "F4~0C : 12~12"),
    89: ParamChange(89, (19,), "DETUNE", "byte", 0, 127, 0, 127, "CE~32 : 50~50"),
    90: ParamChange(90, (20,), "DELAY START", "byte", 0, 127, 0, 127, "00~63 : 00~99"),
    91: ParamChange(
        91, (15,), "OSC-2 / M.D.SOUND (LSB)", "byte", 0, 127, 0, 127, "0~1AD : 0~429"
    ),
    92: ParamChange(92, (112,), "parameter 92", "byte", 0, 127, 0, 127, ""),
    93: ParamChange(93, (17,), "OSC-2 OCTAVE", "byte", 0, 127, 0, 127, "FE~01 : 32~4"),
    94: ParamChange(
        94, (87,), "OSC-2 PARAMETERS", "byte", 0, 127, 0, 127, "SAME AS OSC-1 (40~86)"
    ),
    95: ParamChange(95, (133,), "(RESERVE)", "byte", 0, 127, 0, 127, "00"),
    96: ParamChange(96, (129,), "parameter 96", "byte", 0, 127, 0, 127, ""),
    97: ParamChange(97, (129,), "parameter 97", "byte", 0, 127, 0, 127, ""),
    98: ParamChange(98, (97,), "parameter 98", "byte", 0, 127, 0, 127, ""),
    99: ParamChange(99, (100,), "parameter 99", "byte", 0, 127, 0, 127, ""),
    100: ParamChange(100, (130,), "parameter 100", "byte", 0, 127, 0, 127, ""),
    101: ParamChange(101, (131,), "parameter 101", "byte", 0, 127, 0, 127, ""),
    102: ParamChange(102, (104,), "parameter 102", "byte", 0, 127, 0, 127, ""),
    103: ParamChange(103, (105,), "parameter 103", "byte", 0, 127, 0, 127, ""),
    104: ParamChange(104, (106,), "parameter 104", "byte", 0, 127, 0, 127, ""),
    105: ParamChange(105, (107,), "parameter 105", "byte", 0, 127, 0, 127, ""),
    106: ParamChange(106, (108,), "parameter 106", "byte", 0, 127, 0, 127, ""),
    107: ParamChange(107, (109,), "parameter 107", "byte", 0, 127, 0, 127, ""),
    108: ParamChange(108, (110,), "parameter 108", "byte", 0, 127, 0, 127, ""),
    109: ParamChange(109, (111,), "parameter 109", "byte", 0, 127, 0, 127, ""),
    110: ParamChange(110, (103,), "parameter 110", "byte", 0, 127, 0, 127, ""),
    111: ParamChange(111, (102,), "parameter 111", "byte", 0, 127, 0, 127, ""),
    112: ParamChange(112, (126,), "parameter 112", "byte", 0, 127, 0, 127, ""),
    113: ParamChange(113, (126,), "parameter 113", "byte", 0, 127, 0, 127, ""),
    114: ParamChange(114, (126,), "parameter 114", "byte", 0, 127, 0, 127, ""),
    115: ParamChange(115, (126,), "parameter 115", "byte", 0, 127, 0, 127, ""),
    116: ParamChange(116, (98,), "parameter 116", "byte", 0, 127, 0, 127, ""),
    117: ParamChange(117, (132,), "parameter 117", "byte", 0, 127, 0, 127, ""),
    118: ParamChange(118, (99,), "parameter 118", "byte", 0, 127, 0, 127, ""),
    119: ParamChange(119, (101,), "parameter 119", "byte", 0, 127, 0, 127, ""),
    120: ParamChange(120, (125,), "parameter 120", "byte", 0, 127, 0, 127, ""),
    121: ParamChange(121, (125,), "parameter 121", "byte", 0, 127, 0, 127, ""),
    122: ParamChange(122, (125,), "parameter 122", "byte", 0, 127, 0, 127, ""),
    123: ParamChange(123, (125,), "parameter 123", "byte", 0, 127, 0, 127, ""),
    124: ParamChange(124, (118,), "parameter 124", "byte", 0, 127, 0, 127, ""),
    125: ParamChange(125, (119,), "parameter 125", "byte", 0, 127, 0, 127, ""),
    126: ParamChange(126, (120,), "parameter 126", "byte", 0, 127, 0, 127, ""),
    127: ParamChange(127, (121,), "parameter 127", "byte", 0, 127, 0, 127, ""),
    128: ParamChange(128, (122,), "parameter 128", "byte", 0, 127, 0, 127, ""),
    129: ParamChange(129, (123,), "parameter 129", "byte", 0, 127, 0, 127, ""),
    130: ParamChange(130, (124,), "parameter 130", "byte", 0, 127, 0, 127, ""),
    131: ParamChange(131, (115,), "parameter 131", "byte", 0, 127, 0, 127, ""),
    132: ParamChange(132, (117,), "parameter 132", "byte", 0, 127, 0, 127, ""),
    133: ParamChange(133, (128,), "parameter 133", "byte", 0, 127, 0, 127, ""),
    134: ParamChange(134, (128,), "parameter 134", "byte", 0, 127, 0, 127, ""),
    135: ParamChange(135, (128,), "parameter 135", "byte", 0, 127, 0, 127, ""),
    136: ParamChange(136, (128,), "parameter 136", "byte", 0, 127, 0, 127, ""),
    137: ParamChange(137, (113,), "parameter 137", "byte", 0, 127, 0, 127, ""),
    138: ParamChange(138, (132,), "parameter 138", "byte", 0, 127, 0, 127, ""),
    139: ParamChange(139, (114,), "parameter 139", "byte", 0, 127, 0, 127, ""),
    140: ParamChange(140, (116,), "parameter 140", "byte", 0, 127, 0, 127, ""),
    141: ParamChange(141, (127,), "parameter 141", "byte", 0, 127, 0, 127, ""),
    142: ParamChange(142, (127,), "parameter 142", "byte", 0, 127, 0, 127, ""),
    143: ParamChange(143, (127,), "parameter 143", "byte", 0, 127, 0, 127, ""),
    144: ParamChange(144, (127,), "parameter 144", "byte", 0, 127, 0, 127, ""),
    145: ParamChange(145, (88,), "parameter 145", "byte", 0, 127, 0, 127, ""),
    146: ParamChange(146, (89,), "parameter 146", "byte", 0, 127, 0, 127, ""),
    147: ParamChange(147, (92,), "parameter 147", "byte", 0, 127, 0, 127, ""),
    148: ParamChange(148, (90,), "parameter 148", "byte", 0, 127, 0, 127, ""),
    149: ParamChange(149, (91,), "parameter 149", "byte", 0, 127, 0, 127, ""),
    150: ParamChange(150, (88,), "parameter 150", "byte", 0, 127, 0, 127, ""),
    151: ParamChange(151, (93,), "parameter 151", "byte", 0, 127, 0, 127, ""),
    152: ParamChange(152, (96,), "parameter 152", "byte", 0, 127, 0, 127, ""),
    153: ParamChange(153, (94,), "parameter 153", "byte", 0, 127, 0, 127, ""),
    154: ParamChange(154, (95,), "parameter 154", "byte", 0, 127, 0, 127, ""),
    155: ParamChange(
        155,
        (135, 137, 138, 144, 145, 146, 147, 148, 150, 151),
        "parameter 155",
        "multi",
        0,
        0,
        0,
        0,
        "",
    ),
    156: ParamChange(
        156,
        (136, 139, 140, 154, 156, 157, 158, 160),
        "parameter 156",
        "multi",
        0,
        0,
        0,
        0,
        "",
    ),
    157: ParamChange(157, (143,), "parameter 157", "byte", 0, 127, 0, 127, ""),
    158: ParamChange(158, (143,), "parameter 158", "byte", 0, 127, 0, 127, ""),
    159: ParamChange(159, (141,), "parameter 159", "byte", 0, 127, 0, 127, ""),
    160: ParamChange(160, (142,), "parameter 160", "byte", 0, 127, 0, 127, ""),
    161: ParamChange(161, (141,), "parameter 161", "byte", 0, 127, 0, 127, ""),
    162: ParamChange(162, (142,), "parameter 162", "byte", 0, 127, 0, 127, ""),
}


# The shared-byte probe resolved these groups: one bit per parameter, or a
# small field with a known shift/mask and a clamped maximum. The remaining
# shared bytes stay "uncertain".
_BIT_LAYOUTS: dict[int, tuple[int, int, int, int]] = {
    45: (79, 0, 1, 1),
    46: (79, 1, 1, 1),
    47: (79, 2, 1, 1),
    48: (79, 3, 1, 1),
    53: (78, 0, 1, 1),
    54: (78, 1, 1, 1),
    55: (78, 2, 1, 1),
    56: (78, 3, 1, 1),
    66: (81, 0, 1, 1),
    67: (81, 1, 1, 1),
    68: (81, 2, 1, 1),
    69: (81, 3, 1, 1),
    74: (80, 0, 1, 1),
    75: (80, 1, 1, 1),
    76: (80, 2, 1, 1),
    77: (80, 3, 1, 1),
    78: (41, 0, 7, 5),
    83: (41, 7, 1, 1),
    50: (85, 0, 3, 3),
    71: (85, 4, 3, 3),
    112: (126, 0, 1, 1),
    113: (126, 1, 1, 1),
    114: (126, 2, 1, 1),
    115: (126, 3, 1, 1),
    117: (132, 0, 3, 3),
    138: (132, 4, 3, 3),
    120: (125, 0, 1, 1),
    121: (125, 1, 1, 1),
    122: (125, 2, 1, 1),
    123: (125, 3, 1, 1),
    133: (128, 0, 1, 1),
    134: (128, 1, 1, 1),
    135: (128, 2, 1, 1),
    136: (128, 3, 1, 1),
    141: (127, 0, 1, 1),
    142: (127, 1, 1, 1),
    143: (127, 2, 1, 1),
    144: (127, 3, 1, 1),
    145: (88, 0, 7, 5),
    150: (88, 7, 1, 1),
}
for _number, (_offset, _shift, _mask, _maximum) in _BIT_LAYOUTS.items():
    _change = PROGRAM_PARAM_CHANGES[_number]
    PROGRAM_PARAM_CHANGES[_number] = ParamChange(
        _change.number,
        (_offset,),
        _change.name,
        "bit",
        _shift,
        _mask,
        0,
        _maximum,
        _change.range_text,
    )


# The signed families print as "9D~63 : 99~99" etc. The probe showed the
# unit stores them as 8-bit two's complement (-1 -> 0xFF). These ranges are
# the manual's signed bounds.
_SIGNED_RANGES: dict[str, tuple[int, int]] = {
    "9D~63 : 99~99": (-99, 99),
    "CE~32 : 50~50": (-50, 50),
    "E8~18 : 24~24": (-24, 24),
    "F4~0C : 12~12": (-12, 12),
    "FE~01 : 32~4": (-2, 1),
}
for _number, _change in list(PROGRAM_PARAM_CHANGES.items()):
    _bounds = _SIGNED_RANGES.get(_change.range_text)
    if _bounds is None and _number == 26:
        _bounds = (-2, 1)  # OCTAVE, manual range 32'..4'
    if _bounds is not None and _change.kind == "byte":
        PROGRAM_PARAM_CHANGES[_number] = ParamChange(
            _change.number,
            _change.offsets,
            _change.name,
            "signed",
            0,
            0,
            _bounds[0],
            _bounds[1],
            _change.range_text,
        )


# The 0-44 rows keep their TABLE 1 offset in range_text, so the signed
# families there are taken from TABLE 1's range instead. A probe of 17, 18
# and 34 confirmed the 8-bit two's-complement law.
_SIGNED_PARAMS: dict[int, tuple[int, int]] = {
    3: (-99, 99),
    5: (-99, 99),
    8: (-99, 99),
    9: (-99, 99),
    10: (-99, 99),
    17: (-12, 12),
    18: (-99, 99),
    20: (-99, 99),
    22: (-12, 12),
    27: (-99, 99),
    23: (-99, 99),
    34: (-99, 99),
    36: (-99, 99),
    39: (-99, 99),
    40: (-99, 99),
    42: (-99, 99),
    43: (-99, 99),
}
for _number, _bounds in _SIGNED_PARAMS.items():
    _change = PROGRAM_PARAM_CHANGES[_number]
    if _change.kind == "byte":
        PROGRAM_PARAM_CHANGES[_number] = ParamChange(
            _change.number,
            _change.offsets,
            _change.name,
            "signed",
            0,
            0,
            _bounds[0],
            _bounds[1],
            _change.range_text,
        )


# Parameter 91 is the LSB of a 14-bit M.D.SOUND field. No verified MSB
# pairing exists, so it stays read-only rather than losing the high bits.
_READ_ONLY = {91: "14-bit LSB; not editable"}
for _number, _reason in _READ_ONLY.items():
    _change = PROGRAM_PARAM_CHANGES[_number]
    PROGRAM_PARAM_CHANGES[_number] = ParamChange(
        _change.number,
        _change.offsets,
        _change.name,
        "uncertain",
        0,
        0,
        0,
        0,
        _reason,
    )


def get_value(
    record: bytes | bytearray,
    number: int,
    changes: dict[int, ParamChange] | None = None,
) -> int | None:
    """The current value of parameter ``number``, or None if read-only."""
    table = PROGRAM_PARAM_CHANGES if changes is None else changes
    change = table[number]
    if change.kind in ("multi", "uncertain"):
        return None
    if change.kind == "pair":
        low, high = change.offsets
        return (record[low] | (record[high] << 7)) + change.display_offset
    if change.kind == "bit":
        raw = (record[change.offsets[0]] >> change.shift) & change.mask
        return raw + change.display_offset
    value = record[change.offsets[0]]
    if change.kind == "signed":
        value = value - 256 if value >= 128 else value
    else:
        value &= 0x7F
    return value + change.display_offset


# A byte shared by more than one parameter number is not a whole-byte field:
# the probe proved the offset, not the bit layout. Keep those read-only until
# a front-panel cross-check confirms the subfields.
_SHARED = {
    offset
    for offset, count in Counter(
        change.offsets[0]
        for change in PROGRAM_PARAM_CHANGES.values()
        if change.kind == "byte"
    ).items()
    if count > 1
}
for _number, _change in list(PROGRAM_PARAM_CHANGES.items()):
    if _change.kind == "byte" and _change.offsets[0] in _SHARED:
        PROGRAM_PARAM_CHANGES[_number] = ParamChange(
            _change.number,
            _change.offsets,
            _change.name,
            "uncertain",
            0,
            0,
            0,
            0,
            f"{_change.range_text} (shared byte; not editable)",
        )


def set_value(
    record: bytearray,
    number: int,
    value: int,
    changes: dict[int, ParamChange] | None = None,
) -> None:
    """Set parameter ``number`` in ``record``, preserving other bits."""
    table = PROGRAM_PARAM_CHANGES if changes is None else changes
    change = table[number]
    if change.kind in ("multi", "uncertain"):
        raise ValueError(f"parameter {number} is not editable yet")
    if not change.minimum <= value <= change.maximum:
        raise ValueError(
            f"parameter {number} is {change.minimum}-{change.maximum}, got {value}"
        )
    raw = value - change.display_offset
    if change.kind == "pair":
        low, high = change.offsets
        record[low] = raw & 0x7F
        record[high] = (raw >> 7) & 0x7F
        return
    if change.kind == "signed":
        record[change.offsets[0]] = raw & 0xFF
        return
    if change.kind == "bit":
        offset = change.offsets[0]
        record[offset] = (record[offset] & ~(change.mask << change.shift)) | (
            (raw & change.mask) << change.shift
        )
        return
    record[change.offsets[0]] = raw & 0x7F
