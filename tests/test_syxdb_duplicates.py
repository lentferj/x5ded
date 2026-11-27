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
"""Duplicate detection and cleanup for the sysex library store.

This layer sits on the fingerprints from :mod:`x5.syxdb`:
:meth:`SyxLibrary.find_matches`
classifies an incoming record against the active rows that share its sound
digest as a *full* duplicate (sound and FX identical) or an *FX-only* one
(sound identical, FX block different), and says when the names differ.
:meth:`SyxLibrary.discard` can fold a discarded row's annotations into a
survivor before deleting it. :meth:`SyxLibrary.duplicate_groups` does the same
scan over stored content, picks the row that should survive, and never deletes
anything, so a ``--report`` run is side-effect free.

Every database path is injected from ``tmp_path``. Names are invented; none is
Korg's. The effect-block variants are built by flipping a byte inside the
common 29-byte block from :mod:`x5.effects`, so a tier is tested against the
real mask rather than a guessed offset.
"""

from __future__ import annotations

import sqlite3

import pytest

from x5 import dumps, effects, syxdb
from x5 import messages as m
from x5.syxdb import SyxLibrary

NAME = "Glass Pad"
RENAMED = "Amber Keys"


def _record(name: str = NAME, seed: int = 0, kind: str = syxdb.PROGRAM) -> bytes:
    size = dumps.PROGRAM_RECORD if kind == syxdb.PROGRAM else dumps.COMBINATION_RECORD
    record = bytearray((index * 7 + 3 + seed) & 0x7F for index in range(size))
    record[: m.NAME_LEN] = bytes(m.encode_name(name))
    return bytes(record)


def _flipped(record: bytes, index: int) -> bytes:
    variant = bytearray(record)
    variant[index] ^= 0x01
    return bytes(variant)


def _fx_flipped(record: bytes, kind: str = syxdb.PROGRAM) -> bytes:
    return _flipped(record, effects.block_offset(kind))


def _sound_byte_index(kind: str) -> int:
    size = dumps.PROGRAM_RECORD if kind == syxdb.PROGRAM else dumps.COMBINATION_RECORD
    start = effects.block_offset(kind)
    blocked = set(range(m.NAME_LEN)) | set(
        range(start, start + effects.EFFECT_BLOCK_SIZE)
    )
    for index in range(size):
        if index not in blocked:
            return index
    raise RuntimeError("no sound byte available for this kind")


def _insert(  # noqa: PLR0913 -- the provenance is the store's signature
    library: SyxLibrary,
    record: bytes,
    *,
    kind: str = syxdb.PROGRAM,
    slot: int | None = None,
    label: str = "bank 1",
    name: str | None = None,
    favourite: bool = False,
    rating: int = 0,
    tags: str = "",
    note: str = "",
) -> int:
    return library.insert_record(
        record,
        kind=kind,
        source_kind="syx",
        source_path="fixtures/library.syx",
        source_slot=slot,
        source_label=label,
        name=name,
        favourite=favourite,
        rating=rating,
        tags=tags,
        note=note,
    )


@pytest.fixture
def library(tmp_path):
    store = SyxLibrary(str(tmp_path / "library.db"))
    try:
        yield store
    finally:
        store.close()


