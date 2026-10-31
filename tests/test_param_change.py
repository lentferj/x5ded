# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""The hardware-verified parameter-number map and its value layer."""

from __future__ import annotations

import pytest

from x5 import dumps
from x5.param_change import PROGRAM_PARAM_CHANGES, get_value, set_value


def record() -> bytearray:
    return bytearray(dumps.PROGRAM_RECORD)


def test_every_parameter_0_to_162_is_mapped() -> None:
    assert set(PROGRAM_PARAM_CHANGES) == set(range(163))
    assert 163 not in PROGRAM_PARAM_CHANGES


def test_known_offsets() -> None:
    assert PROGRAM_PARAM_CHANGES[1].offsets == (11,)
    assert PROGRAM_PARAM_CHANGES[3].offsets == (21,)
    assert PROGRAM_PARAM_CHANGES[18].offsets == (34,)
    assert PROGRAM_PARAM_CHANGES[24].offsets == (12, 13)
    assert PROGRAM_PARAM_CHANGES[24].kind == "pair"
    assert PROGRAM_PARAM_CHANGES[155].kind == "multi"
    assert PROGRAM_PARAM_CHANGES[156].kind == "multi"


def test_byte_value_round_trip() -> None:
    data = record()
    set_value(data, 18, 42)
    assert get_value(data, 18) == 42
    assert data[34] == 42


def test_bitfield_preserves_the_other_bit() -> None:
    data = record()
    set_value(data, 1, 1)  # ASSIGN bit0
    assert get_value(data, 1) == 1
    assert get_value(data, 2) == 0
    set_value(data, 2, 1)  # HOLD bit1
    assert get_value(data, 1) == 1
    assert get_value(data, 2) == 1
    assert data[11] == 0b11


def test_bitfield_range_is_enforced() -> None:
    data = record()
    with pytest.raises(ValueError):
        set_value(data, 11, 8)  # WAVE FORM is 0-7


def test_pair_value_round_trip() -> None:
    data = record()
    set_value(data, 24, 0x1234)
    assert get_value(data, 24) == 0x1234
    assert data[12] == 0x34
    assert data[13] == 0x24


def test_multi_byte_is_not_editable() -> None:
    data = record()
    assert get_value(data, 155) is None
    with pytest.raises(ValueError, match="not editable"):
        set_value(data, 155, 1)


def test_unresolved_shared_byte_is_read_only() -> None:
    data = record()
    assert get_value(data, 96) is None
    with pytest.raises(ValueError, match="not editable"):
        set_value(data, 96, 1)


def test_resolved_shared_bits_preserve_siblings() -> None:
    data = record()
    set_value(data, 45, 1)
    set_value(data, 46, 1)
    assert get_value(data, 45) == 1
    assert get_value(data, 46) == 1
    assert data[79] & 0b11 == 0b11
    set_value(data, 45, 0)
    assert get_value(data, 45) == 0
    assert get_value(data, 46) == 1


def test_clamped_three_bit_field() -> None:
    data = record()
    set_value(data, 78, 5)
    assert get_value(data, 78) == 5
    with pytest.raises(ValueError):
        set_value(data, 78, 6)


def test_signed_value_round_trip() -> None:
    data = record()
    set_value(data, 18, -5)
    assert data[34] == 0xFB
    assert get_value(data, 18) == -5
    data[34] = 0xCE
    assert get_value(data, 18) == -50
    set_value(data, 17, -12)
    assert get_value(data, 17) == -12
    set_value(data, 17, 12)
    assert get_value(data, 17) == 12
    set_value(data, 27, -24)
    assert data[40] == 0xE8
    assert get_value(data, 27) == -24
    with pytest.raises(ValueError):
        set_value(data, 17, -13)


def test_octave_stops_at_the_manual_top() -> None:
    data = record()
    set_value(data, 26, -2)
    assert data[14] == 0xFE
    set_value(data, 26, 1)
    assert get_value(data, 26) == 1
    with pytest.raises(ValueError):
        set_value(data, 26, 2)


def test_wide_lsb_is_read_only() -> None:
    data = record()
    assert get_value(data, 91) is None
    with pytest.raises(ValueError, match="not editable"):
        set_value(data, 91, 1)


def test_map_kind_counts() -> None:
    from collections import Counter

    assert Counter(c.kind for c in PROGRAM_PARAM_CHANGES.values()) == {
        "byte": 78,
        "signed": 26,
        "bit": 47,
        "uncertain": 9,
        "multi": 2,
        "pair": 1,
    }


def test_out_of_range_byte_is_refused() -> None:
    data = record()
    with pytest.raises(ValueError):
        set_value(data, 18, 100)
