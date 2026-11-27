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

"""``x5cli db-capture``: whole-bank reads into the local library.

The fake unit logs the banks it was asked for, so the two load-bearing rules
are checked at the device boundary: every capture is one whole-bank read, and
Bank G is never requested. Every record is synthetic with an invented name;
no port is opened and no user data directory is touched. The duplicate tests
capture the same fake twice, so each hit is a hit against this sweep's own
earlier row rather than against a fixture.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from x5 import dumps, effects, syxdb
from x5 import favorites as fav
from x5 import messages as m
from x5ded import cli, demo


def _record(name: str, kind: str, *, sound: int = 0, fx: bool = False) -> bytes:
    size = dumps.PROGRAM_RECORD if kind == "program" else dumps.COMBINATION_RECORD
    record = bytearray(size)
    record[: m.NAME_LEN] = name.ljust(m.NAME_LEN).encode()[: m.NAME_LEN]
    # The name is masked by the fingerprint; this byte makes each slot its
    # own sound, the way a real bank's records are distinct.
    record[50] = sound
    if fx:
        offset = effects.block_offset(kind)
        record[offset] ^= 0x01
    return bytes(record)


def _bulk(bank_id: str, records: list[bytes]) -> dumps.BulkDump:
    kind = "program" if bank_id == "A" else "combination"
    return dumps.BulkDump(
        function=(
            m.Function.ALL_PROGRAM_DUMP
            if bank_id == "A"
            else m.Function.ALL_COMBINATION_DUMP
        ),
        bank_id=bank_id,
        leading=0,
        record_size=(
            dumps.PROGRAM_RECORD if kind == "program" else dumps.COMBINATION_RECORD
        ),
        records=tuple(records),
    )


class FakeDevice:
    """A unit with 100 invented records per bank, and named read refusals."""

    def __init__(
        self,
        *,
        a: dumps.BulkDump | None = None,
        c: dumps.BulkDump | None = None,
        fail: dict[str, str] | None = None,
    ) -> None:
        self.a = a or _bulk(
            "A", [_record(f"Wisp {i:02d}", "program", sound=i) for i in range(100)]
        )
        self.c = c or _bulk(
            "C",
            [_record(f"Drift {i:02d}", "combination", sound=i) for i in range(100)],
        )
        self.fail = fail or {}
        self.reads: list[str] = []
        self.writes: list[tuple[int, bytes]] = []

    def read_bank_dump(self, bank_id: str) -> dumps.BulkDump:
        self.reads.append(bank_id)
        if bank_id in self.fail:
            raise RuntimeError(self.fail[bank_id])
        return self.a if bank_id == "A" else self.c

    def write_program_record(self, record: bytes, destination: int) -> None:
        self.writes.append((destination, bytes(record)))

    def write_combination_record(self, record: bytes, destination: int) -> None:
        self.writes.append((destination, bytes(record)))


class LoggingDemo(demo.DemoDevice):
    """The demo unit, plus the banks the CLI asked it to dump."""

    def __init__(self) -> None:
        super().__init__()
        self.reads: list[str] = []

    def read_bank_dump(self, bank_id, *, timeout=None):
        self.reads.append(bank_id)
        return super().read_bank_dump(bank_id, timeout=timeout)


class RefusingDemo(LoggingDemo):
    """A demo whose named bank answers the known intermittent refusal."""

    def __init__(self, bank: str) -> None:
        super().__init__()
        self.bank = bank

    def read_bank_dump(self, bank_id, *, timeout=None):
        if bank_id == self.bank:
            self.reads.append(bank_id)
            raise RuntimeError("data format error")
        return super().read_bank_dump(bank_id, timeout=timeout)


def _use_demo(monkeypatch, device):
    """Hand every ``--demo`` invocation the same fake unit."""
    monkeypatch.setattr(demo, "DemoDevice", lambda: device)
    return device


def _args(db: str, *argv: str):
    return cli.build_parser().parse_args(["db-capture", "--db", db, *argv])


def _run_main(capsys, config: str, db: str, *argv: str) -> tuple[int, str, str]:
    """Run one capture through ``main``, keeping any SystemExit's message."""
    code = 0
    message = ""
    try:
        code = cli.main(["--demo", "--config", config, "db-capture", "--db", db, *argv])
    except SystemExit as exc:
        if isinstance(exc.code, int):
            code = exc.code
        else:
            code = 1
            message = "" if exc.code is None else f"\n{exc.code}"
    captured = capsys.readouterr()
    return code, captured.out, captured.err + message