class TestFindMatches:
    def test_a_hit_carries_the_full_tier(self, library):
        row_id = _insert(library, _record(NAME))
        matches = library.find_matches(_record(NAME), syxdb.PROGRAM)
        assert len(matches) == 1
        assert matches[0].row.id == row_id
        assert matches[0].tier == "full"

    def test_names_differ_is_false_when_names_agree(self, library):
        _insert(library, _record(NAME))
        matches = library.find_matches(_record(NAME), syxdb.PROGRAM)
        assert matches[0].names_differ is False

    def test_names_differ_is_true_when_only_the_name_changed(self, library):
        _insert(library, _record(NAME))
        matches = library.find_matches(_record(RENAMED), syxdb.PROGRAM)
        assert len(matches) == 1
        assert matches[0].tier == "full"
        assert matches[0].names_differ is True

    def test_an_fx_flipped_variant_is_fx_only(self, library):
        base = _record(NAME, seed=1)
        _insert(library, base)
        matches = library.find_matches(_fx_flipped(base), syxdb.PROGRAM)
        assert len(matches) == 1
        assert matches[0].tier == "fx-only"
        assert matches[0].names_differ is False

    def test_inactive_rows_are_not_hits(self, library):
        row_id = _insert(library, _record(NAME))
        library.set_active(row_id, False)
        assert library.find_matches(_record(NAME), syxdb.PROGRAM) == []

    def test_a_distinct_sound_does_not_match(self, library):
        record = _record(NAME)
        _insert(library, record)
        changed = _flipped(record, _sound_byte_index(syxdb.PROGRAM))
        assert library.find_matches(changed, syxdb.PROGRAM) == []

    def test_an_empty_library_returns_no_matches(self, library):
        assert library.find_matches(_record(NAME), syxdb.PROGRAM) == []

    def test_derived_name_is_what_gets_compared(self, library):
        _insert(library, _record(NAME), name="Renamed On Import")
        matches = library.find_matches(_record(NAME), syxdb.PROGRAM)
        assert len(matches) == 1
        assert matches[0].names_differ is True

    def test_matches_come_back_by_id(self, library):
        first = _insert(library, _record(NAME), slot=0)
        second = _insert(library, _record(NAME), slot=1)
        matches = library.find_matches(_record(NAME), syxdb.PROGRAM)
        assert [match.row.id for match in matches] == [first, second]

    def test_another_kind_is_not_a_match(self, library):
        _insert(library, _record(NAME, kind=syxdb.COMBINATION), kind=syxdb.COMBINATION)
        assert library.find_matches(_record(NAME), syxdb.PROGRAM) == []

    def test_a_wrong_sized_record_is_refused(self, library):
        with pytest.raises(ValueError, match="164 bytes"):
            library.find_matches(b"\x00" * 10, syxdb.PROGRAM)

    def test_a_combination_hit_is_independent_of_programs(self, library):
        record = _record(NAME, kind=syxdb.COMBINATION)
        row_id = _insert(library, record, kind=syxdb.COMBINATION)
        matches = library.find_matches(record, syxdb.COMBINATION)
        assert len(matches) == 1
        assert matches[0].row.id == row_id
        assert matches[0].tier == "full"


