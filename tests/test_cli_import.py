from __future__ import annotations

import pytest

from x5 import backup, combination_change, dumps, sysex
from x5 import messages as m
from x5ded import cli


def _record(prefix: str, index: int, size: int) -> bytes:
    return (prefix + f"{index:02d}").encode().ljust(10) + bytes(size - 10)


def _bulk(bank_id: str, prefix: str, size: int, count: int = 100):
    records = tuple(_record(prefix, i, size) for i in range(count))
    function = (
        m.Function.ALL_PROGRAM_DUMP
        if bank_id == "A"
        else m.Function.ALL_COMBINATION_DUMP
    )
    return dumps.BulkDump(
        function=function,
        bank_id=bank_id,
        leading=0,
        record_size=size,
        records=records,
    )


class FakeDevice:
    def __init__(self, *, a=None, c=None):
        self.a = a or _bulk("A", "A", dumps.PROGRAM_RECORD)
        self.c = c or _bulk("C", "C", dumps.COMBINATION_RECORD)
        self.reads = []
        self.writes = []
        self.combo_writes = []
        self.multi_exp_writes = []
        self.multi_setup_writes = []

    def read_bank_dump(self, bank_id, *, timeout=None):
        self.reads.append(bank_id)
        return self.a if bank_id == "A" else self.c

    def write_program_record(self, record, destination, *, timeout=None):
        self.writes.append((destination, bytes(record)))

    def write_combination_record(self, record, destination, *, timeout=None):
        self.combo_writes.append((destination, bytes(record)))

    def write_multi_exp(self, body, *, timeout=None):
        self.multi_exp_writes.append(bytes(body))

    def write_multi_setup(self, payload, *, timeout=None):
        self.multi_setup_writes.append(bytes(payload))
        raise AssertionError("write_multi_setup must not be called")

    def multi_setup(self, *, timeout=None):
        parts = tuple(bytes(dumps.MULTI_RECORD) for _ in range(16))
        return dumps.MultiDump(parts=parts, tail=bytes(dumps.MULTI_TAIL))

    def multi_setup_data(self, *, timeout=None):
        return bytes(35)

    def global_settings(self, *, timeout=None):
        return bytes(33)


def _parser(*argv):
    return cli.build_parser().parse_args(list(argv))


def _source(tmp_path, *, combos=False, count=3, extra=()):
    path = tmp_path / "source.syx"
    frames = []
    if combos:
        recs = [_record("C", i, dumps.COMBINATION_RECORD) for i in range(count)]
        frames.append(sysex.bank_frame("combination", recs))
    else:
        recs = [_record("P", i, dumps.PROGRAM_RECORD) for i in range(count)]
        frames.append(sysex.bank_frame("program", recs))
    frames.extend(extra)
    sysex.write_frames(str(path), frames)
    return str(path)


def _backup(monkeypatch, tmp_path):
    def fake_save(**kwargs):
        path = tmp_path / "backup.json"
        path.write_text("{}", encoding="utf-8")
        return str(path)

    monkeypatch.setattr(backup, "save", fake_save)


def test_parse_selected():
    args = _parser("import", "f.syx", "--selected", "A:0=5", "--dry-run")
    assert args.selected == ["A:0=5"]


def test_list_and_dry_run_need_no_device(tmp_path, capsys):
    path = _source(tmp_path)
    args = _parser("import", path, "--list")
    cli._cmd_import(None, args)
    out = capsys.readouterr().out
    assert "bank 0" in out
    assert "3 program" in out

    args = _parser("import", path, "--bank-index", "0", "--dry-run")
    cli._cmd_import(None, args)
    out = capsys.readouterr().out
    assert "3 step(s)" in out
    assert "program 00" in out


def test_dry_run_shows_overwrite_targets(tmp_path, capsys):
    device = FakeDevice()
    path = _source(tmp_path)
    args = _parser("import", path, "--bank-index", "0", "--dry-run")
    cli._cmd_import(device, args)
    out = capsys.readouterr().out
    assert "3 step(s)" in out
    assert "overwrite A00 (A00)" in out
    assert "program 00" in out


def test_whole_bank_import_writes_and_backs_up(tmp_path, capsys, monkeypatch):
    _backup(monkeypatch, tmp_path)
    device = FakeDevice()
    path = _source(tmp_path)
    args = _parser("import", path, "--bank-index", "0", "--allow-write", "--yes")
    cli._cmd_import(device, args)
    out = capsys.readouterr().out
    assert "imported 3 record(s)" in out
    assert [target for target, _record in device.writes] == [0, 1, 2]
    assert "A" in device.reads


def test_selected_import_maps_to_target(tmp_path, capsys, monkeypatch):
    _backup(monkeypatch, tmp_path)
    device = FakeDevice()
    path = _source(tmp_path)
    args = _parser(
        "import",
        path,
        "--selected",
        "A:2=5",
        "--allow-write",
        "--yes",
    )
    cli._cmd_import(device, args)
    assert device.writes == [(5, _record("P", 2, dumps.PROGRAM_RECORD))]
    assert "imported 1 record(s)" in capsys.readouterr().out


