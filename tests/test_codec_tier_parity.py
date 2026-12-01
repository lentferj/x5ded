# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# x5ded is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 2 of the License, or (at your option) any later
# version.
#
# x5ded is distributed in the hope that it will be useful, but WITHOUT ANY
# WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU General Public License for more
# details.

"""Tier parity with the legacy duplicate tiers.

The pre-cutover store recorded a sound digest and a full digest for every
row. Two rows of the same kind that share a sound digest are the same sound;
they are a *full* duplicate when their FX payload agrees and an *FX-only*
one when it does not. :func:`vinsynlib.syxdb.tier` is the library's verdict
for that question, and this module pins it to the pairs the legacy fixture
already contains so the cutover cannot silently change what "duplicate"
means.

The fixture is read read-only. No real data directory, hardware or MIDI is
touched.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from vinsynlib.syxdb import SyxLibrary, extra_digest, tier
from x5 import effects
from x5 import messages as m
from x5.codec import X5Codec

_FIXTURE = Path(__file__).parent / "fixtures" / "legacy_v1_library.db"
_COLUMNS = (
    "id, kind, record, name, sound_digest, full_digest, "
    "source_kind, source_path, source_slot, source_label"
)


def _rows() -> list[dict[str, object]]:
    """Every fixture row, read-only, in id order."""
    connection = sqlite3.connect(f"file:{_FIXTURE}?mode=ro&immutable=1", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            f"SELECT {_COLUMNS} FROM records ORDER BY id"  # noqa: S608
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


_ROWS = _rows()


def _record(row: dict[str, object]) -> bytes:
    return bytes(row["record"])  # type: ignore[arg-type]


def _flipped(record: bytes, index: int) -> bytes:
    variant = bytearray(record)
    variant[index] ^= 0x01
    return bytes(variant)


def _sound_pairs() -> list[tuple[dict[str, object], dict[str, object]]]:
    """Pairs of same-kind rows that share a stored sound digest."""
    by_key: dict[tuple[str, str], list[dict[str, object]]] = {}
    for row in _ROWS:
        key = (str(row["kind"]), str(row["sound_digest"]))
        by_key.setdefault(key, []).append(row)
    pairs: list[tuple[dict[str, object], dict[str, object]]] = []
    for group in by_key.values():
        if len(group) == 2:
            pairs.append((group[0], group[1]))
    return pairs


_SOUND_PAIRS = _sound_pairs()


class TestTierParity:
    """The library's tier verdict reproduces the legacy fixture pairs."""

    def test_fixture_has_both_verdicts_and_expected_kinds(self) -> None:
        """A vacuous parity check would pass by never exercising a tier."""
        verdicts: set[str] = set()
        kinds: dict[str, str] = {}
        codec = X5Codec()
        for left, right in _SOUND_PAIRS:
            kind = str(left["kind"])
            expected = (
                "full"
                if codec.fx_bytes(_record(left), kind)
                == codec.fx_bytes(_record(right), kind)
                else "fx-only"
            )
            verdicts.add(expected)
            kinds[kind] = expected
        assert verdicts == {"full", "fx-only"}
        assert kinds["program"] == "full"
        assert kinds["combination"] == "fx-only"

    @pytest.mark.parametrize(
        "left, right",
        _SOUND_PAIRS,
        ids=lambda row: f"{row['kind']}-{row['id']}",
    )
    def test_tier_matches_fixture_derived_verdict(
        self, left: dict[str, object], right: dict[str, object]
    ) -> None:
        """Every sound-matching pair gets the verdict its FX bytes imply."""
        codec = X5Codec()
        kind = str(left["kind"])
        expected = (
            "full"
            if codec.fx_bytes(_record(left), kind)
            == codec.fx_bytes(_record(right), kind)
            else "fx-only"
        )
        assert tier(_record(left), _record(right), codec) == expected