def _count(db: str) -> int:
    with syxdb.SyxLibrary(db) as library:
        return library.count()


def _rows(db: str):
    with syxdb.SyxLibrary(db) as library:
        return library.list_records(order="id")


class TestCapture:
    def test_both_banks_are_read_whole_and_inserted_with_device_provenance(
        self, tmp_path, capsys
    ):
        """One read per bank lands 200 rows carrying the slot and bank label."""
        device = FakeDevice()
        db = str(tmp_path / "library.db")
        code = cli._cmd_db_capture(device, _args(db))
        out, err = capsys.readouterr()
        assert code == 0
        assert "inserted 200" in out
        assert err == ""
        assert device.reads == ["A", "C"]
        assert device.writes == []

        rows = _rows(db)
        assert len(rows) == 200
        programs = [row for row in rows if row.kind == "program"]
        combos = [row for row in rows if row.kind == "combination"]
        assert len(programs) == len(combos) == 100
        assert [row.source_slot for row in programs] == list(range(100))
        assert [row.source_slot for row in combos] == list(range(100))
        assert all(row.source_kind == "device" for row in rows)
        assert all(row.source_path == "" for row in rows)
        assert {row.source_label for row in programs} == {"device A"}
        assert {row.source_label for row in combos} == {"device C"}
        assert programs[0].name == "Wisp 00"
        assert combos[0].name == "Drift 00"

    @pytest.mark.parametrize(
        "case",
        [
            ("A", "program", "device A", dumps.PROGRAM_RECORD),
            ("C", "combination", "device C", dumps.COMBINATION_RECORD),
        ],
    )
    def test_one_named_bank_reads_nothing_else(self, tmp_path, capsys, case):
        """``--bank`` narrows the sweep to a single whole-bank read."""
        bank, kind, label, size = case
        device = FakeDevice()
        db = str(tmp_path / "library.db")
        code = cli._cmd_db_capture(device, _args(db, "--bank", bank))
        out, _err = capsys.readouterr()
        assert code == 0
        assert "inserted 100" in out
        assert device.reads == [bank]
        rows = _rows(db)
        assert len(rows) == 100
        assert {row.kind for row in rows} == {kind}
        assert {row.source_label for row in rows} == {label}
        assert all(len(row.record) == size for row in rows), (
            f"{kind} rows keep their {size}-byte record"
        )

    def test_a_captured_record_matches_its_own_duplicate_check(self, tmp_path, capsys):
        """The second sweep warns on the row the first sweep just inserted."""
        db = str(tmp_path / "library.db")
        device = FakeDevice()
        assert cli._cmd_db_capture(device, _args(db)) == 0
        capsys.readouterr()
        assert _count(db) == 200
        with syxdb.SyxLibrary(db) as library:
            row = library.get(1)
            assert row is not None
            matches = library.find_matches(row.record, row.kind)
        assert [match.row.id for match in matches] == [1]
        assert matches[0].tier == "full"

        assert cli._cmd_db_capture(FakeDevice(), _args(db)) == 0
        out, err = capsys.readouterr()
        assert "inserted 200" in out
        assert 'matches row 1 "Wisp 00"' in err
        assert "100% duplicate (sound and FX identical)" in err
        assert _count(db) == 400

    @pytest.mark.parametrize(
        ("flags", "expected", "warns"),
        [
            ((), 2, True),
            (("--no-dupe-check",), 2, False),
            (("--discard-full",), 1, False),
            (("--discard-sound",), 1, False),
        ],
    )
    def test_each_duplicate_policy_behaves_per_the_table(
        self, tmp_path, capsys, flags, expected, warns
    ):
        """The four policies keep, bypass or silently skip a full hit."""
        db = str(tmp_path / "library.db")
        first = _bulk("A", [_record("Glow Pad", "program")])
        assert cli._cmd_db_capture(FakeDevice(a=first), _args(db, "--bank", "A")) == 0
        capsys.readouterr()

        second = FakeDevice(a=first)
        code = cli._cmd_db_capture(second, _args(db, "--bank", "A", *flags))
        out, err = capsys.readouterr()
        assert code == 0
        assert _count(db) == expected
        assert ("warning:" in err) is warns
        if flags in (("--discard-full",), ("--discard-sound",)):
            assert "inserted 0" in out
            assert "skip: 100% duplicate" in out

    def test_discard_full_keeps_an_fx_only_hit(self, tmp_path, capsys):
        """Only FX differing is not a full hit, so that policy inserts it."""
        db = str(tmp_path / "library.db")
        plain = _bulk("A", [_record("Glow Pad", "program")])
        bright = _bulk("A", [_record("Glow Pad", "program", fx=True)])
        assert cli._cmd_db_capture(FakeDevice(a=plain), _args(db, "--bank", "A")) == 0
        capsys.readouterr()
        code = cli._cmd_db_capture(
            FakeDevice(a=bright), _args(db, "--bank", "A", "--discard-full")
        )
        out, err = capsys.readouterr()
        assert code == 0
        assert _count(db) == 2
        assert "inserted 1" in out
        assert err == ""

    def test_discard_sound_skips_an_fx_only_hit(self, tmp_path, capsys):
        """The wider policy skips the same-sound hit and names its tier."""
        db = str(tmp_path / "library.db")
        plain = _bulk("A", [_record("Glow Pad", "program")])
        bright = _bulk("A", [_record("Glow Pad", "program", fx=True)])
        assert cli._cmd_db_capture(FakeDevice(a=plain), _args(db, "--bank", "A")) == 0
        capsys.readouterr()
        code = cli._cmd_db_capture(
            FakeDevice(a=bright), _args(db, "--bank", "A", "--discard-sound")
        )
        out, err = capsys.readouterr()
        assert code == 0
        assert _count(db) == 1
        assert "skip: same sound, FX settings differ" in out
        assert "inserted 0" in out
        assert err == ""

    @pytest.mark.parametrize("failed", ["A", "C"])
    def test_a_refused_bank_is_named_and_the_other_bank_still_lands(
        self, tmp_path, capsys, failed
    ):
        """A whole-bank refusal is named; the independent read still lands."""
        device = FakeDevice(fail={failed: "data format error"})
        db = str(tmp_path / "library.db")
        code = cli._cmd_db_capture(device, _args(db))
        out, err = capsys.readouterr()
        assert code == 1
        assert device.reads == ["A", "C"]
        assert f"cannot read device {failed}: data format error" in err
        assert "failed bank(s): 1" in out
        rows = _rows(db)
        assert len(rows) == 100
        assert {row.source_label for row in rows} == {
            "device C" if failed == "A" else "device A"
        }

    def test_main_exits_one_when_a_bank_fails(self, tmp_path, monkeypatch, capsys):
        """The handler's partial-failure status reaches the command line."""
        device = _use_demo(monkeypatch, RefusingDemo("A"))
        db = str(tmp_path / "library.db")
        code, _out, err = _run_main(capsys, str(tmp_path / "config.toml"), db)
        assert code == 1
        assert "cannot read device A: data format error" in err
        assert device.reads == ["A", "C"]
        assert _count(db) == 100

    def test_bank_g_is_refused_before_any_request(self, tmp_path):
        """G has no dump request: the parser and the handler both say so."""
        db = str(tmp_path / "library.db")
        with pytest.raises(SystemExit) as refused:
            cli.build_parser().parse_args(["db-capture", "--bank", "G"])
        assert refused.value.code == 2
        device = FakeDevice()
        args = _args(db)
        args.bank = "G"
        with pytest.raises(SystemExit, match="Bank G"):
            cli._cmd_db_capture(device, args)
        assert device.reads == []
        assert not Path(db).exists()

    def test_capture_needs_a_device_but_not_the_write_gate(self):
        """A capture reads the unit; it is neither offline nor gated."""
        args = cli.build_parser().parse_args(["db-capture"])
        assert cli._needs_device(args) is True
        assert cli._writes(args) is False


