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

"""Opt-in twice (`--hardware` + `X5DED_HW_WRITE=1`).

Destructive only to A99. Everything restores in `finally`. This test is never
part of `check`/CI. Without `X5DED_HW_WRITE=1` it must skip before touching the
device.
"""

from __future__ import annotations

import os

import pytest

from x5 import dumps, undo, writeflow
from x5 import messages as m

pytestmark = pytest.mark.skipif(
    not os.environ.get("X5DED_HW_WRITE"),
    reason="write tests need X5DED_HW_WRITE=1 (and --hardware)",
)


def test_rename_a99_and_restore(device) -> None:
    """Rename slot A99, verify read-back, restore original bytes in finally."""
    bank = device.read_bank_dump("A")
    original = bank.records[99]
    assert len(original) == dumps.PROGRAM_RECORD

    backup = writeflow.backup_bank(device, "A")
    assert os.path.exists(backup)
    assert backup.startswith(os.path.expanduser("~/temp/x5ded-backups"))

    new = bytearray(original)
    new[: m.NAME_LEN] = bytes(m.encode_name("Write Test"))

    try:
        device.write_program_record(bytes(new), 99)
        bank2 = device.read_bank_dump("A")
        assert bank2.records[99][: m.NAME_LEN] == bytes(m.encode_name("Write Test"))
        # rest of record unchanged except name
        assert bank2.records[99][m.NAME_LEN :] == original[m.NAME_LEN :]
    finally:
        device.write_program_record(original, 99)
        bank3 = device.read_bank_dump("A")
        assert bank3.records[99] == original


def test_rename_then_undo(device) -> None:
    """Rename A99, undo through the family's log, verify the original."""
    bank = device.read_bank_dump("A")
    original = bank.records[99]
    assert len(original) == dumps.PROGRAM_RECORD
    writeflow.backup_bank(device, "A")

    new = bytearray(original)
    new[: m.NAME_LEN] = bytes(m.encode_name("Undo Test"))

    def apply(record: undo.Record) -> bool:
        device.write_program_record(record.payload, 99)
        return True

    log = undo.make_log(apply_hook=apply)
    log.push(undo.Record(label="rename A99", payload=original))

    try:
        device.write_program_record(bytes(new), 99)
        assert device.read_bank_dump("A").records[99][: m.NAME_LEN] == bytes(
            m.encode_name("Undo Test")
        )
        result = log.undo()
        assert "undid 1" in result
        assert device.read_bank_dump("A").records[99] == original
    finally:
        device.write_program_record(original, 99)
        assert device.read_bank_dump("A").records[99] == original
