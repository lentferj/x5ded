# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#

"""``x5cli db-send``: library records to the unit through the existing planner.

Every send reuses ``x5.importing`` for planning and the
backup-then-``write_*_record`` executor for writing, so these tests check
the destinations the fake lands in, the gate, the filter validation and the
append/free-slot arithmetic. No second writer exists.
"""

from __future__ import annotations

import pytest

from x5 import backup, dumps, syxdb
from x5ded import cli


def _record(prefix: str, index: int, size: int) -> bytes:
    return (prefix + f"{index:02d}").encode().ljust(10) + bytes(size - 10)


def _bulk(bank_id: str, prefix: str, size: int, count: int = 100):
    records = tuple(_record(prefix, i, size) for i in range(count))
    from x5 import messages as m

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

    def read_bank_dump(self, bank_id, *, timeout=None):
        self.reads.append(bank_id)
        return self.a if bank_id == "A" else self.c

    def write_program_record(self, record, destination, *, timeout=None):
        self.writes.append((destination, bytes(record)))

    def write_combination_record(self, record, destination, *, timeout=None):
        self.combo_writes.append((destination, bytes(record)))


def _parser(*argv):
    return cli.build_parser().parse_args(list(argv))


def _seed(db: str, records, *, kind: str = "program") -> list[int]:
    with syxdb.SyxLibrary(db) as library:
        ids = [
            library.insert_record(
                rec,
                kind=kind,
                source_kind="syx",
                source_path="fixtures.syx",
                source_slot=index,
                source_label="fixtures",
            )
            for index, rec in enumerate(records)
        ]
    return ids


def _backup(monkeypatch, tmp_path):
    def fake_save(**kwargs):
        path = tmp_path / "backup.json"
        path.write_text("{}", encoding="utf-8")
        return str(path)

    monkeypatch.setattr(backup, "save", fake_save)


def test_explicit_program_lands_in_named_slot(tmp_path, capsys, monkeypatch):
    """A --program ID=DST send writes the stored record to DST via the fence."""
    _backup(monkeypatch, tmp_path)
    db = str(tmp_path / "library.db")
    records = [_record("AlphaPad", 0, dumps.PROGRAM_RECORD)]
    ids = _seed(db, records)
    device = FakeDevice()
    args = _parser(
        "db-send",
        "--db",
        db,
        "--program",
        f"{ids[0]}=5",
        "--allow-write",
        "--yes",
    )
    code = cli._cmd_db_send(device, args)
    out = capsys.readouterr().out
    assert code == 0
    assert [target for target, _record in device.writes] == [5]
    assert device.writes[0][1] == records[0]
    assert "sent 1 record(s)" in out
    assert "A" in device.reads


def test_explicit_combination_lands_in_named_slot(tmp_path, capsys, monkeypatch):
    """A --combination ID=DST send writes the stored record to DST."""
    _backup(monkeypatch, tmp_path)
    db = str(tmp_path / "library.db")
    records = [_record("ComboOne", 0, dumps.COMBINATION_RECORD)]
    ids = _seed(db, records, kind="combination")
    device = FakeDevice()
    args = _parser(
        "db-send",
        "--db",
        db,
        "--combination",
        f"{ids[0]}=7",
        "--allow-write",
        "--yes",
    )
    code = cli._cmd_db_send(device, args)
    out = capsys.readouterr().out
    assert code == 0
    assert [target for target, _record in device.combo_writes] == [7]
    assert device.combo_writes[0][1] == records[0]
    assert "sent 1 record(s)" in out


