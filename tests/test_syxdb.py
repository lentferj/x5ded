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

"""The sysex library store: two kinds, provenance and annotations.

The tests here pin the first layer of the library: the planned schema, the
schema-version fence, both record kinds through insert and get, the listing
filters and orders, the annotation setters, soft hide versus hard delete,
the render-time ``#n`` suffix, duplicate grouping and the lock that lets a
writer thread and the main thread share one connection.

Every database path is injected from ``tmp_path``, so no test touches the
user's real data directory. Names are invented on purpose; none is Korg's.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import threading

import pytest

from x5 import dumps, syxdb
from x5 import favorites as favs
from x5 import messages as m
from x5.syxdb import SyxLibrary

#: The exact column order the library's schema declares.
PLANNED_COLUMNS = [
    "id",
    "kind",
    "record",
    "name",
    "name_key",
    "sound_digest",
    "extra_digest",
    "full_digest",
    "source_kind",
    "source_path",
    "source_slot",
    "source_label",
    "imported_at",
    "favourite",
    "rating",
    "tags",
    "note",
    "active",
]

PLANNED_INDEXES = {
    "records_kind_sound",
    "records_kind_extra",
    "records_name_key",
    "records_rating",
    "records_active",
}


def _record(name: str = "Glass Pad", seed: int = 0, kind: str = syxdb.PROGRAM) -> bytes:
    """One synthetic record of ``kind`` carrying a real encoded name."""
    size = dumps.PROGRAM_RECORD if kind == syxdb.PROGRAM else dumps.COMBINATION_RECORD
    record = bytearray((index * 7 + 3 + seed) & 0x7F for index in range(size))
    record[: m.NAME_LEN] = bytes(m.encode_name(name))
    return bytes(record)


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
    """Insert one record with the provenance every caller must supply."""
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
    """An empty library in a temporary directory, closed afterwards."""
    store = SyxLibrary(str(tmp_path / "library.db"))
    try:
        yield store
    finally:
        store.close()


@pytest.fixture
def filled(library):
    """Four programs: one repeated name, three distinctive ones."""
    ids = {
        "glass": _insert(library, _record("Glass Pad", 1), slot=0),
        "glass_again": _insert(library, _record("Glass Pad", 2), slot=1),
        "amber": _insert(library, _record("Amber Keys", 3), slot=2),
        "quiet": _insert(library, _record("Quiet Bell", 4), slot=3),
    }
    library.set_favourite(ids["glass"], True)
    library.set_rating(ids["glass"], 5)
    library.set_rating(ids["glass_again"], 3)
    library.set_rating(ids["amber"], 3)
    return ids


class TestSchema:
    """The planned table, its indexes, its version and its journal mode."""

    def test_the_default_path_is_beside_the_favourites_database(self):
        path = syxdb.default_path()

        assert path == os.path.join(favs.data_dir(), "sysex-library.db")
        assert path.endswith("sysex-library.db")
        assert path != "sysex-library.db"

    def test_the_planned_table_and_indexes_exist(self, tmp_path):
        path = str(tmp_path / "library.db")
        with SyxLibrary(path):
            pass

        connection = sqlite3.connect(path)
        try:
            columns = [
                row[1] for row in connection.execute("PRAGMA table_info(records)")
            ]
            indexes = {
                row[1] for row in connection.execute("PRAGMA index_list(records)")
            }
        finally:
            connection.close()

        assert columns == PLANNED_COLUMNS
        assert indexes == PLANNED_INDEXES

    def test_a_fresh_database_carries_the_current_version(self, library):
        connection = sqlite3.connect(library.path)
        try:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
        finally:
            connection.close()

        assert version == syxdb.SCHEMA_VERSION

    def test_the_database_uses_write_ahead_logging(self, library):
        connection = sqlite3.connect(library.path)
        try:
            mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
        finally:
            connection.close()

        assert mode.lower() == "wal"

    def test_a_newer_schema_is_refused_by_name(self, tmp_path):
        path = str(tmp_path / "library.db")
        connection = sqlite3.connect(path)
        connection.execute(f"PRAGMA user_version = {syxdb.SCHEMA_VERSION + 1}")
        connection.commit()
        connection.close()

        with pytest.raises(RuntimeError) as refusal:
            SyxLibrary(path)

        message = str(refusal.value)
        assert "newer sysex library" in message
        assert path in message
        assert f"schema {syxdb.SCHEMA_VERSION + 1}" in message
        assert f"understands {syxdb.SCHEMA_VERSION}" in message


class TestInsertAndGet:
    """Both record kinds, the size fence and the name rule."""

    def test_a_program_round_trips_with_its_provenance(self, library):
        record = _record("Glass Pad", 7)
        row_id = _insert(library, record, slot=42, label="bank 1")

        stored = library.get(row_id)

        assert stored is not None
        assert stored.id == row_id
        assert stored.kind == syxdb.PROGRAM
        assert stored.record == record
        assert stored.name == "Glass Pad"
        assert stored.name_key == "glass pad"
        assert stored.source_kind == "syx"
        assert stored.source_path == "fixtures/library.syx"
        assert stored.source_slot == 42
        assert stored.source_label == "bank 1"
        assert stored.imported_at > 0
        assert stored.favourite is False
        assert stored.rating == 0
        assert stored.tags == ""
        assert stored.note == ""
        assert stored.active is True

    def test_a_combination_round_trips_with_its_own_size(self, library):
        record = _record("Amber Keys", 8, kind=syxdb.COMBINATION)
        row_id = _insert(library, record, kind=syxdb.COMBINATION, slot=3)

        stored = library.get(row_id)

        assert stored is not None
        assert stored.kind == syxdb.COMBINATION
        assert len(stored.record) == dumps.COMBINATION_RECORD
        assert stored.record == record
        assert stored.name == "Amber Keys"

    def test_a_missing_id_reads_as_none(self, library):
        assert library.get(9999) is None

    @pytest.mark.parametrize(
        ("kind", "length"),
        [
            (syxdb.PROGRAM, dumps.PROGRAM_RECORD - 1),
            (syxdb.PROGRAM, dumps.PROGRAM_RECORD + 1),
            (syxdb.COMBINATION, dumps.COMBINATION_RECORD - 1),
            (syxdb.COMBINATION, dumps.COMBINATION_RECORD + 1),
        ],
    )
    def test_a_record_of_the_wrong_size_is_refused(self, library, kind, length):
        expected = {
            syxdb.PROGRAM: dumps.PROGRAM_RECORD,
            syxdb.COMBINATION: dumps.COMBINATION_RECORD,
        }[kind]
        record = bytes(index & 0x7F for index in range(length))

        with pytest.raises(ValueError, match=f"{expected} bytes"):
            _insert(library, record, kind=kind)

        assert library.count() == 0

    def test_an_unknown_kind_is_refused(self, library):
        with pytest.raises(ValueError, match="unknown record kind"):
            _insert(library, _record(), kind="drum")

        assert library.count() == 0

    def test_the_name_is_derived_from_the_record(self, library):
        row_id = _insert(library, _record("Quiet Bell"))

        stored = library.get(row_id)

        assert stored is not None
        assert stored.name == "Quiet Bell"
        assert stored.name_key == "quiet bell"

    def test_a_derived_name_keeps_its_leading_centring(self, library):
        row_id = _insert(library, _record("  Amber"))

        stored = library.get(row_id)

        assert stored is not None
        assert stored.name == "  Amber"
        assert stored.name_key == "  amber"

    def test_only_trailing_spaces_are_stripped_from_a_derived_name(self, library):
        row_id = _insert(library, _record("Amber  "))

        stored = library.get(row_id)

        assert stored is not None
        assert stored.name == "Amber"

    def test_a_supplied_name_is_stripped_at_both_ends(self, library):
        row_id = _insert(library, _record("Glass Pad"), name="  Caller  ")

        stored = library.get(row_id)

        assert stored is not None
        assert stored.name == "Caller"
        assert stored.name_key == "caller"

    def test_annotations_can_be_stored_with_a_new_row(self, library):
        row_id = _insert(
            library,
            _record("Copper Pad"),
            slot=4,
            label="device A",
            favourite=True,
            rating=4,
            tags="pad, warm",
            note="from the slot",
        )

        stored = library.get(row_id)

        assert stored is not None
        assert stored.favourite is True
        assert stored.rating == 4
        assert stored.tags == "pad, warm"
        assert stored.note == "from the slot"

    def test_a_new_row_is_unannotated_by_default(self, library):
        stored = library.get(_insert(library, _record("Tidal Comb")))

        assert stored is not None
        assert stored.favourite is False
        assert stored.rating == 0
        assert stored.tags == ""
        assert stored.note == ""

    @pytest.mark.parametrize("stars", [-1, 6])
    def test_an_initial_rating_outside_zero_to_five_is_refused(self, library, stars):
        with pytest.raises(ValueError, match="outside 0-5"):
            _insert(library, _record("Copper Pad"), rating=stars)

        assert library.count() == 0

    def test_both_digest_columns_are_filled(self, library):
        record = _record("Glass Pad", 5)
        row_id = _insert(library, record)

        stored = library.get(row_id)

        assert stored is not None
        assert stored.sound_digest == syxdb.sound_digest(record, syxdb.PROGRAM)
        assert len(stored.sound_digest) == 64
        assert stored.full_digest == syxdb.full_digest(record)
        assert stored.full_digest == hashlib.sha256(record).hexdigest()

    def test_rows_persist_across_close_and_reopen(self, tmp_path):
        path = str(tmp_path / "library.db")
        record = _record("Velvet Pad", 9)
        with SyxLibrary(path) as store:
            row_id = _insert(store, record)

        with SyxLibrary(path) as store:
            stored = store.get(row_id)

        assert stored is not None
        assert stored.record == record
        assert stored.name == "Velvet Pad"

    def test_an_in_memory_database_needs_no_directory(self):
        with SyxLibrary(":memory:") as store:
            row_id = _insert(store, _record())

            assert store.get(row_id) is not None
            assert store.count() == 1


class TestListing:
    """The filters and the total orders that make two runs agree."""

    def test_the_id_order_is_insertion_order(self, library, filled):
        assert [row.id for row in library.list_records()] == [
            filled["glass"],
            filled["glass_again"],
            filled["amber"],
            filled["quiet"],
        ]

    def test_the_name_order_is_case_insensitive_with_id_as_tiebreak(self, library):
        upper = _insert(library, _record("Quiet Bell"))
        lower = _insert(library, _record("amber keys"))

        rows = library.list_records(order="name")

        assert [row.id for row in rows] == [lower, upper]

    def test_the_rating_order_is_highest_first(self, library, filled):
        rows = library.list_records(order="rating")

        assert [row.id for row in rows] == [
            filled["glass"],
            filled["amber"],
            filled["glass_again"],
            filled["quiet"],
        ]

    def test_the_added_order_is_newest_first(self, library, filled):
        rows = library.list_records(order="added")

        assert [row.id for row in rows] == [
            filled["quiet"],
            filled["amber"],
            filled["glass_again"],
            filled["glass"],
        ]

    def test_an_unknown_order_is_refused(self, library):
        with pytest.raises(ValueError, match="is not an order"):
            library.list_records(order="slot")

    def test_the_search_is_a_regular_expression_on_the_real_name(self, library, filled):
        rows = library.list_records(search="^Glass")

        assert [row.id for row in rows] == [filled["glass"], filled["glass_again"]]
        assert [row.name for row in rows] == ["Glass Pad", "Glass Pad"]

    def test_the_search_helper_uses_the_same_filter(self, library, filled):
        assert [row.id for row in library.search("amber")] == [filled["amber"]]

    def test_an_invalid_search_is_refused(self, library):
        with pytest.raises(ValueError, match="not a valid regular expression"):
            library.list_records(search="(")

    def test_the_search_is_case_insensitive_unless_asked_otherwise(
        self, library, filled
    ):
        lower = library.list_records(search="glass pad")
        sensitive = library.list_records(search="(?-i:glass pad)")

        assert [row.id for row in lower] == [
            filled["glass"],
            filled["glass_again"],
        ]
        assert sensitive == []

    def test_the_filters_combine(self, library, filled):
        favourites = library.list_records(favourites=True)
        at_least = library.list_records(rating_at_least=3)
        exactly = library.list_records(rating_equal=3)
        both = library.list_records(favourites=True, rating_at_least=4)
        narrowed = library.list_records(search="Pad", rating_equal=3)

        assert [row.id for row in favourites] == [filled["glass"]]
        assert {row.id for row in at_least} == {
            filled["glass"],
            filled["glass_again"],
            filled["amber"],
        }
        assert {row.id for row in exactly} == {
            filled["glass_again"],
            filled["amber"],
        }
        assert [row.id for row in both] == [filled["glass"]]
        assert [row.id for row in narrowed] == [filled["glass_again"]]

    def test_the_kind_filter_separates_the_two_stored_kinds(self, library):
        program_id = _insert(library, _record(), kind=syxdb.PROGRAM)
        combination_id = _insert(
            library, _record(kind=syxdb.COMBINATION), kind=syxdb.COMBINATION
        )

        assert [row.id for row in library.list_records(kind=syxdb.PROGRAM)] == [
            program_id
        ]
        assert [row.id for row in library.list_records(kind=syxdb.COMBINATION)] == [
            combination_id
        ]
        assert {row.id for row in library.list_records()} == {
            program_id,
            combination_id,
        }

    def test_a_different_kind_reads_as_empty(self, library, filled):
        assert library.list_records(kind="drum") == []
        assert library.count(kind="drum") == 0

    def test_the_favourite_filter_has_three_modes(self, library, filled):
        all_rows = library.list_records()
        favourites = library.list_records(favourites=True)
        non_favourites = library.list_records(favourites=False)

        assert [row.id for row in favourites] == [filled["glass"]]
        assert {row.id for row in non_favourites} == {
            filled["glass_again"],
            filled["amber"],
            filled["quiet"],
        }
        assert len(favourites) + len(non_favourites) == len(all_rows)

    def test_soft_hidden_rows_are_excluded_unless_asked_for(self, library, filled):
        library.set_active(filled["amber"], False)

        assert filled["amber"] not in {row.id for row in library.list_records()}
        hidden = library.list_records(inactive=True)
        assert filled["amber"] in {row.id for row in hidden}
        assert library.count() == 3
        assert library.count(inactive=True) == 4

    def test_count_can_be_narrowed_by_kind(self, library):
        _insert(library, _record(), kind=syxdb.PROGRAM)
        _insert(library, _record(kind=syxdb.COMBINATION), kind=syxdb.COMBINATION)

        assert library.count(kind=syxdb.PROGRAM) == 1
        assert library.count(kind=syxdb.COMBINATION) == 1
        assert library.count() == 2


class TestAnnotations:
    """Favourites, ratings, tags, notes, soft hide and hard delete."""

    def test_favourite_and_toggle(self, library, filled):
        row_id = filled["quiet"]

        library.set_favourite(row_id)
        assert library.get(row_id).favourite is True
        assert library.toggle_favourite(row_id) is False
        assert library.get(row_id).favourite is False
        assert library.toggle_favourite(row_id) is True
        assert library.get(row_id).favourite is True

    def test_a_rating_is_set_even_when_the_row_is_not_favourite(self, library):
        row_id = _insert(library, _record("Hollow Pad"))

        library.set_rating(row_id, 4)

        stored = library.get(row_id)
        assert stored is not None
        assert stored.rating == 4
        assert stored.favourite is False

    @pytest.mark.parametrize("stars", [-1, 6, 99])
    def test_a_rating_outside_zero_to_five_is_refused(self, library, stars):
        row_id = _insert(library, _record())

        with pytest.raises(ValueError, match="outside 0-5"):
            library.set_rating(row_id, stars)

        stored = library.get(row_id)
        assert stored is not None
        assert stored.rating == 0

    def test_tags_and_note_are_replaced(self, library):
        row_id = _insert(library, _record())

        library.set_tags(row_id, "pad, warm")
        library.set_note(row_id, "keep for the slow set")

        stored = library.get(row_id)
        assert stored is not None
        assert stored.tags == "pad, warm"
        assert stored.note == "keep for the slow set"

    @pytest.mark.parametrize(
        ("method", "argument"),
        [
            ("set_favourite", True),
            ("toggle_favourite", None),
            ("set_rating", 3),
            ("set_tags", "x"),
            ("set_note", "x"),
            ("set_active", False),
        ],
    )
    def test_annotating_a_missing_row_names_the_id(self, library, method, argument):
        with pytest.raises(KeyError, match="id 4242"):
            if argument is None:
                getattr(library, method)(4242)
            else:
                getattr(library, method)(4242, argument)

    def test_discard_deletes_the_row_outright(self, library):
        row_id = _insert(library, _record())

        library.discard(row_id)

        assert library.get(row_id) is None
        assert library.count() == 0
        with pytest.raises(KeyError, match=f"id {row_id}"):
            library.discard(row_id)

    def test_soft_hide_keeps_the_row_readable(self, library):
        row_id = _insert(library, _record())

        library.set_active(row_id, False)

        stored = library.get(row_id)
        assert stored is not None
        assert stored.active is False
        assert library.count() == 0
        assert library.count(inactive=True) == 1

    def test_the_transaction_context_manager_commits(self, library):
        row_id = _insert(library, _record())

        with library.transaction():
            library.set_favourite(row_id, True)
            library.set_rating(row_id, 2)

        stored = library.get(row_id)
        assert stored is not None
        assert stored.favourite is True
        assert stored.rating == 2


class TestDisplayNames:
    """The #n suffix is for the screen and never for the row."""

    def test_only_a_repeated_name_gets_a_ranked_suffix(self, library, filled):
        names = library.display_names(library.list_records())

        assert names[filled["glass"]] == "Glass Pad #1"
        assert names[filled["glass_again"]] == "Glass Pad #2"
        assert names[filled["amber"]] == "Amber Keys"
        assert names[filled["quiet"]] == "Quiet Bell"

    def test_the_suffix_is_not_persisted(self, library, filled):
        library.display_names(library.list_records())

        stored = library.get(filled["glass_again"])
        assert stored is not None
        assert stored.name == "Glass Pad"

    def test_a_lone_row_of_a_repeated_name_shows_plainly(self, library, filled):
        stored = library.get(filled["glass_again"])

        assert library.display_names([stored]) == {filled["glass_again"]: "Glass Pad"}

    def test_hidden_rows_do_not_force_a_suffix(self, library, filled):
        library.set_active(filled["glass"], False)
        visible = library.list_records()

        names = library.display_names(visible)

        assert names[filled["glass_again"]] == "Glass Pad"