def test_append_uses_trailing_free_slots(tmp_path, capsys, monkeypatch):
    _backup(monkeypatch, tmp_path)
    records = [_record("Used", i, dumps.PROGRAM_RECORD) for i in range(98)]
    records.extend(
        [b"Init Voice".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10) for _ in range(2)]
    )
    device = FakeDevice(a=_bulk("A", "A", dumps.PROGRAM_RECORD))
    device.a = dumps.BulkDump(
        function=m.Function.ALL_PROGRAM_DUMP,
        bank_id="A",
        leading=0,
        record_size=dumps.PROGRAM_RECORD,
        records=tuple(records),
    )
    path = _source(tmp_path, count=2)
    args = _parser("import", path, "--append", "--allow-write", "--yes")
    cli._cmd_import(device, args)
    assert [target for target, _record in device.writes] == [98, 99]
    assert "imported 2 record(s)" in capsys.readouterr().out


def test_append_without_gate_does_not_read_device(tmp_path, capsys):
    device = FakeDevice()
    path = _source(tmp_path, count=2)
    args = _parser("import", path, "--append")
    cli._cmd_import(device, args)
    assert device.reads == []
    assert "pass --allow-write and --yes" in capsys.readouterr().out


def test_restore_full_writes_banks_and_loads_multi(tmp_path, capsys, monkeypatch):
    _backup(monkeypatch, tmp_path)
    path = tmp_path / "full.syx"
    sysex.write_frames(
        str(path),
        [
            sysex.bank_frame("program", [_record("P", 0, dumps.PROGRAM_RECORD)]),
            sysex.bank_frame(
                "combination", [_record("C", 0, dumps.COMBINATION_RECORD)]
            ),
            sysex.multi_exp_frame(bytes(208)),
            sysex.multi_setup_frame(bytes(35)),
        ],
    )
    device = FakeDevice()
    args = _parser("restore-full", str(path), "--allow-write", "--yes")
    cli._cmd_restore_full(device, args)
    assert device.writes[0][0] == 0
    assert device.combo_writes[0][0] == 0
    assert device.multi_exp_writes == [bytes(208)]
    assert device.multi_setup_writes == []
    assert "restored 2 record(s)" in capsys.readouterr().out


def test_import_refuses_without_both_flags(tmp_path, capsys):
    device = FakeDevice()
    path = _source(tmp_path)
    args = _parser("import", path, "--bank-index", "0", "--allow-write")
    cli._cmd_import(device, args)
    assert device.writes == []
    assert "pass --allow-write and --yes" in capsys.readouterr().out


def test_selected_syntax_and_ranges(tmp_path):
    path = _source(tmp_path)
    with pytest.raises(ValueError, match="bad --selected"):
        cli._cmd_import(
            FakeDevice(),
            _parser(
                "import",
                path,
                "--selected",
                "bad",
                "--allow-write",
                "--yes",
            ),
        )
    with pytest.raises(ValueError, match="out of range"):
        cli._cmd_import(
            FakeDevice(),
            _parser(
                "import",
                path,
                "--selected",
                "A:0=100",
                "--allow-write",
                "--yes",
            ),
        )


def test_backup_full_cli(tmp_path, capsys):
    device = FakeDevice()
    path = tmp_path / "full.syx"
    args = _parser("backup-full", "--file", str(path))
    cli._cmd_backup_full(device, args)
    out = capsys.readouterr().out
    assert "100 programs, 100 combinations" in out
    lib = sysex.read_library(str(path))
    assert [len(b.records) for b in lib.banks] == [100, 100]
    assert lib.multi_exp == bytes(208)
    assert lib.multi_setup == bytes(35)
    assert lib.global_payload == bytes(33)


def test_import_missing_file_exits_cleanly():
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["import", "/no/such/file.syx", "--list"])
    assert "error:" in str(exc_info.value)


def test_import_warns_when_a_program_is_used_by_a_combination(
    tmp_path, capsys, monkeypatch
):
    _backup(monkeypatch, tmp_path)
    combos = [bytearray(dumps.COMBINATION_RECORD) for _ in range(100)]
    combos[0][:10] = b"UsesA00   "
    for timbre in range(8):
        combination_change.set_value(combos[0], timbre, 200)
    combination_change.set_value(combos[0], 0, 0)
    c_dump = dumps.BulkDump(
        function=m.Function.ALL_COMBINATION_DUMP,
        bank_id="C",
        leading=0,
        record_size=dumps.COMBINATION_RECORD,
        records=tuple(bytes(r) for r in combos),
    )
    device = FakeDevice(c=c_dump)
    path = _source(tmp_path)
    args = _parser("import", path, "--bank-index", "0", "--allow-write", "--yes")
    cli._cmd_import(device, args)
    out = capsys.readouterr().out
    assert "warning: Bank A programs are used by combinations" in out
    assert 'A00 is used by C00 "UsesA00" timbre 1' in out


def _a_bank(records):
    return dumps.BulkDump(
        function=m.Function.ALL_PROGRAM_DUMP,
        bank_id="A",
        leading=0,
        record_size=dumps.PROGRAM_RECORD,
        records=tuple(records),
    )