def test_mixed_kinds_send_to_both_banks(tmp_path, capsys, monkeypatch):
    """Programs and combinations in one invocation each hit their own bank."""
    _backup(monkeypatch, tmp_path)
    db = str(tmp_path / "library.db")
    prog_records = [_record("ProgPad", 0, dumps.PROGRAM_RECORD)]
    combo_records = [_record("ComboPad", 0, dumps.COMBINATION_RECORD)]
    prog_ids = _seed(db, prog_records, kind="program")
    combo_ids = _seed(db, combo_records, kind="combination")
    device = FakeDevice()
    args = _parser(
        "db-send",
        "--db",
        db,
        "--program",
        f"{prog_ids[0]}=3",
        "--combination",
        f"{combo_ids[0]}=4",
        "--allow-write",
        "--yes",
    )
    code = cli._cmd_db_send(device, args)
    assert code == 0
    assert [t for t, _ in device.writes] == [3]
    assert [t for t, _ in device.combo_writes] == [4]


def test_filtered_out_id_is_usage_error(tmp_path):
    """An id excluded by a selection filter raises rather than being skipped."""
    db = str(tmp_path / "library.db")
    records = [
        _record("KeepPad", 0, dumps.PROGRAM_RECORD),
        _record("DropPad", 0, dumps.PROGRAM_RECORD),
    ]
    ids = _seed(db, records)
    # filter down to a search that matches only the first row
    args = _parser(
        "db-send",
        "--db",
        db,
        "--program",
        f"{ids[1]}=5",
        "--search",
        "KeepPad",
        "--allow-write",
        "--yes",
    )
    device = FakeDevice()
    with pytest.raises(ValueError, match="does not match the selection filters"):
        cli._cmd_db_send(device, args)


def test_missing_id_is_named_error(tmp_path):
    """A library id that does not exist raises a named error."""
    db = str(tmp_path / "library.db")
    records = [_record("OnlyPad", 0, dumps.PROGRAM_RECORD)]
    _seed(db, records)
    args = _parser(
        "db-send",
        "--db",
        db,
        "--program",
        "9999=5",
        "--allow-write",
        "--yes",
    )
    device = FakeDevice()
    with pytest.raises(ValueError, match="no library record with id"):
        cli._cmd_db_send(device, args)


def test_kind_mismatch_is_named_error(tmp_path):
    """Using --program for a combination row is a named error."""
    db = str(tmp_path / "library.db")
    records = [_record("ComboPad", 0, dumps.COMBINATION_RECORD)]
    ids = _seed(db, records, kind="combination")
    args = _parser(
        "db-send",
        "--db",
        db,
        "--program",
        f"{ids[0]}=5",
        "--allow-write",
        "--yes",
    )
    device = FakeDevice()
    with pytest.raises(ValueError, match="is a combination, not a program"):
        cli._cmd_db_send(device, args)


def test_refused_without_write_gate(tmp_path, capsys):
    """Without --allow-write --yes nothing is written and the gate is named."""
    db = str(tmp_path / "library.db")
    records = [_record("GatePad", 0, dumps.PROGRAM_RECORD)]
    ids = _seed(db, records)
    device = FakeDevice()
    args = _parser(
        "db-send",
        "--db",
        db,
        "--program",
        f"{ids[0]}=5",
    )
    code = cli._cmd_db_send(device, args)
    out = capsys.readouterr().out
    assert code == 0
    assert device.writes == []
    assert "pass --allow-write and --yes to write" in out


def test_unarmed_append_never_touches_a_device(tmp_path, capsys):
    """--append cannot plan its landing slots without the unit, so the
    unarmed form is refused before any device is built or read."""
    db = str(tmp_path / "library.db")
    _seed(db, [_record("AppendPd", 0, dumps.PROGRAM_RECORD)])
    device = FakeDevice()
    args = _parser("db-send", "--db", db, "--append")
    code = cli._cmd_db_send(device, args)
    out = capsys.readouterr().out
    assert code == 0
    assert device.reads == []
    assert device.writes == []
    assert device.combo_writes == []
    assert "append needs the destination bank" in out


