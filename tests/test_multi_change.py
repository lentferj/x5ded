# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""The verified Multi edit-buffer fields."""

from __future__ import annotations

from collections import Counter

import pytest

from x5 import dumps
from x5.multi_change import MULTI_PARAM_CHANGES, get_value, set_value


def body() -> bytearray:
    return bytearray(dumps.MULTI_RECORD * 16 + dumps.MULTI_TAIL)


def test_map_has_160_entries() -> None:
    assert set(MULTI_PARAM_CHANGES) == (
        set(range(128))
        | set(range(200, 216))
        | set(range(300, 316))
        | set(range(400, 416))
    )
    assert len(MULTI_PARAM_CHANGES) == 176
    assert Counter(c.kind for c in MULTI_PARAM_CHANGES.values()) == {
        "uncertain": 15,
        "multi": 1,
        "byte": 48,
        "bit": 64,
        "signed": 48,
    }


def test_level_and_pan_round_trip() -> None:
    data = body()
    set_value(data, 16, 100)
    assert get_value(data, 16) == 100
    assert data[1] == 100
    set_value(data, 32, 30)
    assert get_value(data, 32) == 30
    with pytest.raises(ValueError):
        set_value(data, 32, 31)


def test_send_c_and_send_d_share_a_byte() -> None:
    data = body()
    data[5] = 0x22
    set_value(data, 48, 10)
    set_value(data, 64, 4)
    assert data[5] == 0xA4
    assert get_value(data, 48) == 10
    assert get_value(data, 64) == 4
    set_value(data, 48, 0)
    assert data[5] == 0x04


def test_transpose_and_detune_are_signed() -> None:
    data = body()
    set_value(data, 80, -24)
    assert data[2] == 0xE8
    assert get_value(data, 80) == -24
    data[2] = 0xE8
    assert get_value(data, 80) == -24
    set_value(data, 96, -50)
    assert data[3] == 0xCE
    assert get_value(data, 96) == -50
    with pytest.raises(ValueError):
        set_value(data, 80, -25)


def test_pitch_bend_range_is_signed() -> None:
    data = body()
    set_value(data, 112, -12)
    assert data[192] == 0xF4
    assert get_value(data, 112) == -12
    with pytest.raises(ValueError):
        set_value(data, 112, 13)


def test_unverified_blocks_are_read_only() -> None:
    data = body()
    assert get_value(data, 0) is None
    with pytest.raises(ValueError, match="not editable"):
        set_value(data, 0, 1)
    assert get_value(data, 9) is None
    with pytest.raises(ValueError, match="not editable"):
        set_value(data, 9, 1)


def test_program_round_trip() -> None:
    data = body()
    set_value(data, 400, 99)
    assert data[0] == 99
    assert get_value(data, 400) == 99
    set_value(data, 400, 127)
    assert data[0] == 127
    with pytest.raises(ValueError):
        set_value(data, 400, 128)


def test_channel_round_trip() -> None:
    data = body()
    data[11] = 0x10  # bit 4 set, low nibble 0
    set_value(data, 200, 1)
    assert get_value(data, 200) == 1
    assert data[11] == 0x10
    set_value(data, 200, 16)
    assert get_value(data, 200) == 16
    assert data[11] == 0x1F


def test_track_switch_round_trip() -> None:
    data = body()
    data[11] = 0x05  # low nibble 5
    set_value(data, 300, 0)
    assert get_value(data, 300) == 0
    assert data[11] == 0x05
    set_value(data, 300, 1)
    assert get_value(data, 300) == 1
    assert data[11] == 0x15


def test_channel_and_switch_share_byte() -> None:
    data = body()
    set_value(data, 200, 8)
    set_value(data, 300, 1)
    assert get_value(data, 200) == 8
    assert get_value(data, 300) == 1
    assert data[11] == 0x17
    set_value(data, 200, 4)
    assert data[11] == 0x13
    assert get_value(data, 300) == 1


def test_channel_switch_range_validation() -> None:
    data = body()
    with pytest.raises(ValueError):
        set_value(data, 200, 17)
    with pytest.raises(ValueError):
        set_value(data, 200, 0)
    with pytest.raises(ValueError):
        set_value(data, 300, 2)
    with pytest.raises(ValueError):
        set_value(data, 300, -1)
