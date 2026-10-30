# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Tests for the unconditional backup-before-write step.

Fake devices only; no write frame is sent and no MIDI port is opened.
"""

from unittest.mock import patch

import pytest

from x5 import banks, dumps
from x5 import messages as m


class FakeDevice:
    """A fake bridge that returns a BulkDump of invented records."""

    def __init__(self, bank_id: str):
        self.description = "fake"
        self.bank_id = bank_id
        self.calls: list[str] = []
        if bank_id == "A":
            self.record_size = dumps.PROGRAM_RECORD
            self.function = m.Function.ALL_PROGRAM_DUMP
            self.records = tuple(
                bytes([i % 256] + [0] * (self.record_size - 1))
                for i in range(banks.bank("A").count)
            )
        elif bank_id == "C":
            self.record_size = dumps.COMBINATION_RECORD
            self.function = m.Function.ALL_COMBINATION_DUMP
            self.records = tuple(
                bytes([(i + 100) % 256] + [0] * (self.record_size - 1))
                for i in range(banks.bank("C").count)
            )
        else:
            self.record_size = 0
            self.function = 0
            self.records = ()

    def read_bank_dump(self, bank_id: str, *, timeout=None):
        self.calls.append(bank_id)
        if bank_id != self.bank_id:
            raise LookupError(f"no bank {bank_id!r}")
        return dumps.BulkDump(
            function=self.function,
            bank_id=bank_id,
            leading=0,
            record_size=self.record_size,
            records=self.records,
        )


class TestBackupBank:
    def test_bank_g_is_refused_before_any_read(self):
        from x5.writeflow import backup_bank

        device = FakeDevice("G")
        with pytest.raises(LookupError, match="cannot be dumped"):
            backup_bank(device, "G")
        assert device.calls == []

    def test_backup_bank_a(self, tmp_path):
        from x5.writeflow import backup_bank

        device = FakeDevice("A")
        saved = {}

        def mock_save(**kwargs):
            saved.update(kwargs)
            return str(tmp_path / "backup.json")

        with patch("x5.writeflow.backup.save", mock_save):
            backup_bank(device, "A", directory=str(tmp_path))

        assert saved["kind"] == "bank"
        assert saved["slot"] == "A"
        assert saved["name"] == "Bank A"
        assert saved["device_id"] == "fake"
        assert saved["source"] == "x5ded"
        assert saved["directory"] == str(tmp_path)
        blocks = saved["blocks"]
        assert len(blocks) == 100
        assert blocks["A:000"][0] == 0
        assert blocks["A:099"][0] == 99

    def test_backup_bank_c(self, tmp_path):
        from x5.writeflow import backup_bank

        device = FakeDevice("C")
        saved = {}

        def mock_save(**kwargs):
            saved.update(kwargs)
            return str(tmp_path / "backup.json")

        with patch("x5.writeflow.backup.save", mock_save):
            backup_bank(device, "C", directory=str(tmp_path))

        assert saved["slot"] == "C"
        assert len(saved["blocks"]) == 100
        assert saved["blocks"]["C:012"][0] == 112

    def test_failing_save_aborts(self):
        from x5.writeflow import backup_bank

        device = FakeDevice("A")

        def mock_save(**kwargs):
            raise RuntimeError("Simulated save failure")

        with (
            patch("x5.writeflow.backup.save", mock_save),
            pytest.raises(RuntimeError, match="Simulated save failure"),
        ):
            backup_bank(device, "A")


class TestBackupSlot:
    def test_bank_g_is_refused_before_any_read(self):
        from x5.writeflow import backup_slot

        device = FakeDevice("G")
        with pytest.raises(LookupError, match="cannot be dumped"):
            backup_slot(device, "G", 5)
        assert device.calls == []

    def test_backup_slot_a(self, tmp_path):
        from x5.writeflow import backup_slot

        device = FakeDevice("A")
        saved = {}

        def mock_save(**kwargs):
            saved.update(kwargs)
            return str(tmp_path / "backup.json")

        with patch("x5.writeflow.backup.save", mock_save):
            backup_slot(device, "A", 5, directory=str(tmp_path))

        assert saved["kind"] == "program"
        assert saved["slot"] == "A:005"
        assert saved["name"] == "Bank A A05"
        assert saved["blocks"] == {"A:005": device.records[5]}

    def test_backup_slot_c(self, tmp_path):
        from x5.writeflow import backup_slot

        device = FakeDevice("C")
        saved = {}

        def mock_save(**kwargs):
            saved.update(kwargs)
            return str(tmp_path / "backup.json")

        with patch("x5.writeflow.backup.save", mock_save):
            backup_slot(device, "C", 12, directory=str(tmp_path))

        assert saved["kind"] == "combination"
        assert saved["slot"] == "C:012"
        assert saved["name"] == "Bank C C12"
        assert saved["blocks"] == {"C:012": device.records[12]}

    def test_invalid_bank_id(self):
        from x5.writeflow import backup_slot

        device = FakeDevice("A")
        with pytest.raises(LookupError):
            backup_slot(device, "X", 5)

    def test_failing_save_aborts(self):
        from x5.writeflow import backup_slot

        device = FakeDevice("A")

        def mock_save(**kwargs):
            raise RuntimeError("Simulated save failure")

        with (
            patch("x5.writeflow.backup.save", mock_save),
            pytest.raises(RuntimeError, match="Simulated save failure"),
        ):
            backup_slot(device, "A", 5)
