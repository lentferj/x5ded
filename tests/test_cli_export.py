# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

from __future__ import annotations

import argparse

import pytest

from x5 import dumps, sysex
from x5 import messages as m
from x5.favorites import Favorites
from x5ded import cli


def _prog_record(name: str) -> bytes:
    return name.encode().ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)


def _combo_record(name: str) -> bytes:
    return name.encode().ljust(10) + bytes(dumps.COMBINATION_RECORD - 10)


def _bulk(kind: str, prefix: str) -> dumps.BulkDump:
    if kind == "program":
        records = tuple(_prog_record(f"{prefix}{i:02d}") for i in range(100))
        return dumps.BulkDump(
            function=m.Function.ALL_PROGRAM_DUMP,
            bank_id="A",
            leading=0,
            record_size=dumps.PROGRAM_RECORD,
            records=records,
        )
    records = tuple(_combo_record(f"{prefix}{i:02d}") for i in range(100))
    return dumps.BulkDump(
        function=m.Function.ALL_COMBINATION_DUMP,
        bank_id="C",
        leading=0,
        record_size=dumps.COMBINATION_RECORD,
        records=records,
    )


class FakeDevice:
    def __init__(self):
        self.a = _bulk("program", "A")
        self.c = _bulk("combination", "C")
        self.reads: list[str] = []

    def read_bank_dump(self, bank_id):
        self.reads.append(bank_id)
        if bank_id == "A":
            return self.a
        if bank_id == "C":
            return self.c
        raise LookupError(bank_id)

    def close(self):
        return None


def test_parse_export_selected():
    parser = cli.build_parser()
    args = parser.parse_args(
        ["export", "selected", "A", "0", "C", "12", "--file", "out.syx"]
    )
    assert args.command == "export"
    assert args.export_mode == "selected"
    assert args.targets == ["A", "0", "C", "12"]
    assert args.file == "out.syx"
    assert args.overwrite is False


def test_parse_export_favourites_with_favorites():
    parser = cli.build_parser()
    args = parser.parse_args(
        [
            "export",
            "favourites",
            "--file",
            "f.syx",
            "--favorites",
            "my.db",
            "--overwrite",
        ]
    )
    assert args.command == "export"
    assert args.export_mode == "favourites"
    assert args.file == "f.syx"
    assert args.favorites == "my.db"
    assert args.overwrite is True


def test_parse_export_bank():
    parser = cli.build_parser()
    args = parser.parse_args(["export", "bank", "A", "--file", "a.syx"])
    assert args.command == "export"
    assert args.export_mode == "bank"
    assert args.bank == "A"
    assert args.file == "a.syx"


def test_cmd_export_selected(tmp_path, capsys):
    device = FakeDevice()
    out = tmp_path / "sel.syx"
    args = argparse.Namespace(
        command="export",
        export_mode="selected",
        targets=["C", "5", "A", "0"],
        file=str(out),
        overwrite=False,
        favorites=None,
        bank=None,
    )
    cli._cmd_export(device, args)
    text = capsys.readouterr().out
    assert "exported 2 record(s)" in text
    assert str(out) in text
    assert "bytes)" in text
    msgs = sysex.split_messages(out.read_bytes())
    names = []
    for msg in msgs:
        packet = m.parse(msg)
        assert packet is not None
        names.append(dumps.program_name(m.unpack7(packet.payload)).strip())
    assert names == ["C05", "A00"]


def test_cmd_export_favourites(tmp_path, capsys):
    device = FakeDevice()
    db_path = tmp_path / "fav.db"
    with Favorites(str(db_path)) as favs:
        favs.add("A", 2, name="a2")
        favs.add("C", 1, name="c1")
    out = tmp_path / "favs.syx"
    args = argparse.Namespace(
        command="export",
        export_mode="favourites",
        file=str(out),
        overwrite=False,
        favorites=str(db_path),
        targets=None,
        bank=None,
    )
    cli._cmd_export(device, args)
    text = capsys.readouterr().out
    assert "exported 2 record(s)" in text
    lib = sysex.read_library(str(out))
    names = [dumps.program_name(r.record).strip() for b in lib.banks for r in b.records]
    assert names == ["A02", "C01"]


def test_cmd_export_bank(tmp_path, capsys):
    device = FakeDevice()
    out = tmp_path / "a.syx"
    args = argparse.Namespace(
        command="export",
        export_mode="bank",
        bank="A",
        file=str(out),
        overwrite=False,
        favorites=None,
        targets=None,
    )
    cli._cmd_export(device, args)
    text = capsys.readouterr().out
    assert "exported 100 record(s)" in text
    lib = sysex.read_library(str(out))
    assert len(lib.banks) == 1
    assert lib.banks[0].kind == "program"
    assert len(lib.banks[0].records) == 100


def test_cmd_export_selected_odd_args(tmp_path):
    device = FakeDevice()
    args = argparse.Namespace(
        command="export",
        export_mode="selected",
        targets=["A", "0", "C"],
        file=str(tmp_path / "x.syx"),
        overwrite=False,
        favorites=None,
        bank=None,
    )
    with pytest.raises(SystemExit, match="odd number of arguments"):
        cli._cmd_export(device, args)


def test_cmd_export_selected_bad_pc(tmp_path):
    device = FakeDevice()
    args = argparse.Namespace(
        command="export",
        export_mode="selected",
        targets=["A", "nope"],
        file=str(tmp_path / "x.syx"),
        overwrite=False,
        favorites=None,
        bank=None,
    )
    with pytest.raises(SystemExit, match="integer"):
        cli._cmd_export(device, args)


def test_export_writable_path_failure_exits_cleanly(tmp_path, monkeypatch):
    device = FakeDevice()
    monkeypatch.setattr(cli, "_build_device", lambda args: device)
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    bad_path = blocker / "out.syx"
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["export", "bank", "A", "--file", str(bad_path)])
    assert "error:" in str(exc_info.value)


def test_backup_full_writable_path_failure_exits_cleanly(tmp_path, monkeypatch):
    class Dev(FakeDevice):
        def multi_setup(self, *, timeout=None):
            parts = tuple(bytes(dumps.MULTI_RECORD) for _ in range(16))
            return dumps.MultiDump(parts=parts, tail=bytes(dumps.MULTI_TAIL))

        def multi_setup_data(self, *, timeout=None):
            return bytes(35)

        def global_settings(self, *, timeout=None):
            return bytes(33)

    device = Dev()
    monkeypatch.setattr(cli, "_build_device", lambda args: device)
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    bad_path = blocker / "out.syx"
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["backup-full", "--file", str(bad_path)])
    assert "error:" in str(exc_info.value)
