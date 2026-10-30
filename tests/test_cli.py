# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Command-line description of the family's exit codes."""

from __future__ import annotations

import argparse
import json

import pytest

from vinsynlib import render, spec
from x5 import dumps, livenames
from x5 import messages as m
from x5ded import cli
from x5ded.app import build_parser as app_build_parser
from x5ded.cli import _cmd_banks, _cmd_list, _cmd_names
from x5ded.cli import build_parser as cli_build_parser


def test_cli_help_contains_exit_codes() -> None:
    help_text = cli_build_parser().format_help()
    for token in ("exit codes", "0", "1", "2", "built from"):
        assert token in help_text


def test_app_help_contains_exit_codes() -> None:
    help_text = app_build_parser().format_help()
    for token in ("exit codes", "0", "1", "2", "built from"):
        assert token in help_text


def test_cli_epilog_numbers_from_spec() -> None:
    parser = cli_build_parser()
    epilog = parser.epilog or ""
    assert str(spec.EXIT_OK) in epilog
    assert str(spec.EXIT_ERROR) in epilog
    assert str(spec.EXIT_USAGE) in epilog


def test_app_epilog_numbers_from_spec() -> None:
    parser = app_build_parser()
    epilog = parser.epilog or ""
    assert str(spec.EXIT_OK) in epilog
    assert str(spec.EXIT_ERROR) in epilog
    assert str(spec.EXIT_USAGE) in epilog


def test_cli_offline_command_parses() -> None:
    parser = cli_build_parser()
    args = parser.parse_args(["banks"])
    assert args.command == "banks"


def test_cli_bad_command_exits_2() -> None:
    parser = cli_build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["not-a-command"])
    assert exc.value.code == 2


def test_cmd_banks_uses_family_table(capsys, tmp_path) -> None:
    _cmd_banks(
        None,
        argparse.Namespace(catalog=str(tmp_path / "missing.json"), live_names=None),
    )
    out = capsys.readouterr().out
    assert " | " in out
    assert "id" in out


def test_render_table_empty_case() -> None:
    assert render.table(["a"], []) == ""


def test_cmd_list_shows_headers_and_rows(capsys, tmp_path) -> None:
    _cmd_list(
        None,
        argparse.Namespace(
            bank="A", catalog=str(tmp_path / "missing.json"), live_names=None
        ),
    )
    out = capsys.readouterr().out
    assert "#" in out
    assert "name" in out
    assert "PC" in out
    lines = [line for line in out.splitlines() if line.strip()]
    # header + separator + 100 rows
    assert len(lines) >= 102
    assert out.strip() != ""


def test_cmd_names_uses_printed_catalog_not_live(capsys, tmp_path, monkeypatch) -> None:
    # The old path went through _catalog(), which applies the live overlay.
    # Fail loudly if that overlay is used here again.
    def refuse_overlay(*_args, **_kwargs):
        raise AssertionError("x5cli names must not apply the live overlay")

    monkeypatch.setattr(livenames, "apply_to", refuse_overlay)

    printed = tmp_path / "printed.json"
    printed.write_text(
        json.dumps({"banks": {"A": [{"pc": 0, "name": "Printed"}]}}),
        encoding="utf-8",
    )
    live = tmp_path / "live.json"
    livenames.save({"A:000": "Cached"}, str(live))

    class FakeDevice:
        def read_bank_names(self, bank):
            assert bank == "A"
            return {0: "Unit"}

    _cmd_names(
        FakeDevice(),
        argparse.Namespace(bank="A", catalog=str(printed), live_names=str(live)),
    )
    out = capsys.readouterr().out
    assert "Printed" in out
    assert "Cached" not in out
    assert "*" in out


def test_rename_missing_allow_write_exits_gate(capsys) -> None:
    class FakeDevice:
        pass

    with pytest.raises(SystemExit) as exc:
        cli._cmd_rename(
            FakeDevice(),
            argparse.Namespace(allow_write=False, bank="A", number=1, name="Test"),
        )
    assert (
        str(exc.value)
        == "error: the write gate is locked; pass --allow-write to rename"
    )


