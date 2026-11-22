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


def test_cmd_backup_bank_prints_path_and_creates_json(tmp_path, capsys, monkeypatch):
    from x5 import backup

    written_paths = []

    class FakeDevice:
        description = "fake"

        def read_bank_dump(self, bank_id):
            from x5 import banks, dumps
            from x5 import messages as m

            if bank_id == "A":
                record_size = dumps.PROGRAM_RECORD
                records = tuple(
                    bytes([i % 256] + [0] * (record_size - 1))
                    for i in range(banks.bank("A").count)
                )
                return dumps.BulkDump(
                    function=m.Function.ALL_PROGRAM_DUMP,
                    bank_id="A",
                    leading=0,
                    record_size=record_size,
                    records=records,
                )
            raise LookupError

    backup_dir = tmp_path / "bd"
    backup_dir.mkdir()

    def fake_save(  # noqa: PLR0913
        *,
        kind,
        slot,
        name,
        device_id,
        source,
        blocks,
        directory=None,
    ):
        p = backup_dir / "out.json"
        # Write a valid backup json
        import json

        from vinsynlib import backup as vbackup

        payload = {
            "format": 1,
            "kind": kind,
            "slot": slot,
            "name": name,
            "saved": 123456.0,
            "device_id": device_id,
            "source": source,
            "blocks": vbackup._encode_blocks(blocks),
        }
        with open(p, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        written_paths.append(str(p))
        return str(p)

    monkeypatch.setattr(backup, "save", fake_save)

    args = argparse.Namespace(bank="A", number=None)
    cli._cmd_backup(FakeDevice(), args)
    out = capsys.readouterr().out.strip()
    assert out
    assert len(written_paths) == 1
    # Created a JSON
    import os

    assert os.path.exists(written_paths[0])
    assert written_paths[0].endswith(".json")


def test_cmd_restore_without_allow_write_exits_gate(capsys):
    class FakeDevice:
        pass

    with pytest.raises(SystemExit) as exc:
        cli._cmd_restore(
            FakeDevice(), argparse.Namespace(allow_write=False, path="/x/y.json")
        )
    assert (
        str(exc.value)
        == "error: the write gate is locked; pass --allow-write to restore"
    )


def test_cmd_restore_with_allow_write_writes_blocks_and_backs_up_first(
    tmp_path, capsys, monkeypatch
):
    from x5 import writeflow

    backups_made = []

    def fake_backup_bank(dev, bank_id, directory=None):
        backups_made.append(bank_id)
        return str(tmp_path / f"pre_{bank_id}.json")

    monkeypatch.setattr(writeflow, "backup_bank", fake_backup_bank)

    written = []

    class FakeDevice:
        description = "fake"

        def write_program_record(self, rec, pc):
            written.append(("prog", bytes(rec), pc))

        def write_combination_record(self, rec, pc):
            written.append(("comb", bytes(rec), pc))

    # Create a backup file
    from vinsynlib.backup import Backup

    b = Backup(
        kind="bank",
        slot="A",
        name="Bank A",
        saved=1.0,
        device_id="x",
        source="y",
        blocks={"A:000": bytes([9, 9, 9]), "A:005": bytes([1, 2, 3])},
    )
    p = tmp_path / "b.json"
    import json

    from vinsynlib import backup as vbackup

    payload = {
        "format": 1,
        "kind": b.kind,
        "slot": b.slot,
        "name": b.name,
        "saved": b.saved,
        "device_id": b.device_id,
        "source": b.source,
        "blocks": vbackup._encode_blocks(b.blocks),
    }
    with open(p, "w", encoding="utf-8") as f:
        json.dump(payload, f)

    args = argparse.Namespace(allow_write=True, path=str(p))
    cli._cmd_restore(FakeDevice(), args)
    out = capsys.readouterr().out
    assert "restored 2 block(s)" in out
    assert len(backups_made) == 1  # backed up current bank first
    assert backups_made[0] == "A"
    assert len(written) == 2


def test_cmd_restore_bank_g_refused(tmp_path):
    from vinsynlib.backup import Backup

    class FakeDevice:
        description = "fake"

    b = Backup(
        kind="bank",
        slot="G",
        name="Bank G",
        saved=1.0,
        device_id="x",
        source="y",
        blocks={"G:000": bytes([1, 2, 3])},
    )
    p = tmp_path / "g.json"
    import json

    from vinsynlib import backup as vbackup

    payload = {
        "format": 1,
        "kind": b.kind,
        "slot": b.slot,
        "name": b.name,
        "saved": b.saved,
        "device_id": b.device_id,
        "source": b.source,
        "blocks": vbackup._encode_blocks(b.blocks),
    }
    with open(p, "w", encoding="utf-8") as f:
        json.dump(payload, f)

    args = argparse.Namespace(allow_write=True, path=str(p))
    with pytest.raises(SystemExit) as exc:
        cli._cmd_restore(FakeDevice(), args)
    assert "error:" in str(exc.value)


def test_demo_rename_refused_with_allow_write(capsys):
    class FakeDevice:
        pass

    from x5ded.demo import DemoDevice

    with pytest.raises(SystemExit) as exc:
        cli._cmd_rename(
            DemoDevice(),
            argparse.Namespace(allow_write=True, bank="A", number=0, name="Test"),
        )
    err = capsys.readouterr().err
    msg = str(exc.value)
    assert "error:" in msg or "error:" in err
    assert "traceback" not in msg.lower() and "traceback" not in err.lower()


def test_demo_restore_refused_with_allow_write(tmp_path, capsys):
    from vinsynlib.backup import Backup
    from x5ded.demo import DemoDevice

    b = Backup(
        kind="bank",
        slot="A",
        name="Bank A",
        saved=1.0,
        device_id="x",
        source="y",
        blocks={"A:000": bytes([1, 2, 3])},
    )
    p = tmp_path / "a.json"
    import json

    from vinsynlib import backup as vbackup

    payload = {
        "format": 1,
        "kind": b.kind,
        "slot": b.slot,
        "name": b.name,
        "saved": b.saved,
        "device_id": b.device_id,
        "source": b.source,
        "blocks": vbackup._encode_blocks(b.blocks),
    }
    with open(p, "w", encoding="utf-8") as f:
        json.dump(payload, f)

    with pytest.raises(SystemExit) as exc:
        cli._cmd_restore(
            DemoDevice(), argparse.Namespace(allow_write=True, path=str(p))
        )
    msg = str(exc.value)
    assert "error:" in msg
    assert "traceback" not in msg.lower()


def test_params_prints_known_parameter(tmp_path, capsys, monkeypatch) -> None:
    from x5 import param_change
    from x5.dumps import BulkDump

    # Build a record where param 18 is set to known value
    record = bytearray(dumps.PROGRAM_RECORD)
    # set param 18 (VDF CUTOFF) - offset 34
    param_change.set_value(record, 18, 42)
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

    class FakeDevice:
        description = "fake"

        def read_bank_dump(self, bank_id):
            assert bank_id == "A"
            return bulk

    cli._cmd_params(FakeDevice(), argparse.Namespace(bank="A", number=0, param=18))
    out = capsys.readouterr().out
    assert "VDF CUTOFF" in out
    assert "42" in out


def _combination_dump(record: bytearray):
    from x5.dumps import BulkDump

    records = [bytes(record) for _ in range(100)]
    return BulkDump(
        function=m.Function.ALL_COMBINATION_DUMP,
        bank_id="C",
        leading=0,
        record_size=dumps.COMBINATION_RECORD,
        records=tuple(records),
    )


def test_params_combination_program_uses_display_label(capsys) -> None:
    from x5 import combination_change

    record = bytearray(dumps.COMBINATION_RECORD)
    combination_change.set_value(record, 0, 179)
    bulk = _combination_dump(record)

    class FakeDevice:
        description = "fake"

        def read_bank_dump(self, bank_id):
            assert bank_id == "C"
            return bulk

    cli._cmd_params(FakeDevice(), argparse.Namespace(bank="C", number=0, param=0))
    out = capsys.readouterr().out
    assert "G080" in out
    assert "179" not in out


def test_params_combination_off_program_uses_display_label(capsys) -> None:
    from x5 import combination_change

    record = bytearray(dumps.COMBINATION_RECORD)
    # 255 is outside the writable range; write the raw byte directly.
    record[combination_change.COMBINATION_PARAM_CHANGES[0].offsets[0]] = 255
    bulk = _combination_dump(record)

    class FakeDevice:
        description = "fake"

        def read_bank_dump(self, bank_id):
            assert bank_id == "C"
            return bulk

    cli._cmd_params(FakeDevice(), argparse.Namespace(bank="C", number=0, param=0))
    out = capsys.readouterr().out
    assert "OFF (unverified)" in out


def test_set_without_allow_write_exits_gate_and_writes_nothing(capsys) -> None:
    class FakeDevice:
        description = "fake"
        written = False

        def read_bank_dump(self, bank_id):
            raise AssertionError("should not read")

        def write_program_record(self, rec, pc):
            self.written = True
            raise AssertionError("should not write")

    with pytest.raises(SystemExit) as exc:
        cli._cmd_set(
            FakeDevice(),
            argparse.Namespace(
                allow_write=False, bank="A", number=0, parameter=18, value=10
            ),
        )
    assert (
        str(exc.value)
        == "error: the write gate is locked; pass --allow-write to set a parameter"
    )


def test_set_with_allow_write_changes_byte_backs_up_writes_prints_backup(
    tmp_path, capsys, monkeypatch
) -> None:
    from x5 import backup
    from x5.dumps import BulkDump

    record = bytearray(dumps.PROGRAM_RECORD)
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

    cli._cmd_set(
        FakeDevice(),
        argparse.Namespace(
            allow_write=True, bank="A", number=0, parameter=18, value=55
        ),
    )
    out = capsys.readouterr().out
    assert "set parameter 18 to 55" in out
    assert "backup" in out
    assert len(written) == 1
    rec_written, pc = written[0]
    assert pc == 0  # program change for slot 0
    # param 18 is VDF CUTOFF at offset 34
    assert rec_written[34] == 55


def test_set_bank_g_refused(capsys) -> None:
    class FakeDevice:
        description = "fake"

    with pytest.raises(SystemExit) as exc:
        cli._cmd_set(
            FakeDevice(),
            argparse.Namespace(
                allow_write=True, bank="G", number=0, parameter=0, value=10
            ),
        )
    assert "error:" in str(exc.value)


def test_set_combination_success(tmp_path, capsys, monkeypatch) -> None:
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
    backup_dir.mkdir()
    monkeypatch.setattr(backup, "new_backup_dir", lambda: str(backup_dir))
    monkeypatch.setattr(backup, "DEFAULT_ROOT", str(tmp_path / "backups"))

    cli._cmd_set(
        FakeDevice(),
        argparse.Namespace(allow_write=True, bank="C", number=0, parameter=0, value=12),
    )
    out = capsys.readouterr().out
    assert "set parameter 0 to 12" in out
    assert len(written) == 1
    rec, pc = written[0]
    assert pc == 0
    assert rec[40] == 12


def test_set_out_of_range_value_refused(capsys) -> None:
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

    class FakeDevice:
        description = "fake"

        def read_bank_dump(self, bank_id):
            return bulk

        def write_program_record(self, rec, pc):
            raise AssertionError("should not write")

    with pytest.raises(SystemExit) as exc:
        cli._cmd_set(
            FakeDevice(),
            argparse.Namespace(
                allow_write=True, bank="A", number=0, parameter=18, value=200
            ),
        )
    assert "error:" in str(exc.value)


def test_mode_command_maps_names(capsys) -> None:
    calls = []

    class FakeDevice:
        def switch_mode(self, mode):
            calls.append(mode)

    cli._cmd_mode(FakeDevice(), argparse.Namespace(mode="combi"))
    cli._cmd_mode(FakeDevice(), argparse.Namespace(mode="pro"))
    cli._cmd_mode(FakeDevice(), argparse.Namespace(mode="multi"))
    out = capsys.readouterr().out
    assert calls == [m.Mode.COMBINATION, m.Mode.PROGRAM, m.Mode.MULTI]
    assert "requested pro mode; the unit does not report its mode" in out


def test_mode_unknown_rejected_by_argparse() -> None:
    parser = cli_build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["mode", "prog"])
    assert exc.value.code == 2


