# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Tests for x5.params: conservative parameter maps.

All records here are synthetic and all names are invented. The real captured
records were used during development to check the name and part-index
offsets; they are not committed.
"""

from __future__ import annotations

from itertools import pairwise

import pytest

from x5.params import (
    COMBINATION_PARAMS,
    MULTI_EXP_PARAMS_FLAT,
    MULTI_PARAMS,
    PROGRAM_PARAMS,
    completeness,
    decode,
    describe,
    encode,
    encode_into,
    get,
    set,
)


def program_record(name: str = "Book Name") -> bytes:
    record = bytearray((index * 7) % 128 for index in range(164))
    record[:10] = name.ljust(10)[:10].encode("ascii")
    return bytes(record)


def combination_record(name: str = "Amber Keys") -> bytes:
    record = bytearray((index * 5) % 128 for index in range(136))
    record[:10] = name.ljust(10)[:10].encode("ascii")
    return bytes(record)


def multi_exp_record() -> bytes:
    parts = []
    for index in range(16):
        part = bytearray(12)
        part[11] = index
        parts.append(bytes(part))
    tail = bytearray([2] * 16)
    tail[9] = 0
    return b"".join(parts) + bytes(tail)


BANK_A = [program_record(f"Name{index:04d}") for index in range(3)]
BANK_C = [combination_record(f"Combi{index:03d}") for index in range(3)]


def _check_contiguous(params, expected_size: int) -> None:
    total = sum(p.width for p in params)
    assert total == expected_size
    offsets = sorted((p.offset, p.offset + p.width) for p in params)
    for current, following in pairwise(offsets):
        assert current[1] == following[0], f"gap/overlap: {current} -> {following}"
    assert offsets[0][0] == 0
    assert offsets[-1][1] == expected_size


def test_program_params_cover_full_record() -> None:
    _check_contiguous(PROGRAM_PARAMS, 164)


def test_combination_params_cover_full_record() -> None:
    _check_contiguous(COMBINATION_PARAMS, 136)


def test_multi_params_cover_full_record() -> None:
    _check_contiguous(MULTI_PARAMS, 29)


def test_multi_exp_params_cover_full_record() -> None:
    _check_contiguous(MULTI_EXP_PARAMS_FLAT, 208)


def _check_name_roundtrip(record: bytes, params) -> str:
    decoded = decode(record, params)
    name = decoded["name"]
    assert isinstance(name, str)
    assert all(32 <= ord(char) <= 126 for char in name)
    re_encoded = encode(params, decoded)
    assert re_encoded == record
    mutable = bytearray(record)
    assert get(mutable, "name", params) == name
    set(mutable, "name", name, params)
    assert bytes(mutable) == record
    return name


def test_program_name_roundtrip() -> None:
    for record in BANK_A:
        _check_name_roundtrip(record, PROGRAM_PARAMS)


def test_combination_name_roundtrip() -> None:
    for record in BANK_C:
        _check_name_roundtrip(record, COMBINATION_PARAMS)


def test_program_unknown_bytes_preserved() -> None:
    record = BANK_A[0]
    assert encode(PROGRAM_PARAMS, decode(record, PROGRAM_PARAMS)) == record


def test_combination_unknown_bytes_preserved() -> None:
    record = BANK_C[0]
    assert encode(COMBINATION_PARAMS, decode(record, COMBINATION_PARAMS)) == record


def test_multi_unknown_bytes_preserved() -> None:
    record = bytes(range(29))
    assert encode(MULTI_PARAMS, decode(record, MULTI_PARAMS)) == record


def test_multi_exp_unknown_bytes_preserved() -> None:
    record = multi_exp_record()
    assert (
        encode(MULTI_EXP_PARAMS_FLAT, decode(record, MULTI_EXP_PARAMS_FLAT)) == record
    )


def test_program_name_range_check() -> None:
    record = bytearray(164)
    set(record, "name", "ValidName", PROGRAM_PARAMS)
    assert get(record, "name", PROGRAM_PARAMS) == "ValidName"
    set(record, "name", "Test\u00e9", PROGRAM_PARAMS)
    assert get(record, "name", PROGRAM_PARAMS) == "Test"


def test_multi_part_index_range_check() -> None:
    record = bytearray(208)
    set(record, "part0.part.index", 0, MULTI_EXP_PARAMS_FLAT)
    assert get(record, "part0.part.index", MULTI_EXP_PARAMS_FLAT) == 0
    set(record, "part15.part.index", 15, MULTI_EXP_PARAMS_FLAT)
    assert get(record, "part15.part.index", MULTI_EXP_PARAMS_FLAT) == 15
    with pytest.raises(ValueError, match="below minimum"):
        set(record, "part0.part.index", -1, MULTI_EXP_PARAMS_FLAT)
    with pytest.raises(ValueError, match="above maximum"):
        set(record, "part0.part.index", 16, MULTI_EXP_PARAMS_FLAT)


def test_completeness_program() -> None:
    assert completeness(PROGRAM_PARAMS) == (1, 2)


def test_completeness_combination() -> None:
    assert completeness(COMBINATION_PARAMS) == (1, 2)


def test_completeness_multi() -> None:
    assert completeness(MULTI_PARAMS) == (0, 1)


def test_completeness_multi_exp() -> None:
    assert completeness(MULTI_EXP_PARAMS_FLAT) == (16, 128)


def test_program_name_matches_synthetic() -> None:
    assert get(BANK_A[0], "name", PROGRAM_PARAMS) == "Name0000"


def test_combination_name_matches_synthetic() -> None:
    assert get(BANK_C[0], "name", COMBINATION_PARAMS) == "Combi000"


def test_multi_part_index_matches_synthetic() -> None:
    record = multi_exp_record()
    for part in range(16):
        assert get(record, f"part{part}.part.index", MULTI_EXP_PARAMS_FLAT) == part


def test_multi_tail_part9_differs() -> None:
    decoded = decode(multi_exp_record(), MULTI_EXP_PARAMS_FLAT)
    for part in range(16):
        expected = 0x00 if part == 9 else 0x02
        assert decoded[f"tail.part{part}"] == expected


def test_encode_into_preserves_unknown() -> None:
    record = bytearray(BANK_A[0])
    original = bytes(record)
    encode_into(record, PROGRAM_PARAMS, {"name": "NewName   "})
    assert get(record, "name", PROGRAM_PARAMS) == "NewName"
    assert record[10:] == original[10:]


def test_describe_runs() -> None:
    output = describe(PROGRAM_PARAMS)
    assert "Fields:" in output
    assert "164 bytes" in output
    assert "name" in output
    assert "raw[10:154]" in output