def test_rename_bank_g_refused(capsys) -> None:
    class FakeDevice:
        pass

    with pytest.raises(SystemExit) as exc:
        cli._cmd_rename(
            FakeDevice(),
            argparse.Namespace(allow_write=True, bank="G", number=1, name="Test"),
        )
    assert str(exc.value) == "error: Bank G is ROM"


def test_rename_program_success(tmp_path, capsys, monkeypatch) -> None:
    from x5 import backup
    from x5.dumps import BulkDump

    record = bytearray(dumps.PROGRAM_RECORD)
    record[:10] = list(m.encode_name("OldName"))
    records = []
    for i in range(100):
        if i == 0:
            records.append(bytes(record))
        else:
            records.append(bytes(bytearray(dumps.PROGRAM_RECORD)))
    bulk = BulkDump(
        function=m.Function.ALL_PROGRAM_DUMP,
        bank_id="A",
        leading=0,
        record_size=dumps.PROGRAM_RECORD,
        records=tuple(records),
    )

    written = []

    class FakeDevice:
        description = "fake"

        def read_bank_dump(self, bank_id):
            assert bank_id == "A"
            return bulk

        def write_program_record(self, rec, pc):
            written.append((bytes(rec), pc))

    backup_dir = tmp_path / "backupdir"
    backup_dir.mkdir(parents=True)
    monkeypatch.setattr(backup, "new_backup_dir", lambda: str(backup_dir))
    monkeypatch.setattr(backup, "DEFAULT_ROOT", str(tmp_path / "backups"))

    args = argparse.Namespace(allow_write=True, bank="A", number=0, name="NewName")
    cli._cmd_rename(FakeDevice(), args)
    out = capsys.readouterr().out
    assert "renamed" in out
    assert "backup" in out
    assert len(written) == 1
    rec_written, pc = written[0]
    assert pc == 0
    assert rec_written[:7] == bytes([ord(c) for c in "NewName"])


def test_rename_combination_success(tmp_path, capsys, monkeypatch) -> None:
    from x5 import backup
    from x5.dumps import BulkDump

    record = bytearray(dumps.COMBINATION_RECORD)
    records = [bytes(record) for _ in range(100)]
    bulk = BulkDump(
        function=m.Function.ALL_COMBINATION_DUMP,
        bank_id="C",
        leading=0,
        record_size=dumps.COMBINATION_RECORD,
        records=tuple(records),
    )
    written = []

    class FakeDevice:
        description = "fake"

        def read_bank_dump(self, bank_id):
            assert bank_id == "C"
            return bulk

        def write_combination_record(self, rec, pc):
            written.append((bytes(rec), pc))

    backup_dir = tmp_path / "backupdir"
    backup_dir.mkdir(parents=True)
    monkeypatch.setattr(backup, "new_backup_dir", lambda: str(backup_dir))
    monkeypatch.setattr(backup, "DEFAULT_ROOT", str(tmp_path / "backups"))

    args = argparse.Namespace(allow_write=True, bank="C", number=0, name="ComboX")
    cli._cmd_rename(FakeDevice(), args)
    out = capsys.readouterr().out
    assert "renamed" in out
    assert len(written) == 1
    rec_written, pc = written[0]  # noqa: RUF059
    assert pc == 0


def test_rename_backup_failure_aborts(tmp_path, monkeypatch) -> None:
    from x5 import backup
    from x5.dumps import BulkDump

    record = bytearray(dumps.PROGRAM_RECORD)
    records = [bytes(record) for _ in range(100)]
    bulk = BulkDump(
        function=m.Function.ALL_PROGRAM_DUMP,
        bank_id="A",
        leading=0,
        record_size=dumps.PROGRAM_RECORD,
        records=tuple(records),
    )
    written = []

    class FakeDevice:
        description = "fake"

        def read_bank_dump(self, bank_id):
            return bulk

        def write_program_record(self, rec, pc):
            written.append((rec, pc))

    def boom(*args, **kwargs):
        raise RuntimeError("backup failed")

    monkeypatch.setattr(backup, "save", boom)
    args = argparse.Namespace(allow_write=True, bank="A", number=0, name="Bad")
    with pytest.raises(RuntimeError):
        cli._cmd_rename(FakeDevice(), args)
    assert len(written) == 0  # no write happened