def test_multi_lists_parts_and_warning(capsys) -> None:
    from x5 import dumps

    # Build a simple multi dump: 16 parts of 12 bytes each, tail of 16
    parts = []
    for i in range(16):
        part = bytearray(12)
        part[11] = i  # part number
        parts.append(bytes(part))
    tail = bytes([0] * 16)
    multi = dumps.MultiDump(parts=tuple(parts), tail=tail)

    class FakeDevice:
        def multi_setup(self):
            return multi

    args = argparse.Namespace()
    cli._cmd_multi(FakeDevice(), args)
    out = capsys.readouterr().out
    assert "part" in out
    assert "1" in out
    assert "edit buffer only; not stored" in out


def test_set_multi_writes_with_allow_write(capsys) -> None:
    from x5 import dumps

    parts = []
    for i in range(16):
        part = bytearray(12)
        part[11] = i
        parts.append(bytes(part))
    tail = bytes([0] * 16)
    multi = dumps.MultiDump(parts=tuple(parts), tail=tail)
    written = []

    class FakeDevice:
        def multi_setup(self):
            return multi

        def write_multi_exp(self, body):
            written.append(bytes(body))

    args = argparse.Namespace(allow_write=True, part=1, field="level", value=100)
    cli._cmd_set_multi(FakeDevice(), args)
    out = capsys.readouterr().out
    assert len(written) == 1
    assert len(written[0]) == 208
    # level is param 16 + (part-1)=16, offset for part 1 level is 1+12*0 = 1
    assert written[0][1] == 100
    assert "edit buffer only; not stored" in out