class TestDuplicateGroups:
    """Grouping by (kind, sound_digest) and the survivor order."""

    def test_identical_records_group_with_the_best_row_first(self, library):
        record = _record("Glass Pad", 9)
        first = _insert(library, record, slot=0)
        second = _insert(library, record, slot=1)
        third = _insert(library, record, slot=2)
        library.set_rating(second, 4)
        library.set_favourite(first, True)

        groups = library.duplicate_groups()

        assert len(groups) == 1
        group = groups[0]
        assert group.kind == syxdb.PROGRAM
        assert group.digest == library.get(first).sound_digest
        assert group.best.id == second
        members = [
            row for row in library.list_records() if row.sound_digest == group.digest
        ]
        assert {row.id for row in members} - {group.best.id} == {first, third}
        assert len(group.others) == 2

    def test_a_favourite_breaks_a_rating_tie(self, library):
        record = _record("Amber Keys", 11)
        _insert(library, record, slot=0)
        second = _insert(library, record, slot=1)
        library.set_favourite(second, True)

        group = library.duplicate_groups()[0]

        assert group.best.id == second
        assert len(group.others) == 1

    def test_the_earliest_import_breaks_a_rating_and_favourite_tie(self, library):
        record = _record("Quiet Bell", 12)
        first = _insert(library, record, slot=0)
        second = _insert(library, record, slot=1)
        connection = sqlite3.connect(library.path)
        try:
            connection.execute(
                "UPDATE records SET imported_at = 50 WHERE id = ?", (second,)
            )
            connection.execute(
                "UPDATE records SET imported_at = 100 WHERE id = ?", (first,)
            )
            connection.commit()
        finally:
            connection.close()

        group = library.duplicate_groups()[0]

        assert group.best.id == second

    def test_the_lowest_id_breaks_a_full_tie(self, library):
        record = _record("Copper Pad", 13)
        first = _insert(library, record, slot=0)
        _insert(library, record, slot=1)
        connection = sqlite3.connect(library.path)
        try:
            connection.execute("UPDATE records SET imported_at = 10")
            connection.commit()
        finally:
            connection.close()

        group = library.duplicate_groups()[0]

        assert group.best.id == first

    def test_a_program_and_a_combination_never_group(self, library):
        program = _insert(library, _record(), kind=syxdb.PROGRAM)
        _insert(library, _record(kind=syxdb.COMBINATION), kind=syxdb.COMBINATION)
        connection = sqlite3.connect(library.path)
        try:
            connection.execute("UPDATE records SET sound_digest = 'shared'")
            connection.commit()
        finally:
            connection.close()

        assert library.duplicate_groups() == []

        _insert(library, _record(), kind=syxdb.PROGRAM)
        connection = sqlite3.connect(library.path)
        try:
            connection.execute("UPDATE records SET sound_digest = 'shared'")
            connection.commit()
        finally:
            connection.close()

        groups = library.duplicate_groups()

        assert len(groups) == 1
        assert groups[0].kind == syxdb.PROGRAM
        assert groups[0].best.id == program

    def test_soft_hidden_rows_are_ignored_unless_asked_for(self, library):
        record = _record("Velvet Pad", 14)
        _insert(library, record, slot=0)
        second = _insert(library, record, slot=1)
        library.set_active(second, False)

        assert library.duplicate_groups() == []
        groups = library.duplicate_groups(inactive=True)
        assert len(groups) == 1
        assert len(groups[0].others) == 1

    def test_the_kind_filter_narrows_the_scan(self, library):
        record = _record("Tidal Comb", 15)
        _insert(library, record, kind=syxdb.PROGRAM)
        _insert(library, record, kind=syxdb.PROGRAM)

        assert library.duplicate_groups(kind=syxdb.COMBINATION) == []
        assert len(library.duplicate_groups(kind=syxdb.PROGRAM)) == 1


class TestThreads:
    """One connection shared by several writer threads."""

    def test_writer_threads_share_one_store(self, tmp_path):
        store = SyxLibrary(str(tmp_path / "library.db"))
        failures: list[Exception] = []

        def write(worker: int) -> None:
            try:
                for index in range(25):
                    _insert(
                        store,
                        _record(f"Pad {worker}{index:02d}", worker * 100 + index),
                        slot=index,
                    )
            except Exception as exc:  # pragma: no cover -- only on a lock bug
                failures.append(exc)

        writers = [
            threading.Thread(target=write, args=(worker,)) for worker in range(4)
        ]
        for writer in writers:
            writer.start()
        for writer in writers:
            writer.join()
        try:
            assert failures == []
            assert store.count() == 100
        finally:
            store.close()

        with SyxLibrary(str(tmp_path / "library.db")) as reopened:
            assert reopened.count() == 100
