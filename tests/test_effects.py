# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""The verified effect-block model."""

from __future__ import annotations

import pytest

from x5 import dumps
from x5.effects import EFFECT_NAMES, EffectBlock, block_offset


def block(effect1: int = 19, effect2: int = 1) -> EffectBlock:
    raw = bytearray(29)
    raw[0] = effect1
    raw[1] = effect2
    raw[9:17] = bytes([60, 9, 3, 0, 10, 0, 7, 7])
    raw[19:27] = bytes([30, 0, 30, 60, 62, 0, 252, 0])
    return EffectBlock(raw)


def test_offsets() -> None:
    assert block_offset("program") == 135
    assert block_offset("combination") == 11
    assert dumps.PROGRAM_RECORD - block_offset("program") == 29
    assert block_offset("combination") + 29 <= dumps.COMBINATION_RECORD


def test_type_names_and_params() -> None:
    b = block()
    assert b.type(1) == 19
    assert b.type_name(1) == "STEREO CHORUS 1"
    assert b.type_name(2) == "HALL 1"
    assert b.get_param(1, 0) == 60
    assert b.get_param(2, 0) == 30
    assert EFFECT_NAMES[47] == "DELAY/ROTARY SPEAKER"


def test_param_round_trip_and_range() -> None:
    b = block()
    b.set_param(1, 0, 99)
    assert b.get_param(1, 0) == 99
    with pytest.raises(ValueError):
        b.set_param(1, 0, 100)
    with pytest.raises(ValueError):
        b.set_param(1, 2, 1)  # MG status is not exposed


def test_signed_params() -> None:
    b = block(effect1=13)
    b.set_param(1, 2, -50)
    assert b.raw[11] == 0xCE
    assert b.get_param(1, 2) == -50


def test_undocumented_type_is_safe() -> None:
    b = block(effect1=99)
    assert b.type(1) == 99
    assert b.type_name(1) == "type 99"
    assert b.params(1) == ()
    with pytest.raises(ValueError, match="not editable"):
        b.set_param(1, 0, 1)
    with pytest.raises(ValueError, match="slot must be 1 or 2"):
        b.set_param(3, 0, 1)


def test_mod_source_and_amount() -> None:
    b = block()
    b.set_mod_source(1, 3)
    b.set_mod_amount(1, -15)
    assert b.mod_source(1) == 3
    assert b.mod_amount(1) == -15
    with pytest.raises(ValueError):
        b.set_mod_source(1, 14)
    with pytest.raises(ValueError):
        b.set_mod_amount(1, 16)