class TestDiscardMerge:
    def test_same_id_is_refused(self, library):
        row_id = _insert(library, _record())
        with pytest.raises(ValueError, match=r"cannot merge record .* into itself"):
            library.discard(row_id, merge_into=row_id)
        assert library.get(row_id) is not None

    def test_missing_doomed_id_is_refused(self, library):
        survivor = _insert(library, _record())
        with pytest.raises(ValueError, match="no library record"):
            library.discard(9999, merge_into=survivor)
        assert library.get(survivor) is not None

    def test_missing_survivor_id_is_refused(self, library):
        doomed = _insert(library, _record())
        with pytest.raises(ValueError, match="no library record"):
            library.discard(doomed, merge_into=9999)
        assert library.get(doomed) is not None

    def test_plain_discard_of_a_missing_id_is_refused(self, library):
        row_id = _insert(library, _record())
        library.discard(row_id)
        with pytest.raises(KeyError, match=f"id {row_id}"):
            library.discard(row_id)

    def test_rating_becomes_the_maximum(self, library):
        doomed = _insert(library, _record("Doomed"))
        survivor = _insert(library, _record("Survivor"))
        library.set_rating(doomed, 4)
        library.set_rating(survivor, 2)
        library.discard(doomed, merge_into=survivor)
        assert library.get(survivor).rating == 4

    def test_favourite_is_true_if_either_side_had_it(self, library):
        doomed = _insert(library, _record())
        survivor = _insert(library, _record())
        library.set_favourite(doomed, True)
        library.discard(doomed, merge_into=survivor)
        assert library.get(survivor).favourite is True

    def test_favourite_stays_true_when_only_survivor_had_it(self, library):
        doomed = _insert(library, _record())
        survivor = _insert(library, _record())
        library.set_favourite(survivor, True)
        library.discard(doomed, merge_into=survivor)
        assert library.get(survivor).favourite is True

    def test_favourite_stays_false_when_neither_had_it(self, library):
        doomed = _insert(library, _record())
        survivor = _insert(library, _record())
        library.discard(doomed, merge_into=survivor)
        assert library.get(survivor).favourite is False

    def test_tags_are_filled_when_the_survivor_has_none(self, library):
        doomed = _insert(library, _record())
        survivor = _insert(library, _record())
        library.set_tags(doomed, "doomed-tag")
        library.discard(doomed, merge_into=survivor)
        assert library.get(survivor).tags == "doomed-tag"

    def test_tags_are_kept_when_the_survivor_has_them(self, library):
        doomed = _insert(library, _record())
        survivor = _insert(library, _record())
        library.set_tags(doomed, "doomed-tag")
        library.set_tags(survivor, "survivor-tag")
        library.discard(doomed, merge_into=survivor)
        assert library.get(survivor).tags == "survivor-tag"

    def test_tags_are_never_concatenated(self, library):
        doomed = _insert(library, _record())
        survivor = _insert(library, _record())
        library.set_tags(doomed, "doomed-tag")
        library.set_tags(survivor, "survivor-tag")
        library.discard(doomed, merge_into=survivor)
        stored = library.get(survivor)
        assert stored is not None
        assert stored.tags == "survivor-tag"
        assert "doomed-tag" not in stored.tags

    def test_note_is_filled_when_the_survivor_has_none(self, library):
        doomed = _insert(library, _record())
        survivor = _insert(library, _record())
        library.set_note(doomed, "doomed note")
        library.discard(doomed, merge_into=survivor)
        assert library.get(survivor).note == "doomed note"

    def test_note_is_kept_when_the_survivor_has_it(self, library):
        doomed = _insert(library, _record())
        survivor = _insert(library, _record())
        library.set_note(doomed, "doomed note")
        library.set_note(survivor, "survivor note")
        library.discard(doomed, merge_into=survivor)
        assert library.get(survivor).note == "survivor note"

    def test_imported_at_becomes_the_earliest(self, library, monkeypatch):
        import x5.syxdb as syxdb_mod

        counter = iter([100.0, 200.0])
        monkeypatch.setattr(syxdb_mod.time, "time", lambda: next(counter))
        doomed = _insert(library, _record())
        survivor = _insert(library, _record())
        library.discard(doomed, merge_into=survivor)
        assert library.get(survivor).imported_at == 100.0

    def test_the_doomed_row_is_hard_deleted(self, library):
        doomed = _insert(library, _record())
        survivor = _insert(library, _record())
        library.discard(doomed, merge_into=survivor)
        assert library.get(doomed) is None
        assert library.count() == 1

    def test_plain_discard_deletes_without_merging(self, library):
        row_id = _insert(library, _record())
        library.discard(row_id)
        assert library.get(row_id) is None
        assert library.count() == 0

    def test_merge_is_atomic_on_a_missing_id(self, library):
        doomed = _insert(library, _record())
        survivor = _insert(library, _record())
        library.set_rating(survivor, 2)
        with pytest.raises(ValueError, match="no library record"):
            library.discard(doomed, merge_into=9999)
        assert library.get(doomed) is not None
        assert library.get(survivor).rating == 2

    def test_the_survivor_s_id_name_and_record_survive(self, library):
        doomed_record = _record("Doomed")
        survivor_record = _record("Survivor")
        doomed = _insert(library, doomed_record)
        survivor = _insert(library, survivor_record)
        library.discard(doomed, merge_into=survivor)
        merged = library.get(survivor)
        assert merged is not None
        assert merged.id == survivor
        assert merged.name == "Survivor"
        assert merged.record == survivor_record


