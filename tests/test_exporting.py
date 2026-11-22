# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

from __future__ import annotations

import pytest

from x5 import dumps, exporting, sysex
from x5 import messages as m
from x5.favorites import Favorites


def _prog_record(name: str) -> bytes:
    return name.encode().ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)


def _combo_record(name: str) -> bytes:
    return name.encode().ljust(10) + bytes(dumps.COMBINATION_RECORD - 10)


def _bulk(kind: str, names: list[str]) -> dumps.BulkDump:
    if kind == "program":
        size = dumps.PROGRAM_RECORD
        func = m.Function.ALL_PROGRAM_DUMP
        bank_id = "A"
        records = tuple(_prog_record(n) for n in names)
    else:
        size = dumps.COMBINATION_RECORD
        func = m.Function.ALL_COMBINATION_DUMP
        bank_id = "C"
        records = tuple(_combo_record(n) for n in names)
    assert len(records) == 100
    return dumps.BulkDump(
        function=func,
        bank_id=bank_id,
        leading=0,
        record_size=size,
        records=records,
    )


class FakeDevice:
    def __init__(self, a_names=None, c_names=None, fail_bank=None):
        a_names = a_names or [f"A{i:02d}" for i in range(100)]
        c_names = c_names or [f"C{i:02d}" for i in range(100)]
        self.a = _bulk("program", a_names)
        self.c = _bulk("combination", c_names)
        self.fail_bank = fail_bank
        self.reads: list[str] = []

    def read_bank_dump(self, bank_id):
        self.reads.append(bank_id)
        if self.fail_bank == bank_id:
            raise RuntimeError(f"boom {bank_id}")
        if bank_id == "A":
            return self.a
        if bank_id == "C":
            return self.c
        raise LookupError(bank_id)


def test_export_selected_order_and_record_count(tmp_path):
    device = FakeDevice()
    out = tmp_path / "sel.syx"
    calls = []
    result = exporting.export_selected(
        device,
        [("C", 5), ("A", 0), ("C", 99)],
        str(out),
        on_read=lambda *a: calls.append(a),
    )
    assert result.count == 3
    assert result.path == str(out)
    assert result.byte_count == out.stat().st_size
    assert device.reads == ["C", "A"]

    msgs = sysex.split_messages(out.read_bytes())
    assert len(msgs) == 3
    names_in_file_order: list[str] = []
    for msg in msgs:
        packet = m.parse(msg)
        assert packet is not None
        data = m.unpack7(packet.payload)
        names_in_file_order.append(dumps.program_name(data).strip())
    assert names_in_file_order == ["C05", "A00", "C99"]
    lib = sysex.read_library(str(out))
    assert [r.slot for b in lib.banks for r in b.records] == [None, None, None]
    assert calls == [
        ("C", 5, "C05", 1, 3),
        ("A", 0, "A00", 2, 3),
        ("C", 99, "C99", 3, 3),
    ]


def test_export_bank_full_frame(tmp_path):
    device = FakeDevice()
    out = tmp_path / "bank.syx"
    result = exporting.export_bank(device, "A", str(out))
    assert result.count == 100
    raw = out.read_bytes()
    assert raw[:1] == b"\xf0"
    assert raw[-1:] == b"\xf7"
    lib = sysex.read_library(str(out))
    assert len(lib.banks) == 1
    bank = lib.banks[0]
    assert bank.kind == "program"
    assert len(bank.records) == 100
    assert [r.slot for r in bank.records] == list(range(100))
    # full bank frame is 0x4C
    packet = m.parse(raw)
    assert packet is not None
    assert packet.function == m.Function.ALL_PROGRAM_DUMP


def test_export_favourites_sorting_and_g_skipped(tmp_path):
    device = FakeDevice()
    db_path = tmp_path / "fav.db"
    with Favorites(str(db_path)) as favs:
        favs.add("C", 7, name="c7")
        favs.add("A", 3, name="a3")
        favs.add("A", 1, name="a1")
        favs.add("G", 5, name="g5")
    out = tmp_path / "favs.syx"
    with Favorites(str(db_path)) as favs:
        result = exporting.export_favourites(device, favs, str(out))
    assert result.count == 3
    lib = sysex.read_library(str(out))
    names = []
    for bank in lib.banks:
        for r in bank.records:
            names.append(dumps.program_name(r.record).strip())
    assert names == ["A01", "A03", "C07"]


def test_export_favourites_none_raises(tmp_path):
    device = FakeDevice()
    db_path = tmp_path / "fav.db"
    with Favorites(str(db_path)) as favs:
        favs.add("G", 1, name="g1")
    out = tmp_path / "favs.syx"
    with (
        Favorites(str(db_path)) as favs,
        pytest.raises(ValueError, match="no active favourites"),
    ):
        exporting.export_favourites(device, favs, str(out))
    assert not out.exists()


def test_read_failure_leaves_no_file(tmp_path):
    device = FakeDevice(fail_bank="C")
    out = tmp_path / "sel.syx"
    with pytest.raises(RuntimeError, match="boom C"):
        exporting.export_selected(device, [("A", 0), ("C", 1)], str(out))
    assert not out.exists()


def test_overwrite_refusal(tmp_path):
    device = FakeDevice()
    out = tmp_path / "out.syx"
    exporting.export_selected(device, [("A", 0)], str(out))
    with pytest.raises((FileExistsError, ValueError)):
        exporting.export_selected(device, [("A", 1)], str(out))
    lib = sysex.read_library(str(out))
    assert [dumps.program_name(r.record).strip() for r in lib.banks[0].records] == [
        "A00"
    ]


def test_overwrite_allowed(tmp_path):
    device = FakeDevice()
    out = tmp_path / "out.syx"
    exporting.export_selected(device, [("A", 0)], str(out))
    exporting.export_selected(device, [("A", 1)], str(out), overwrite=True)
    lib = sysex.read_library(str(out))
    assert [dumps.program_name(r.record).strip() for r in lib.banks[0].records] == [
        "A01"
    ]


def test_bank_g_refusal(tmp_path):
    device = FakeDevice()
    out = tmp_path / "g.syx"
    with pytest.raises(ValueError, match="Bank G"):
        exporting.export_bank(device, "G", str(out))
    with pytest.raises(ValueError, match="Bank G"):
        exporting.export_selected(device, [("G", 0)], str(out))
    assert not out.exists()


def test_invalid_target_refused_before_read(tmp_path):
    device = FakeDevice()
    out = tmp_path / "bad.syx"
    with pytest.raises(ValueError):
        exporting.export_selected(device, [("A", 100)], str(out))
    assert device.reads == []
    assert not out.exists()


def test_empty_targets_refused(tmp_path):
    device = FakeDevice()
    out = tmp_path / "bad.syx"
    with pytest.raises(ValueError, match="no targets"):
        exporting.export_selected(device, [], str(out))
    assert not out.exists()
