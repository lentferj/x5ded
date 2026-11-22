# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""The hardware-verified combination parameter map."""

from __future__ import annotations

import pytest

from x5 import dumps
from x5.combination_change import (
    COMBINATION_PARAM_CHANGES,
    get_value,
    program_label,
    set_value,
)


def record() -> bytearray:
    return bytearray(dumps.COMBINATION_RECORD)


def test_map_has_the_probable_parameters() -> None:
    assert 0 in COMBINATION_PARAM_CHANGES
    assert 8 in COMBINATION_PARAM_CHANGES
    assert 128 not in COMBINATION_PARAM_CHANGES
    assert len(COMBINATION_PARAM_CHANGES) == 153


def test_known_offsets() -> None:
    assert COMBINATION_PARAM_CHANGES[0].offsets == (40,)
    assert COMBINATION_PARAM_CHANGES[8].offsets == (41,)
    assert COMBINATION_PARAM_CHANGES[1].offsets == (52,)
    assert COMBINATION_PARAM_CHANGES[24].kind == "byte"


def test_byte_value_round_trip() -> None:
    data = record()
    set_value(data, 0, 12)
    assert get_value(data, 0) == 12
    assert data[40] == 12


def test_shared_offset_is_read_only() -> None:
    shared = [
        number
        for number, change in COMBINATION_PARAM_CHANGES.items()
        if change.kind == "uncertain"
    ]
    assert shared
    data = record()
    assert get_value(data, shared[0]) is None
    with pytest.raises(ValueError, match="not editable"):
        set_value(data, shared[0], 1)


def test_multi_is_read_only() -> None:
    data = record()
    assert get_value(data, 136) is None
    with pytest.raises(ValueError, match="not editable"):
        set_value(data, 136, 1)


def test_transpose_and_detune_are_signed() -> None:
    data = record()
    set_value(data, 56, -24)
    assert data[42] == 0xE8
    assert get_value(data, 56) == -24
    data[42] = 0xE8
    assert get_value(data, 56) == -24
    set_value(data, 64, -50)
    assert data[43] == 0xCE
    assert get_value(data, 64) == -50
    with pytest.raises(ValueError):
        set_value(data, 56, -25)


def test_map_kind_counts() -> None:
    from collections import Counter

    assert Counter(c.kind for c in COMBINATION_PARAM_CHANGES.values()) == {
        "byte": 69,
        "signed": 16,
        "bit": 8,
        "uncertain": 55,
        "multi": 5,
    }


def test_program_label_banks_and_unmapped() -> None:
    assert program_label(3) == "A03"
    assert program_label(100) == "G001"
    assert program_label(179) == "G080"
    assert program_label(235) == "G136"
    assert program_label(255) == "OFF (unverified)"
    assert program_label(236) == "unmapped 236"


def test_program_label_appends_catalog_name_and_swallows_errors() -> None:
    class Catalog:
        def display_name(self, bank_id, program_change):
            return "Piano"

    assert program_label(3, Catalog()) == "A03 - Piano"

    class Broken:
        def display_name(self, bank_id, program_change):
            raise RuntimeError("boom")

    assert program_label(3, Broken()) == "A03"