class TestDuplicateGroups:
    def test_the_best_row_and_each_tier_are_reported(self, library):
        base = _record(NAME, seed=1)
        renamed = _record(RENAMED, seed=1)
        cousin = _fx_flipped(base)
        best_id = _insert(library, base, slot=0)
        same_id = _insert(library, base, slot=1)
        renamed_id = _insert(library, renamed, slot=2)
        cousin_id = _insert(library, cousin, slot=3)
        library.set_rating(best_id, 5)
        groups = library.duplicate_groups()
        assert len(groups) == 1
        group = groups[0]
        assert group.best.id == best_id
        assert group.digest == library.get(best_id).sound_digest
        assert [(row.id, tier) for row, tier in group.with_tiers()] == [
            (best_id, "full"),
            (same_id, "full"),
            (renamed_id, "full"),
            (cousin_id, "fx-only"),
        ]
        assert group.with_tiers()[2][0].name == RENAMED
        assert group.with_tiers()[2][0].name != group.best.name

    def test_a_lone_row_is_not_a_duplicate(self, library):
        _insert(library, _record(NAME))
        assert library.duplicate_groups() == []

    def test_a_program_and_a_combination_never_group(self, library):
        _insert(library, _record(), kind=syxdb.PROGRAM)
        _insert(library, _record(kind=syxdb.COMBINATION), kind=syxdb.COMBINATION)
        connection = sqlite3.connect(library.path)
        try:
            connection.execute("UPDATE records SET sound_digest = 'shared'")
            connection.commit()
        finally:
            connection.close()
        assert library.duplicate_groups() == []

    def test_hidden_rows_are_left_out_unless_asked_for(self, library):
        base = _record(NAME, seed=2)
        first = _insert(library, base, slot=0)
        second = _insert(library, base, slot=1)
        third = _insert(library, _fx_flipped(base), slot=2)
        library.set_rating(first, 5)
        library.set_active(third, False)
        visible = library.duplicate_groups()
        assert [(row.id, tier) for row, tier in visible[0].with_tiers()] == [
            (first, "full"),
            (second, "full"),
        ]
        everything = library.duplicate_groups(inactive=True)
        assert len(everything[0].with_tiers()) == 3

    def test_hiding_one_of_a_pair_leaves_no_duplicate(self, library):
        record = _record(NAME)
        _insert(library, record)
        hidden = _insert(library, record)
        library.set_active(hidden, False)
        assert library.duplicate_groups() == []

    def test_the_kind_filter_narrows_the_scan(self, library):
        _insert(library, _record(NAME), kind=syxdb.PROGRAM)
        _insert(library, _record(NAME), kind=syxdb.PROGRAM)
        assert library.duplicate_groups(kind=syxdb.COMBINATION) == []
        assert len(library.duplicate_groups(kind=syxdb.PROGRAM)) == 1

    def test_inactive_rows_never_group_by_default(self, library):
        record = _record(NAME)
        first = _insert(library, record)
        second = _insert(library, record)
        library.set_active(first, False)
        library.set_active(second, False)
        assert library.duplicate_groups() == []
        assert len(library.duplicate_groups(inactive=True)) == 1

    def test_inactive_rows_never_match(self, library):
        row_id = _insert(library, _record(NAME))
        library.set_active(row_id, False)
        assert library.find_matches(_record(NAME), syxdb.PROGRAM) == []

    def test_a_combination_group_reports_fx_tiers(self, library):
        base = _record(NAME, seed=3, kind=syxdb.COMBINATION)
        renamed = _record(RENAMED, seed=3, kind=syxdb.COMBINATION)
        cousin = _fx_flipped(base, syxdb.COMBINATION)
        best_id = _insert(library, base, kind=syxdb.COMBINATION, slot=0)
        same_id = _insert(library, base, kind=syxdb.COMBINATION, slot=1)
        renamed_id = _insert(library, renamed, kind=syxdb.COMBINATION, slot=2)
        cousin_id = _insert(library, cousin, kind=syxdb.COMBINATION, slot=3)
        library.set_rating(best_id, 5)
        groups = library.duplicate_groups(kind=syxdb.COMBINATION)
        assert len(groups) == 1
        group = groups[0]
        assert group.kind == syxdb.COMBINATION
        assert [(row.id, tier) for row, tier in group.with_tiers()] == [
            (best_id, "full"),
            (same_id, "full"),
            (renamed_id, "full"),
            (cousin_id, "fx-only"),
        ]

    def test_the_scan_deletes_nothing(self, library):
        base = _record(NAME, seed=4)
        _insert(library, base)
        _insert(library, base)
        before = library.count()
        library.duplicate_groups()
        assert library.count() == before

    def test_with_tiers_includes_the_survivor_first(self, library):
        record = _record(NAME)
        _insert(library, record)
        _insert(library, record)
        groups = library.duplicate_groups()
        assert groups[0].with_tiers()[0][0].id == groups[0].best.id
        assert groups[0].with_tiers()[0][1] == "full"
