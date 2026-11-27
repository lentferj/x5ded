# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#

"""``x5cli db-dedupe``: duplicate scan over stored content.

Every database path is injected from ``tmp_path`` and every record is an
invented program; no device is opened and no write gate is asked for.
Report mode changes nothing; the discard modes delete rows and merge
annotations into the survivor.
"""

from __future__ import annotations

import sqlite3

import pytest

from x5 import dumps
from x5.syxdb import SyxLibrary
from x5ded import cli


@pytest.fixture
def config_path(tmp_path):
    return str(tmp_path / "config.toml")


def _cli(config, db, *argv):
    command, *rest = argv
    return ["--config", config, command, "--db", db, *rest]


# redefine _run locally to avoid cross-test import fragility
def _run_local(capsys, config, db, *argv):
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


def _record(name, size, *, sound=0, fx=False):
    record = bytearray(size)
    record[:10] = name.ljust(10).encode()[:10]
    if sound:
        record[50] = sound
    if fx:
        offset = 135 if size == dumps.PROGRAM_RECORD else 11
        record[offset] ^= 0x01
    return bytes(record)


def _count(db):
    with SyxLibrary(db) as library:
        return library.count()


def _backdate(db, row_id, when):
    connection = sqlite3.connect(db)
    try:
        connection.execute(
            "UPDATE records SET imported_at = ? WHERE id = ?", (when, row_id)
        )
        connection.commit()
    finally:
        connection.close()


def _seed_group(db):
    best_record = _record("Alpha Pad", dumps.PROGRAM_RECORD, sound=1)
    full_record = _record("Alpha Pad", dumps.PROGRAM_RECORD, sound=1)
    fx_record = _record("Alpha Pad", dumps.PROGRAM_RECORD, sound=1, fx=True)
    single_a = _record("Beta Pad", dumps.PROGRAM_RECORD, sound=2)
    single_b = _record("Gamma Pad", dumps.PROGRAM_RECORD, sound=3)

    with SyxLibrary(db) as library:
        best_id = library.insert_record(
            best_record,
            kind="program",
            source_kind="syx",
            source_path="g.syx",
            source_slot=0,
            source_label="g",
        )
        full_id = library.insert_record(
            full_record,
            kind="program",
            source_kind="syx",
            source_path="g.syx",
            source_slot=1,
            source_label="g",
        )
        fx_id = library.insert_record(
            fx_record,
            kind="program",
            source_kind="syx",
            source_path="g.syx",
            source_slot=2,
            source_label="g",
        )
        single_ids = [
            library.insert_record(
                rec_,
                kind="program",
                source_kind="syx",
                source_path="g.syx",
                source_slot=3 + i,
                source_label="g",
            )
            for i, rec_ in enumerate((single_a, single_b))
        ]
        library.set_rating(best_id, 5)
        library.set_rating(full_id, 2)
        library.set_favourite(full_id, True)
        library.set_tags(full_id, "warm")
        library.set_note(full_id, "keep me")
    _backdate(db, full_id, 1000.0)
    return best_id, full_id, fx_id, single_ids


# Replace _run usage with local
_run = _run_local