def test_init_bank_cli_uses_bank_a_template(tmp_path, capsys, monkeypatch):
    _backup(monkeypatch, tmp_path)
    records = [_record("A", i, dumps.PROGRAM_RECORD) for i in range(99)]
    records.insert(0, b"Init Voice" + bytes(dumps.PROGRAM_RECORD - 10))
    device = FakeDevice(a=_a_bank(records))
    args = _parser("init-bank", "--allow-write", "--yes")
    cli._cmd_init_bank(device, args)
    out = capsys.readouterr().out
    assert "initialised 100 Bank A programs" in out
    assert len(device.writes) == 100
    assert all(
        bytes(record)[:10].rstrip() == b"Init Voice" for _pc, record in device.writes
    )


def test_init_bank_cli_uses_template_file(tmp_path, capsys, monkeypatch):
    _backup(monkeypatch, tmp_path)
    source = tmp_path / "with-init.syx"
    sysex.write_frames(
        str(source),
        [
            sysex.bank_frame(
                "program",
                [b"Init Voice" + bytes(dumps.PROGRAM_RECORD - 10)],
            )
        ],
    )
    device = FakeDevice()
    args = _parser(
        "init-bank", "--template-file", str(source), "--allow-write", "--yes"
    )
    cli._cmd_init_bank(device, args)
    assert len(device.writes) == 100
    assert "initialised 100 Bank A programs" in capsys.readouterr().out


def test_init_combination_bank_cli(tmp_path, capsys, monkeypatch):
    _backup(monkeypatch, tmp_path)
    records = [bytearray(dumps.COMBINATION_RECORD) for _ in range(100)]
    records[0][:10] = b"Init Combi"
    records[0][40] = 12
    c_dump = dumps.BulkDump(
        function=m.Function.ALL_COMBINATION_DUMP,
        bank_id="C",
        leading=0,
        record_size=dumps.COMBINATION_RECORD,
        records=tuple(bytes(r) for r in records),
    )
    device = FakeDevice(c=c_dump)
    args = _parser("init-bank", "--bank", "C", "--allow-write", "--yes")
    cli._cmd_init_bank(device, args)
    out = capsys.readouterr().out
    assert "initialised 100 Combination bank combinations" in out
    assert len(device.combo_writes) == 100
    assert all(
        record[:10].rstrip() == b"Init Combi" for _pc, record in device.combo_writes
    )
    assert all(record[40] == 12 for _pc, record in device.combo_writes)


def test_import_combination_with_referenced_programs_to_free_slots(
    tmp_path, capsys, monkeypatch
):
    _backup(monkeypatch, tmp_path)
    programs = [
        b"SourceA0".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10),
        b"SourceA1".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10),
        b"SourceA2".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10),
    ]
    combo = bytearray(dumps.COMBINATION_RECORD)
    combo[:10] = b"UsesA0A2".ljust(10)
    for timbre in range(8):
        combination_change.set_value(combo, timbre, 200)
    combination_change.set_value(combo, 0, 0)
    combination_change.set_value(combo, 2, 2)
    source = tmp_path / "with-programs.syx"
    sysex.write_frames(
        str(source),
        [
            sysex.bank_frame("program", programs),
            sysex.bank_frame("combination", [bytes(combo)]),
        ],
    )
    dest = [_record("Used", i, dumps.PROGRAM_RECORD) for i in range(98)] + [
        b"Init Voice".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10) for _ in range(2)
    ]
    device = FakeDevice(a=_a_bank(dest))
    args = _parser(
        "import",
        str(source),
        "--selected",
        "C:0=99",
        "--programs",
        "free",
        "--allow-write",
        "--yes",
    )
    cli._cmd_import(device, args)
    assert [target for target, _record in device.writes] == [98, 99]
    written = dict(device.combo_writes)[99]
    assert combination_change.get_value(written, 0) == 98
    assert combination_change.get_value(written, 2) == 99
    assert "imported 3 record(s)" in capsys.readouterr().out


def test_import_combination_with_programs_keep_slots(tmp_path, capsys, monkeypatch):
    _backup(monkeypatch, tmp_path)
    programs = [
        b"SourceA0".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10),
        b"SourceA1".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10),
    ]
    combo = bytearray(dumps.COMBINATION_RECORD)
    combo[:10] = b"UsesA0".ljust(10)
    for timbre in range(8):
        combination_change.set_value(combo, timbre, 200)
    combination_change.set_value(combo, 0, 0)
    source = tmp_path / "keep-programs.syx"
    sysex.write_frames(
        str(source),
        [
            sysex.bank_frame("program", programs),
            sysex.bank_frame("combination", [bytes(combo)]),
        ],
    )
    device = FakeDevice()
    args = _parser(
        "import",
        str(source),
        "--selected",
        "C:0=4",
        "--programs",
        "keep",
        "--allow-write",
        "--yes",
    )
    cli._cmd_import(device, args)
    assert [target for target, _record in device.writes] == [0]
    assert combination_change.get_value(dict(device.combo_writes)[4], 0) == 0
