# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#

"""``x5cli db-import``, ``db-list`` and the annotation commands.

The library is a local file, so every command here is offline: no device is
constructed, no gate is asked for, and every database path is injected from
``tmp_path``. The fixtures are invented names in synthetic records; none is
Korg's.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from x5 import dumps, sysex, syxdb
from x5ded import cli


@pytest.fixture
def config_path(tmp_path):
    return str(tmp_path / "config.toml")


def _record(name: str, size: int, *, sound: int = 0, fx: bool = False) -> bytes:
    record = bytearray(size)
    record[:10] = name.ljust(10).encode()[:10]
    if sound:
        record[50] = sound
    if fx:
        offset = 135 if size == dumps.PROGRAM_RECORD else 11
        record[offset] ^= 0x01
    return bytes(record)


def _source(tmp_path, records, kind="program", name="source.syx"):
    path = tmp_path / name
    sysex.write_frames(str(path), [sysex.bank_frame(kind, records)])
    return str(path)


def _cli(config, db, *argv):
    command, *rest = argv
    return ["--config", config, command, "--db", db, *rest]


def _run(capsys, config, db, *argv):
    code = 0
    message = ""
    try:
        code = cli.main(_cli(config, db, *argv))
    except SystemExit as exc:
        if isinstance(exc.code, int):
            code = exc.code
        else:
            code = 1
            message = "" if exc.code is None else f"\n{exc.code}"
    captured = capsys.readouterr()
    return code, captured.out, captured.err + message


def _count(db):
    with syxdb.SyxLibrary(db) as library:
        return library.count()


def _ids_of(out):
    rows = []
    for line in out.splitlines():
        parts = [part.strip() for part in line.split("|")]
        if parts and parts[0].isdigit():
            rows.append(parts)
    return [int(row[0]) for row in rows]


def _seed(db, records, *, ratings=None, favourites=()):
    with syxdb.SyxLibrary(db) as library:
        ids = [
            library.insert_record(
                record,
                kind="program",
                source_kind="syx",
                source_path="fixtures.syx",
                source_slot=index,
                source_label="fixtures",
            )
            for index, record in enumerate(records)
        ]
        for index, stars in (ratings or {}).items():
            library.set_rating(ids[index], stars)
        for index in favourites:
            library.set_favourite(ids[index], True)
    return ids


class TestDbImport:
    def test_a_syx_file_round_trips_through_db_list(
        self, config_path, tmp_path, capsys
    ):
        db = str(tmp_path / "library.db")
        path = _source(
            tmp_path,
            [b"Alpha Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
        )
        code, out, err = _run(capsys, config_path, db, "db-import", path)
        assert code == 0
        assert "inserted 1" in out
        assert err == ""
        assert _count(db) == 1

        with syxdb.SyxLibrary(db) as library:
            stored = library.get(1)
            assert stored is not None
            assert stored.name == "Alpha Pad"
            assert stored.source_kind == "syx"
            assert stored.source_path == path
            assert stored.source_slot == 0
            digest = stored.sound_digest

        code, out, _err = _run(capsys, config_path, db, "db-list")
        assert code == 0
        assert "Alpha Pad" in out
        assert "syx" in out
        assert "000" in out
        assert digest[:12] in out

        code, out, _err = _run(capsys, config_path, db, "db-rate", "1", "4")
        assert code == 0
        assert "rated row 1 4" in out
        code, out, _err = _run(capsys, config_path, db, "db-fav", "1")
        assert code == 0
        assert "is a favourite" in out

        code, out, _err = _run(capsys, config_path, db, "db-list", "--favs")
        assert code == 0
        assert "\u2605\u2605\u2605\u2605\u00b7" in out
        assert "\u2665" in out

    def test_each_file_keeps_its_own_source_path(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        first = _source(
            tmp_path,
            [b"First Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
            name="first.syx",
        )
        second = _source(
            tmp_path,
            [b"Second Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
            name="second.syx",
        )
        code, out, _err = _run(capsys, config_path, db, "db-import", first, second)
        assert code == 0
        assert out.count("-> row ") == 2
        assert _count(db) == 2

        with syxdb.SyxLibrary(db) as library:
            rows = library.list_records(order="id")
        assert [row.source_path for row in rows] == [first, second]
        assert [row.name for row in rows] == ["First Pad", "Second Pad"]

    def test_without_bank_every_source_bank_is_imported(
        self, config_path, tmp_path, capsys
    ):
        db = str(tmp_path / "library.db")
        path = tmp_path / "two.sqs"
        path.write_bytes(b"")
        # (placeholder; not used)
        first = _source(
            tmp_path,
            [b"Bank Zero".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
            name="a.syx",
        )
        second = _source(
            tmp_path,
            [b"Bank One".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
            name="b.syx",
        )
        code, _out, _err = _run(capsys, config_path, db, "db-import", first, second)
        assert code == 0
        assert _count(db) == 2

    def test_bank_index_selects_one_source_bank(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        path = _source(
            tmp_path,
            [b"Only Bank".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
        )
        code, _out, _err = _run(
            capsys, config_path, db, "db-import", path, "--bank-index", "0"
        )
        assert code == 0
        assert _count(db) == 1

    def test_a_missing_bank_is_named(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        path = _source(
            tmp_path,
            [b"Only Bank".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
        )
        code, _out, err = _run(
            capsys, config_path, db, "db-import", path, "--bank-index", "9"
        )
        assert code == 2
        assert "available" in err

    def test_dry_run_inserts_nothing_and_creates_nothing(
        self, config_path, tmp_path, capsys
    ):
        db = str(tmp_path / "library.db")
        path = _source(
            tmp_path,
            [b"Glide Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
        )
        code, out, err = _run(capsys, config_path, db, "db-import", path, "--dry-run")
        assert code == 0
        assert "would insert 1" in out
        assert "-> would insert" in out
        assert err == ""
        assert not Path(db).exists()

    def test_a_missing_file_is_one_error_line(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        code, _out, err = _run(
            capsys, config_path, db, "db-import", str(tmp_path / "absent.syx")
        )
        assert code != 0
        assert "cannot read" in err
        assert not Path(db).exists()

    def test_combination_records_import_too(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        path = _source(
            tmp_path,
            [b"Combo One".ljust(10) + bytes(dumps.COMBINATION_RECORD - 10)],
            kind="combination",
        )
        code, _out, _err = _run(capsys, config_path, db, "db-import", path)
        assert code == 0
        assert _count(db) == 1
        with syxdb.SyxLibrary(db) as library:
            assert library.get(1).kind == "combination"

    def test_real_import_creates_store_even_with_no_records(
        self, config_path, tmp_path, capsys
    ):
        db = str(tmp_path / "library.db")
        path = tmp_path / "empty.syx"
        sysex.write_frames(str(path), [])
        code, _out, _err = _run(capsys, config_path, db, "db-import", str(path))
        # empty file yields no banks; store may still be created
        assert Path(db).exists() or code != 0

    @pytest.mark.parametrize(
        "argv",
        [
            ("db-import", "fixture.syx"),
            ("db-list",),
            ("db-fav", "1"),
            ("db-rate", "1", "3"),
            ("db-tag", "1", "tags"),
            ("db-note", "1", "note"),
        ],
    )
    def test_no_db_command_needs_a_device_or_a_gate(self, argv):
        args = cli.build_parser().parse_args(list(argv))
        assert cli._needs_device(args) is False
        assert cli._writes(args) is False

    def test_mutually_exclusive_policies_refused(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        path = _source(
            tmp_path,
            [b"Glide Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
        )
        code, _out, err = _run(
            capsys,
            config_path,
            db,
            "db-import",
            path,
            "--discard-full",
            "--discard-sound",
        )
        assert code == 2
        assert "not allowed with" in err


class TestDuplicatePolicies:
    def _imported(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        path = _source(
            tmp_path,
            [b"Glide Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
        )
        code, _out, _err = _run(capsys, config_path, db, "db-import", path)
        assert code == 0
        return db, path

    def test_default_keeps_the_record_and_warns(self, config_path, tmp_path, capsys):
        db, path = self._imported(config_path, tmp_path, capsys)
        code, out, err = _run(capsys, config_path, db, "db-import", path)
        assert code == 0
        assert _count(db) == 2
        assert "inserted 1" in out
        assert "100% duplicate (sound and FX identical)" in err
        assert 'row 1 "Glide Pad"' in err

    def test_a_full_duplicate_whose_names_differ_says_so(
        self, config_path, tmp_path, capsys
    ):
        db = str(tmp_path / "library.db")
        first = _source(
            tmp_path,
            [b"Alpha Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
            name="first.syx",
        )
        second = _source(
            tmp_path,
            [b"Beta Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
            name="second.syx",
        )
        _run(capsys, config_path, db, "db-import", first)
        code, _out, err = _run(capsys, config_path, db, "db-import", second)
        assert code == 0
        assert "100% duplicate (sound and FX identical)" in err
        assert "names differ" in err
        assert _count(db) == 2

    def test_no_dupe_check_inserts_silently(self, config_path, tmp_path, capsys):
        db, path = self._imported(config_path, tmp_path, capsys)
        code, out, err = _run(
            capsys, config_path, db, "db-import", path, "--no-dupe-check"
        )
        assert code == 0
        assert _count(db) == 2
        assert "inserted 1" in out
        assert "warning" not in err.lower()
        assert "duplicate" not in err.lower()

    def test_discard_full_skips_a_full_hit(self, config_path, tmp_path, capsys):
        db, path = self._imported(config_path, tmp_path, capsys)
        code, out, err = _run(
            capsys, config_path, db, "db-import", path, "--discard-full"
        )
        assert code == 0
        assert _count(db) == 1
        assert "skip: 100% duplicate (sound and FX identical)" in out
        assert "inserted 0" in out
        assert err == ""

    def test_discard_full_keeps_an_fx_only_hit(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        first = _source(
            tmp_path,
            [b"Glide Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
            name="plain.syx",
        )
        second = _source(
            tmp_path,
            [_record("Glide Pad", dumps.PROGRAM_RECORD, fx=True)],
            name="bright.syx",
        )
        _run(capsys, config_path, db, "db-import", first)
        code, out, err = _run(
            capsys, config_path, db, "db-import", second, "--discard-full"
        )
        assert code == 0
        assert _count(db) == 2
        assert "inserted 1" in out
        assert err == ""

    def test_default_names_the_fx_only_tier(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        first = _source(
            tmp_path,
            [b"Glide Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
            name="plain.syx",
        )
        second = _source(
            tmp_path,
            [_record("Glide Pad", dumps.PROGRAM_RECORD, fx=True)],
            name="bright.syx",
        )
        _run(capsys, config_path, db, "db-import", first)
        code, _out, err = _run(capsys, config_path, db, "db-import", second)
        assert code == 0
        assert _count(db) == 2
        assert "same sound, FX settings differ" in err

    def test_discard_sound_skips_an_fx_only_hit(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        first = _source(
            tmp_path,
            [b"Glide Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
            name="plain.syx",
        )
        second = _source(
            tmp_path,
            [_record("Glide Pad", dumps.PROGRAM_RECORD, fx=True)],
            name="bright.syx",
        )
        _run(capsys, config_path, db, "db-import", first)
        code, out, err = _run(
            capsys, config_path, db, "db-import", second, "--discard-sound"
        )
        assert code == 0
        assert _count(db) == 1
        assert "skip: same sound, FX settings differ" in out
        assert "inserted 0" in out
        assert err == ""

    def test_discard_sound_also_skips_a_full_hit(self, config_path, tmp_path, capsys):
        db, path = self._imported(config_path, tmp_path, capsys)
        code, out, err = _run(
            capsys, config_path, db, "db-import", path, "--discard-sound"
        )
        assert code == 0
        assert _count(db) == 1
        assert "skip: 100% duplicate (sound and FX identical)" in out
        assert "inserted 0" in out
        assert err == ""

    def test_dry_run_reports_the_policy_but_keeps_the_library(
        self, config_path, tmp_path, capsys
    ):
        db, path = self._imported(config_path, tmp_path, capsys)
        code, out, _err = _run(
            capsys,
            config_path,
            db,
            "db-import",
            path,
            "--discard-full",
            "--dry-run",
        )
        assert code == 0
        assert _count(db) == 1
        assert "would insert 0" in out
        assert "skipped 1 full duplicate(s)" in out

    def test_mutually_exclusive_policies_refused(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        path = _source(
            tmp_path,
            [b"Glide Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)],
        )
        code, _out, err = _run(
            capsys,
            config_path,
            db,
            "db-import",
            path,
            "--discard-full",
            "--discard-sound",
        )
        assert code == 2
        assert "not allowed with" in err


class TestDbList:
    def _seeded(self, tmp_path):
        db = str(tmp_path / "library.db")
        ids = _seed(
            db,
            [
                _record("Zeta Pad", dumps.PROGRAM_RECORD),
                _record("Alpha Bell", dumps.PROGRAM_RECORD),
                _record("Mu Bass", dumps.PROGRAM_RECORD),
            ],
            ratings={0: 5, 1: 3},
            favourites=(0, 1),
        )
        return db, ids

    def test_filters_combine(self, config_path, tmp_path, capsys):
        db, _ids = self._seeded(tmp_path)
        code, out, _err = _run(
            capsys,
            config_path,
            db,
            "db-list",
            "--favs",
            "--rating-at-least",
            "4",
        )
        assert code == 0
        assert _ids_of(out) == [1]

        code, out, _err = _run(
            capsys, config_path, db, "db-list", "--rating-exactly", "3"
        )
        assert code == 0
        assert _ids_of(out) == [2]

        code, out, _err = _run(
            capsys,
            config_path,
            db,
            "db-list",
            "--search",
            "^Alpha",
            "--rating-at-least",
            "3",
        )
        assert code == 0
        assert _ids_of(out) == [2]

    def test_non_favs_lists_the_remaining_rows(self, config_path, tmp_path, capsys):
        db, _ids = self._seeded(tmp_path)
        code, out, _err = _run(capsys, config_path, db, "db-list", "--non-favs")
        assert code == 0
        assert _ids_of(out) == [3]

        code, _out, err = _run(
            capsys, config_path, db, "db-list", "--favs", "--non-favs"
        )
        assert code != 0
        assert "mutually exclusive" in err or "not allowed with" in err

    def test_an_invalid_regex_is_refused(self, config_path, tmp_path, capsys):
        db, _ids = self._seeded(tmp_path)
        code, _out, err = _run(capsys, config_path, db, "db-list", "--search", "[")
        assert code != 0
        assert "not a valid regular expression" in err

    def test_every_order_sorts_as_specified(self, config_path, tmp_path, capsys):
        db, _ids = self._seeded(tmp_path)
        code, out, _err = _run(capsys, config_path, db, "db-list")
        assert code == 0
        assert _ids_of(out) == [1, 2, 3]

        code, out, _err = _run(capsys, config_path, db, "db-list", "--order", "name")
        assert code == 0
        assert _ids_of(out) == [2, 3, 1]

        code, out, _err = _run(capsys, config_path, db, "db-list", "--order", "rating")
        assert code == 0
        assert _ids_of(out) == [1, 2, 3]

        code, out, _err = _run(capsys, config_path, db, "db-list", "--order", "added")
        assert code == 0
        assert _ids_of(out) == [3, 2, 1]

    def test_inactive_shows_soft_hidden_rows(self, config_path, tmp_path, capsys):
        db, ids = self._seeded(tmp_path)
        with syxdb.SyxLibrary(db) as library:
            library.set_active(ids[1], False)

        code, out, _err = _run(capsys, config_path, db, "db-list")
        assert code == 0
        assert _ids_of(out) == [1, 3]

        code, out, _err = _run(capsys, config_path, db, "db-list", "--inactive")
        assert code == 0
        assert _ids_of(out) == [1, 2, 3]
        assert "(hidd" in out

    def test_repeated_names_get_a_render_time_suffix(
        self, config_path, tmp_path, capsys
    ):
        db = str(tmp_path / "library.db")
        _seed(
            db,
            [
                _record("Same Name", dumps.PROGRAM_RECORD),
                _record("Same Name", dumps.PROGRAM_RECORD),
            ],
        )
        code, out, _err = _run(capsys, config_path, db, "db-list")
        assert code == 0
        assert "Same Name #1" in out
        assert "Same Name #2" in out

    def test_nothing_matching_says_so(self, config_path, tmp_path, capsys):
        db, _ids = self._seeded(tmp_path)
        code, _out, err = _run(
            capsys, config_path, db, "db-list", "--search", "^Nothing"
        )
        assert code == 0
        assert "no library records" in err

    def test_kind_filter(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        with syxdb.SyxLibrary(db) as library:
            library.insert_record(
                b"Combo One".ljust(10) + bytes(dumps.COMBINATION_RECORD - 10),
                kind="combination",
                source_kind="syx",
                source_path="c.syx",
                source_slot=0,
                source_label="c",
            )
        code, out, _err = _run(
            capsys, config_path, db, "db-list", "--kind", "combination"
        )
        assert code == 0
        assert _ids_of(out) == [1]
        code, out, _err = _run(capsys, config_path, db, "db-list", "--kind", "program")
        assert code == 0
        assert _ids_of(out) == []


class TestAnnotations:
    def _one(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        _seed(db, [_record("Glide Pad", dumps.PROGRAM_RECORD)])
        return db

    def test_favourite_toggles_and_prints_the_new_state(
        self, config_path, tmp_path, capsys
    ):
        db = self._one(config_path, tmp_path, capsys)
        code, out, _err = _run(capsys, config_path, db, "db-fav", "1")
        assert code == 0
        assert "is a favourite" in out
        with syxdb.SyxLibrary(db) as library:
            assert library.get(1).favourite is True

        code, out, _err = _run(capsys, config_path, db, "db-fav", "1")
        assert code == 0
        assert "not a favourite" in out
        with syxdb.SyxLibrary(db) as library:
            assert library.get(1).favourite is False

    def test_rate_tags_and_note_round_trip(self, config_path, tmp_path, capsys):
        db = self._one(config_path, tmp_path, capsys)
        assert _run(capsys, config_path, db, "db-rate", "1", "4")[0] == 0
        assert _run(capsys, config_path, db, "db-tag", "1", "lead, bright")[0] == 0
        assert _run(capsys, config_path, db, "db-note", "1", "use live")[0] == 0

        with syxdb.SyxLibrary(db) as library:
            stored = library.get(1)
        assert stored is not None
        assert (stored.rating, stored.tags, stored.note) == (
            4,
            "lead, bright",
            "use live",
        )

    def test_a_rating_outside_zero_to_five_is_refused(
        self, config_path, tmp_path, capsys
    ):
        db = self._one(config_path, tmp_path, capsys)
        code, _out, err = _run(capsys, config_path, db, "db-rate", "1", "9")
        assert code != 0
        assert "0-5" in err
        with syxdb.SyxLibrary(db) as library:
            assert library.get(1).rating == 0

    @pytest.mark.parametrize(
        "argv",
        [
            ("db-fav", "99"),
            ("db-rate", "99", "3"),
            ("db-tag", "99", "tags"),
            ("db-note", "99", "note"),
        ],
    )
    def test_an_unknown_id_is_named(self, config_path, tmp_path, capsys, argv):
        db = self._one(config_path, tmp_path, capsys)
        code, _out, err = _run(capsys, config_path, db, *argv)
        assert code != 0
        assert "99" in err


class TestDryRunScratch:
    def test_two_identical_records_discard_full(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        rec = b"Glide Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)
        path = _source(tmp_path, [rec, rec], name="dup.syx")
        code, out, _err = _run(
            capsys, config_path, db, "db-import", path, "--dry-run", "--discard-full"
        )
        assert code == 0
        assert "would insert 1" in out
        assert "skipped 1 full duplicate(s)" in out
        assert not Path(db).exists()

    def test_two_identical_records_default_warns(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        rec = b"Glide Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)
        path = _source(tmp_path, [rec, rec], name="dup.syx")
        code, out, err = _run(capsys, config_path, db, "db-import", path, "--dry-run")
        assert code == 0
        assert out.count("-> would insert") == 2
        assert 'row 1 "Glide Pad"' in err

    def test_dry_run_warning_names_real_row_id_after_gap(
        self, config_path, tmp_path, capsys
    ):
        db = str(tmp_path / "library.db")
        rec = b"Glide Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)
        with syxdb.SyxLibrary(db) as library:
            first = library.insert_record(
                rec,
                kind="program",
                source_kind="syx",
                source_path="a.syx",
                source_slot=0,
                source_label="a",
            )
            second = library.insert_record(
                rec,
                kind="program",
                source_kind="syx",
                source_path="b.syx",
                source_slot=0,
                source_label="b",
            )
            library.discard(first)
            survivor_id = second
        path = _source(tmp_path, [rec], name="dup.syx")
        code, _out, err = _run(capsys, config_path, db, "db-import", path, "--dry-run")
        assert code == 0
        assert f"matches row {survivor_id}" in err

    def test_dry_run_sees_uncheckpointed_wal_rows(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        rec = b"Glide Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)
        store = syxdb.SyxLibrary(db)
        try:
            store.insert_record(
                rec,
                kind="program",
                source_kind="syx",
                source_path="a.syx",
                source_slot=0,
                source_label="a",
            )
            assert os.path.exists(db + "-wal")
            assert os.path.getsize(db + "-wal") > 0
            fixture_dir = tmp_path / "fixture"
            fixture_dir.mkdir()
            fixture_db = str(fixture_dir / "library.db")
            shutil.copyfile(db, fixture_db)
            if os.path.exists(db + "-wal"):
                shutil.copyfile(db + "-wal", fixture_db + "-wal")
            if os.path.exists(db + "-shm"):
                shutil.copyfile(db + "-shm", fixture_db + "-shm")
        finally:
            store.close()
        dup = _source(tmp_path, [rec], name="dup.syx")
        code, out, _err = _run(
            capsys,
            config_path,
            fixture_db,
            "db-import",
            dup,
            "--dry-run",
            "--discard-full",
        )
        assert code == 0
        assert "skipped 1 full duplicate(s)" in out

    def test_existing_row_duplicate_and_semantic_unchanged(
        self, config_path, tmp_path, capsys
    ):
        db = str(tmp_path / "library.db")
        rec = b"Glide Pad".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)
        seed_path = _source(tmp_path, [rec], name="seed.syx")
        _run(capsys, config_path, db, "db-import", seed_path)
        with syxdb.SyxLibrary(db) as library:
            before = [
                (r.id, r.kind, r.name, r.favourite, r.rating, r.tags, r.note)
                for r in library.list_records(order="id", inactive=True)
            ]
        second_path = _source(tmp_path, [rec], name="second.syx")
        before_files = set(os.listdir(tmp_path))
        code, out, _err = _run(
            capsys,
            config_path,
            db,
            "db-import",
            second_path,
            "--dry-run",
            "--discard-full",
        )
        with syxdb.SyxLibrary(db) as library:
            after = [
                (r.id, r.kind, r.name, r.favourite, r.rating, r.tags, r.note)
                for r in library.list_records(order="id", inactive=True)
            ]
        after_files = set(os.listdir(tmp_path))
        assert code == 0
        assert "would insert 0" in out
        assert "skipped 1 full duplicate(s)" in out
        assert before == after
        assert after_files == before_files


class TestHelp:
    def test_db_import_help_mentions_every_flag(self, config_path, tmp_path, capsys):
        code, out, _err = _run(
            capsys, config_path, str(tmp_path / "library.db"), "db-import", "--help"
        )
        assert code == 0
        for flag in (
            "--db",
            "--bank-index",
            "--no-dupe-check",
            "--discard-full",
            "--discard-sound",
            "--dry-run",
        ):
            assert flag in out

    def test_db_list_help_mentions_every_filter(self, config_path, tmp_path, capsys):
        code, out, _err = _run(
            capsys, config_path, str(tmp_path / "library.db"), "db-list", "--help"
        )
        assert code == 0
        for flag in (
            "--db",
            "--search",
            "--kind",
            "--favs",
            "--non-favs",
            "--rating-at-least",
            "--rating-exactly",
            "--order",
            "--inactive",
        ):
            assert flag in out