class TestTierRefusals:
    """Different sounds and different kinds are not tiers."""

    def test_different_sounds_raise_value_error(self) -> None:
        """Two different sounds are not duplicates, so no tier is invented."""
        codec = X5Codec()
        programs = [row for row in _ROWS if row["kind"] == "program"]
        # The fixture carries two different program sounds.
        first = _record(programs[0])
        other = next(
            _record(row)
            for row in programs[1:]
            if str(row["sound_digest"]) != str(programs[0]["sound_digest"])
        )
        with pytest.raises(ValueError) as excinfo:
            tier(first, other, codec)
        assert "sound" in str(excinfo.value).lower()

    def test_different_kinds_raise_value_error(self) -> None:
        """A program and a combination never tier together."""
        codec = X5Codec()
        program = _record(next(row for row in _ROWS if row["kind"] == "program"))
        combination = _record(
            next(row for row in _ROWS if row["kind"] == "combination")
        )
        with pytest.raises(ValueError) as excinfo:
            tier(program, combination, codec)
        message = str(excinfo.value).lower()
        assert "kind" in message or "program" in message or "combination" in message


class TestExtraDigest:
    """x5ded has no remap tier; the looser key is empty for both kinds."""

    @pytest.mark.parametrize("kind", ["program", "combination"])
    def test_extra_digest_is_empty(self, kind: str) -> None:
        row = next(candidate for candidate in _ROWS if candidate["kind"] == kind)
        assert extra_digest(_record(row), kind, X5Codec()) == ""


class TestFindMatchesTier:
    """Stored rows classify renames and FX-only changes by tier."""

    @pytest.fixture
    def library(self, tmp_path: Path) -> SyxLibrary:
        store = SyxLibrary(str(tmp_path / "tier.db"), codec=X5Codec())
        for row in _ROWS:
            store.insert_record(
                _record(row),
                kind=str(row["kind"]),
                source_kind=str(row["source_kind"]),
                source_path=str(row["source_path"]),
                source_slot=row["source_slot"],  # type: ignore[arg-type]
                source_label=str(row["source_label"]),
            )
        return store

    def test_renamed_record_matches_as_full_with_names_differ(
        self, library: SyxLibrary
    ) -> None:
        """A name-only change is the same sound and a full duplicate."""
        codec = X5Codec()
        stored = next(row for row in _ROWS if row["kind"] == "program")
        record = bytearray(_record(stored))
        # Change only bytes inside the first 10 name bytes.
        record[0] ^= 0x01
        record[3] ^= 0x01
        assert bytes(record[: m.NAME_LEN]) != bytes(_record(stored)[: m.NAME_LEN])
        # The sound outside the name and FX block is unchanged.
        assert codec.fx_bytes(bytes(record), "program") == codec.fx_bytes(
            _record(stored), "program"
        )

        matches = library.find_matches(bytes(record), "program")
        assert matches
        assert any(match.tier == "full" and match.names_differ for match in matches)
        assert all(match.row.kind == "program" for match in matches)

    def test_fx_only_change_matches_as_fx_only(self, library: SyxLibrary) -> None:
        """An FX-only change keeps the sound but changes the tier."""
        stored = next(row for row in _ROWS if row["kind"] == "combination")
        start = effects.block_offset("combination")
        record = _flipped(_record(stored), start)

        matches = library.find_matches(record, "combination")
        assert matches
        assert any(match.tier == "fx-only" for match in matches)

    def test_rename_plus_fx_change_is_still_fx_only(self, library: SyxLibrary) -> None:
        """A rename does not promote an FX-only difference to a new sound."""
        stored = next(row for row in _ROWS if row["kind"] == "combination")
        record = bytearray(_record(stored))
        record[1] ^= 0x01  # inside the 10-byte name
        start = effects.block_offset("combination")
        record[start + 1] ^= 0x01  # inside the FX block

        matches = library.find_matches(bytes(record), "combination")
        assert matches
        assert any(match.tier == "fx-only" for match in matches)

    def test_changed_sound_byte_returns_no_matches(self, library: SyxLibrary) -> None:
        """A byte outside name and FX makes it a different sound."""
        stored = next(row for row in _ROWS if row["kind"] == "program")
        masked = set(range(m.NAME_LEN)) | set(
            range(
                effects.block_offset("program"),
                effects.block_offset("program") + effects.EFFECT_BLOCK_SIZE,
            )
        )
        sound_index = next(
            index for index in range(len(_record(stored))) if index not in masked
        )
        record = _flipped(_record(stored), sound_index)

        assert library.find_matches(record, "program") == []