def test_append_fills_trailing_free_slots(tmp_path, capsys, monkeypatch):
    """--append packs the selected rows into the destination's trailing free slots."""
    _backup(monkeypatch, tmp_path)
    db = str(tmp_path / "library.db")
    records = [
        _record("FreePad0", 0, dumps.PROGRAM_RECORD),
        _record("FreePad1", 0, dumps.PROGRAM_RECORD),
    ]
    _seed(db, records)
    # destination: 98 occupied slots then 2 free (init) slots
    dest_records = [_record("Used", i, dumps.PROGRAM_RECORD) for i in range(98)]
    dest_records += [
        b"Init Voice".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10) for _ in range(2)
    ]
    from x5 import messages as m

    device = FakeDevice(a=_bulk("A", "A", dumps.PROGRAM_RECORD))
    device.a = dumps.BulkDump(
        function=m.Function.ALL_PROGRAM_DUMP,
        bank_id="A",
        leading=0,
        record_size=dumps.PROGRAM_RECORD,
        records=tuple(dest_records),
    )
    args = _parser(
        "db-send",
        "--db",
        db,
        "--append",
        "--allow-write",
        "--yes",
    )
    code = cli._cmd_db_send(device, args)
    out = capsys.readouterr().out
    assert code == 0
    assert [target for target, _record in device.writes] == [98, 99]
    assert "sent 2 record(s)" in out


def test_append_honours_cut(tmp_path, capsys, monkeypatch):
    """--cut drops the records that do not fit instead of erroring."""
    _backup(monkeypatch, tmp_path)
    db = str(tmp_path / "library.db")
    records = [_record(f"CutPad{i}", 0, dumps.PROGRAM_RECORD) for i in range(5)]
    _seed(db, records)
    dest_records = [_record("Used", i, dumps.PROGRAM_RECORD) for i in range(98)]
    dest_records += [
        b"Init Voice".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10) for _ in range(2)
    ]
    from x5 import messages as m

    device = FakeDevice(a=_bulk("A", "A", dumps.PROGRAM_RECORD))
    device.a = dumps.BulkDump(
        function=m.Function.ALL_PROGRAM_DUMP,
        bank_id="A",
        leading=0,
        record_size=dumps.PROGRAM_RECORD,
        records=tuple(dest_records),
    )
    args = _parser(
        "db-send",
        "--db",
        db,
        "--append",
        "--cut",
        "--allow-write",
        "--yes",
    )
    code = cli._cmd_db_send(device, args)
    capsys.readouterr()
    assert code == 0
    assert [target for target, _record in device.writes] == [98, 99]


def test_append_without_cut_errors_when_not_enough_slots(tmp_path, capsys):
    """Without --cut, too few free slots raise a named error."""
    db = str(tmp_path / "library.db")
    records = [_record(f"NeedPad{i}", 0, dumps.PROGRAM_RECORD) for i in range(5)]
    _seed(db, records)
    dest_records = [_record("Used", i, dumps.PROGRAM_RECORD) for i in range(100)]
    from x5 import messages as m

    device = FakeDevice(a=_bulk("A", "A", dumps.PROGRAM_RECORD))
    device.a = dumps.BulkDump(
        function=m.Function.ALL_PROGRAM_DUMP,
        bank_id="A",
        leading=0,
        record_size=dumps.PROGRAM_RECORD,
        records=tuple(dest_records),
    )
    args = _parser(
        "db-send",
        "--db",
        db,
        "--append",
        "--allow-write",
        "--yes",
    )
    with pytest.raises(ValueError, match="not enough free slots"):
        cli._cmd_db_send(device, args)


def test_dry_run_prints_plan_without_device(tmp_path, capsys):
    """--dry-run plans and prints without opening a device."""
    db = str(tmp_path / "library.db")
    records = [_record("DryPad", 0, dumps.PROGRAM_RECORD)]
    ids = _seed(db, records)
    args = _parser(
        "db-send",
        "--db",
        db,
        "--program",
        f"{ids[0]}=5",
        "--dry-run",
    )
    code = cli._cmd_db_send(None, args)
    out = capsys.readouterr().out
    assert code == 0
    assert "dry run" in out or "step" in out or "1 step" in out
    assert "program 05" in out or "05" in out