class TestCaptureAnnotations:
    def test_annotations_are_copied_once_into_inserted_rows(self, tmp_path, capsys):
        """A favourite slot's rating, tags and note travel into the new row."""
        db = str(tmp_path / "library.db")
        fav_path = str(tmp_path / "fav.db")
        with fav.Favorites(fav_path) as store:
            store.add("A", 3, name="Wisp 03", rating=4, tags="warm, glass", note="keep")
            store.add("C", 5, name="Drift 05", rating=2, tags="soft", note="combo")
        assert (
            cli._cmd_db_capture(FakeDevice(), _args(db, "--favorites", fav_path)) == 0
        )
        capsys.readouterr()

        with syxdb.SyxLibrary(db) as library:
            rows = library.list_records(order="id")
            a3 = next(
                row for row in rows if row.kind == "program" and row.source_slot == 3
            )
            c5 = next(
                row
                for row in rows
                if row.kind == "combination" and row.source_slot == 5
            )
            plain = next(
                row for row in rows if row.kind == "program" and row.source_slot == 4
            )
        assert (a3.favourite, a3.rating, a3.tags, a3.note) == (
            True,
            4,
            "warm, glass",
            "keep",
        )
        assert (c5.favourite, c5.rating, c5.tags, c5.note) == (
            True,
            2,
            "soft",
            "combo",
        )
        assert (plain.favourite, plain.rating, plain.tags, plain.note) == (
            False,
            0,
            "",
            "",
        )

        # The copy is a snapshot: editing the favourites later changes no row.
        with fav.Favorites(fav_path) as store:
            store.set_rating("A", 3, 1)
            store.remove("C", 5)
        with syxdb.SyxLibrary(db) as library:
            assert library.get(a3.id).rating == 4
            assert library.get(c5.id).rating == 2

    def test_a_skipped_duplicate_keeps_its_own_annotations(self, tmp_path, capsys):
        """Discarding the incoming hit never overwrites the surviving row."""
        db = str(tmp_path / "library.db")
        fav_path = str(tmp_path / "fav.db")
        with fav.Favorites(fav_path) as store:
            store.add("A", 3, name="Wisp 03", rating=1, tags="new", note="incoming")
        assert cli._cmd_db_capture(FakeDevice(), _args(db)) == 0
        with syxdb.SyxLibrary(db) as library:
            survivor = next(
                row for row in library.list_records() if row.source_slot == 3
            )
            library.set_rating(survivor.id, 5)
            library.set_note(survivor.id, "original")
        capsys.readouterr()

        code = cli._cmd_db_capture(
            FakeDevice(),
            _args(db, "--favorites", fav_path, "--discard-sound"),
        )
        assert code == 0
        assert _count(db) == 200
        with syxdb.SyxLibrary(db) as library:
            kept = library.get(survivor.id)
            assert kept is not None
            assert (kept.favourite, kept.rating, kept.tags, kept.note) == (
                False,
                5,
                "",
                "original",
            )

    def test_demo_capture_without_favorites_opens_no_real_store(
        self, tmp_path, monkeypatch, capsys
    ):
        """Demo names are invented, so the real favourites are never consulted."""
        device = _use_demo(monkeypatch, LoggingDemo())

        def forbidden(*_args, **_kwargs):
            raise AssertionError("demo capture opened the real favourites store")

        monkeypatch.setattr(cli.fav, "Favorites", forbidden)
        db = str(tmp_path / "library.db")
        code, out, err = _run_main(capsys, str(tmp_path / "config.toml"), db)
        assert code == 0
        assert "inserted 200" in out
        assert err == ""
        assert device.reads == ["A", "C"]
        assert _count(db) == 200

    def test_demo_capture_with_explicit_favorites_reads_that_store(
        self, tmp_path, monkeypatch, capsys
    ):
        """An explicit path is the one exception to the demo no-store rule."""
        device = _use_demo(monkeypatch, LoggingDemo())
        fav_path = str(tmp_path / "fav.db")
        with fav.Favorites(fav_path) as store:
            store.add("A", 2, name="invented", rating=3, tags="demo", note="explicit")
        opened: list[str | None] = []
        original = fav.Favorites

        class CountingFavorites(original):
            def __init__(self, path=None, **kwargs) -> None:
                opened.append(path)
                super().__init__(path, **kwargs)

        monkeypatch.setattr(cli.fav, "Favorites", CountingFavorites)
        db = str(tmp_path / "library.db")
        code, _out, err = _run_main(
            capsys, str(tmp_path / "config.toml"), db, "--favorites", fav_path
        )
        assert code == 0
        assert err == ""
        assert opened == [fav_path]
        assert device.reads == ["A", "C"]
        with syxdb.SyxLibrary(db) as library:
            row = next(row for row in library.list_records() if row.source_slot == 2)
            assert (row.favourite, row.rating, row.tags, row.note) == (
                True,
                3,
                "demo",
                "explicit",
            )