class TestDbDedupeReport:
    def test_report_lists_groups_tier_texts_and_summary(
        self, config_path, tmp_path, capsys
    ):
        db = str(tmp_path / "library.db")
        best_id, full_id, fx_id, _single_ids = _seed_group(db)
        before = _count(db)

        code, out, _err = _run(capsys, config_path, db, "db-dedupe")
        assert code == 0
        assert "100% duplicate (sound and FX identical)" in out
        assert "same sound, FX settings differ" in out
        assert "1 group(s)" in out
        assert "2 duplicate row(s)" in out
        assert "1 full" in out
        assert "1 fx-only" in out
        assert str(full_id) in out
        assert str(fx_id) in out
        assert str(best_id) in out
        assert _count(db) == before

    def test_bare_is_report_and_does_not_delete(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        _seed_group(db)
        before = _count(db)
        code, _out, _err = _run(capsys, config_path, db, "db-dedupe")
        assert code == 0
        assert _count(db) == before

    def test_report_flag_explicit(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        _seed_group(db)
        before = _count(db)
        code, out, _err = _run(capsys, config_path, db, "db-dedupe", "--report")
        assert code == 0
        assert "group(s)" in out
        assert _count(db) == before

    def test_names_differ_note_when_applicable(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        with SyxLibrary(db) as library:
            library.insert_record(
                _record("Alpha Pad", dumps.PROGRAM_RECORD, sound=1),
                kind="program",
                source_kind="syx",
                source_path="g.syx",
                source_slot=0,
                source_label="g",
            )
            library.insert_record(
                _record("Omega Pad", dumps.PROGRAM_RECORD, sound=1),
                kind="program",
                source_kind="syx",
                source_path="g.syx",
                source_slot=1,
                source_label="g",
            )
        code, out, _err = _run(capsys, config_path, db, "db-dedupe")
        assert code == 0
        assert "names differ" in out


class TestDbDedupeDiscardFull:
    def test_full_dupe_gone_fxonly_and_best_remain_merged(
        self, config_path, tmp_path, capsys
    ):
        db = str(tmp_path / "library.db")
        best_id, full_id, fx_id, single_ids = _seed_group(db)

        code, out, _err = _run(capsys, config_path, db, "db-dedupe", "--discard-full")
        assert code == 0
        assert "discarded row" in out
        assert str(full_id) in out

        with SyxLibrary(db) as library:
            assert library.get(full_id) is None
            best = library.get(best_id)
            assert best is not None
            assert best.rating == 5
            assert best.favourite is True
            assert best.tags == "warm"
            assert best.note == "keep me"
            assert best.imported_at == 1000.0
            assert library.get(fx_id) is not None
            for sid in single_ids:
                assert library.get(sid) is not None
        assert _count(db) == 4

    def test_output_reports_discard(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        _best_id, full_id, _fx_id, _ = _seed_group(db)
        code, out, _err = _run(capsys, config_path, db, "db-dedupe", "--discard-full")
        assert code == 0
        assert "discarded row" in out
        assert str(full_id) in out
        assert "1 group(s)" in out
        assert "2 duplicate row(s)" in out


class TestDbDedupeDiscardSound:
    def test_only_best_remains_singletons_untouched(
        self, config_path, tmp_path, capsys
    ):
        db = str(tmp_path / "library.db")
        best_id, full_id, fx_id, single_ids = _seed_group(db)

        code, out, _err = _run(capsys, config_path, db, "db-dedupe", "--discard-sound")
        assert code == 0
        assert "discarded row" in out

        with SyxLibrary(db) as library:
            assert library.get(best_id) is not None
            assert library.get(full_id) is None
            assert library.get(fx_id) is None
            for sid in single_ids:
                assert library.get(sid) is not None
        assert _count(db) == 3


class TestDbDedupeCombined:
    def test_combined_flags_discard_every_non_best_row(
        self, config_path, tmp_path, capsys
    ):
        db = str(tmp_path / "library.db")
        best_id, full_id, fx_id, single_ids = _seed_group(db)

        code, out, _err = _run(
            capsys,
            config_path,
            db,
            "db-dedupe",
            "--discard-full",
            "--discard-sound",
        )
        assert code == 0
        assert "discarded row" in out

        with SyxLibrary(db) as library:
            assert library.get(best_id) is not None
            assert library.get(full_id) is None
            assert library.get(fx_id) is None
            for sid in single_ids:
                assert library.get(sid) is not None
        assert _count(db) == 3


class TestDbDedupeCounts:
    def test_counts_add_up_across_groups(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        with SyxLibrary(db) as library:
            for _ in range(3):
                library.insert_record(
                    _record("Same A", dumps.PROGRAM_RECORD, sound=7),
                    kind="program",
                    source_kind="syx",
                    source_path="a.syx",
                    source_slot=0,
                    source_label="a.syx",
                )
            for _ in range(2):
                library.insert_record(
                    _record("Same B", dumps.PROGRAM_RECORD, sound=8, fx=True)
                    if False
                    else _record("Same B", dumps.PROGRAM_RECORD, sound=8),
                    kind="program",
                    source_kind="syx",
                    source_path="b.syx",
                    source_slot=0,
                    source_label="b.syx",
                )

        code, _out, _err = _run(capsys, config_path, db, "db-dedupe", "--discard-sound")
        assert code == 0
        with SyxLibrary(db) as library:
            assert library.count() == 2


class TestDbDedupeEmpty:
    def test_empty_library_says_so_and_exits_zero(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        code, out, _err = _run(capsys, config_path, db, "db-dedupe")
        assert code == 0
        assert "no duplicates" in out
        assert "0 group(s)" in out


class TestDbDedupeOffline:
    def test_no_device_needed(self):
        args = cli.build_parser().parse_args(["db-dedupe"])
        assert cli._needs_device(args) is False
        assert cli._writes(args) is False

    def test_help_mentions_flags(self, config_path, tmp_path, capsys):
        db = str(tmp_path / "library.db")
        code, out, _err = _run(capsys, config_path, db, "db-dedupe", "--help")
        assert code == 0
        for flag in ("--db", "--report", "--discard-full", "--discard-sound"):
            assert flag in out