def test_set_multi_locked_gate(capsys) -> None:
    class FakeDevice:
        def multi_setup(self):
            raise AssertionError("should not read")

        def write_multi_exp(self, body):
            raise AssertionError("should not write")

    with pytest.raises(SystemExit) as exc:
        cli._cmd_set_multi(
            FakeDevice(),
            argparse.Namespace(allow_write=False, part=1, field="level", value=100),
        )
    assert "error:" in str(exc.value)


def test_set_multi_readonly_or_out_of_range(capsys) -> None:
    # Try setting a field not in allowed choices - argparse should reject
    parser = cli_build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["set-multi", "1", "volume", "100", "--allow-write"])
    assert exc.value.code == 2


def test_fx_a_shows_chorus(tmp_path, capsys, monkeypatch) -> None:
    from x5 import backup, effects
    from x5.dumps import BulkDump

    record = bytearray(dumps.PROGRAM_RECORD)
    # effect1 type 19 at offset 0 of effect block, effect block starts at 135
    offset = effects.block_offset("program")
    # set effect 1 type
    record[offset + 0] = 19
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

    class FakeDevice:
        description = "fake"

        def read_bank_dump(self, bank_id):
            assert bank_id == "A"
            return bulk

    backup_dir = tmp_path / "backupdir"
    backup_dir.mkdir(parents=True)
    monkeypatch.setattr(backup, "new_backup_dir", lambda: str(backup_dir))
    monkeypatch.setattr(backup, "DEFAULT_ROOT", str(tmp_path / "backups"))

    cli._cmd_fx(FakeDevice(), argparse.Namespace(bank="A", number=0))
    out = capsys.readouterr().out
    assert "STEREO CHORUS 1" in out
    assert "MOD DEPTH" in out