def test_append_dry_run_with_device_shows_enriched_info(tmp_path, capsys):
    """Append dry-run with a device enriches overwrites and combination warnings.

    The plan is read-only: the device is read to locate free slots and to
    name the overwritten destinations, but nothing is written.
    """
    from x5 import combination_change
    from x5 import messages as m

    db = str(tmp_path / "library.db")
    records = [_record("FreePad0", 0, dumps.PROGRAM_RECORD)]
    _seed(db, records)

    dest_records = [_record("Used", i, dumps.PROGRAM_RECORD) for i in range(99)]
    dest_records.append(b"Init Voice".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10))
    a_dump = dumps.BulkDump(
        function=m.Function.ALL_PROGRAM_DUMP,
        bank_id="A",
        leading=0,
        record_size=dumps.PROGRAM_RECORD,
        records=tuple(dest_records),
    )

    combo = bytearray(dumps.COMBINATION_RECORD)
    combo[:10] = b"Uses A99  "
    for timbre in range(8):
        combination_change.set_value(combo, timbre, 200)
    combination_change.set_value(combo, 0, 99)
    c_dump = dumps.BulkDump(
        function=m.Function.ALL_COMBINATION_DUMP,
        bank_id="C",
        leading=0,
        record_size=dumps.COMBINATION_RECORD,
        records=tuple([bytes(combo)] + [bytes(dumps.COMBINATION_RECORD)] * 99),
    )
    device = FakeDevice(a=a_dump, c=c_dump)

    args = _parser("db-send", "--db", db, "--append", "--dry-run")
    code = cli._cmd_db_send(device, args)
    out = capsys.readouterr().out

    assert code == 0
    assert device.writes == []
    assert device.combo_writes == []
    assert "program 99 <-" in out
    assert "overwrite A99 (Init Voice)" in out
    assert "A99 is used by" in out
    assert "Uses A99" in out


def test_backup_taken_before_first_write(tmp_path, capsys, monkeypatch):
    """The destination bank is backed up before any write is issued."""
    _backup(monkeypatch, tmp_path)
    db = str(tmp_path / "library.db")
    records = [_record("BackPad", 0, dumps.PROGRAM_RECORD)]
    ids = _seed(db, records)
    device = FakeDevice()
    calls = {"n": 0}

    # simpler: wrap via monkeypatch on backup.save already; instead track writes
    write_calls = {"n": 0}
    original_write = device.write_program_record

    def wrapped(record, destination, *, timeout=None):
        assert calls["n"] >= 1, "backup not taken before write"
        write_calls["n"] += 1
        return original_write(record, destination, timeout=timeout)

    device.write_program_record = wrapped

    # make backup.save count
    def fake_save(**kwargs):
        calls["n"] += 1
        p = tmp_path / "backup.json"
        p.write_text("{}", encoding="utf-8")
        return str(p)

    monkeypatch.setattr(backup, "save", fake_save)

    args = _parser(
        "db-send",
        "--db",
        db,
        "--program",
        f"{ids[0]}=5",
        "--allow-write",
        "--yes",
    )
    code = cli._cmd_db_send(device, args)
    assert code == 0
    assert calls["n"] >= 1
    assert write_calls["n"] == 1


def test_offline_classification_main(tmp_path, capsys):
    """main() treats a gated db-send as needing a device and a dry run as offline."""
    db = str(tmp_path / "library.db")
    records = [_record("OffPad", 0, dumps.PROGRAM_RECORD)]
    ids = _seed(db, records)
    # dry run: no device built, exits 0
    code = None
    try:
        code = cli.main(
            ["db-send", "--db", db, "--program", f"{ids[0]}=5", "--dry-run"]
        )
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    out = capsys.readouterr().out
    assert code == 0
    assert "pass --allow-write" not in out