def test_set_fx_a_writes_at_correct_offset(tmp_path, capsys, monkeypatch) -> None:
    from x5 import backup, effects
    from x5.dumps import BulkDump

    record = bytearray(dumps.PROGRAM_RECORD)
    offset = effects.block_offset("program")
    record[offset + 0] = 19  # effect 1 type is chorus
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

    cli._cmd_set_fx(
        FakeDevice(),
        argparse.Namespace(
            allow_write=True, bank="A", number=0, effect=1, parameter=0, value=42
        ),
    )
    out = capsys.readouterr().out
    assert "backup" in out
    assert "FX parameter" in out
    assert len(written) == 1
    rec_written, pc = written[0]
    assert pc == 0
    assert rec_written[offset + 9] == 42


def test_set_fx_rejects_effect_three() -> None:
    with pytest.raises(SystemExit) as exc:
        cli._cmd_set_fx(
            object(),
            argparse.Namespace(
                allow_write=True, bank="A", number=0, effect=3, parameter=0, value=1
            ),
        )
    assert "effect must be 1 or 2" in str(exc.value)


def test_fx_c_hall(tmp_path, capsys, monkeypatch) -> None:
    from x5 import backup, effects
    from x5.dumps import BulkDump

    record = bytearray(dumps.COMBINATION_RECORD)
    offset = effects.block_offset("combination")  # 11
    record[offset + 0] = 1  # effect 1 type HALL 1
    records = [bytes(record) for _ in range(100)]
    bulk = BulkDump(
        function=m.Function.ALL_COMBINATION_DUMP,
        bank_id="C",
        leading=0,
        record_size=dumps.COMBINATION_RECORD,
        records=tuple(records),
    )

    class FakeDevice:
        description = "fake"

        def read_bank_dump(self, bank_id):
            assert bank_id == "C"
            return bulk

    backup_dir = tmp_path / "backupdir"
    backup_dir.mkdir(parents=True)
    monkeypatch.setattr(backup, "new_backup_dir", lambda: str(backup_dir))
    monkeypatch.setattr(backup, "DEFAULT_ROOT", str(tmp_path / "backups"))

    cli._cmd_fx(FakeDevice(), argparse.Namespace(bank="C", number=0))
    out = capsys.readouterr().out
    assert "HALL 1" in out
