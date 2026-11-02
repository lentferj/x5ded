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


def test_parameter_store_and_restore(device) -> None:
    """Set one verified byte parameter on A99, verify, restore."""
    from x5 import param_change

    original = device.read_bank_dump("A").records[99]
    current = param_change.get_value(original, 18)
    assert current is not None
    new_value = 42 if current != 42 else 41
    new = bytearray(original)
    param_change.set_value(new, 18, new_value)
    writeflow.backup_bank(device, "A")

    try:
        device.write_program_record(bytes(new), 99)
        after = device.read_bank_dump("A").records[99]
        assert param_change.get_value(after, 18) == new_value
        assert after[34] == new_value
        assert after[:34] == original[:34]
        assert after[35:] == original[35:]
    finally:
        device.write_program_record(original, 99)
        assert device.read_bank_dump("A").records[99] == original


def test_bitfield_store_and_restore(device) -> None:
    """Set the ASSIGN bit on A99 without touching HOLD, then restore."""
    from x5 import param_change

    original = device.read_bank_dump("A").records[99]
    new = bytearray(original)
    param_change.set_value(new, 1, 1)  # ASSIGN bit0
    assert param_change.get_value(new, 2) == param_change.get_value(original, 2)
    writeflow.backup_bank(device, "A")

    try:
        device.write_program_record(bytes(new), 99)
        after = device.read_bank_dump("A").records[99]
        assert param_change.get_value(after, 1) == 1
        assert param_change.get_value(after, 2) == param_change.get_value(original, 2)
    finally:
        device.write_program_record(original, 99)
        assert device.read_bank_dump("A").records[99] == original


def test_program_fx_parameter_and_restore(device) -> None:
    """Edit one verified program FX row on A99, verify, restore."""
    from x5 import effects

    original = device.read_bank_dump("A").records[99]
    offset = effects.block_offset("program")
    block = effects.EffectBlock(bytearray(original[offset : offset + 29]))
    rows = block.params(1)
    if not rows:
        pytest.skip("A99 uses an effect type without verified rows")
    row = rows[0]
    current = block.get_param(1, row.index)
    value = row.maximum if current != row.maximum else row.minimum
    new = bytearray(original)
    block.set_param(1, row.index, value)
    new[offset : offset + 29] = bytes(block.raw)
    writeflow.backup_bank(device, "A")
    try:
        device.write_program_record(bytes(new), 99)
        after = device.read_bank_dump("A").records[99]
        after_block = effects.EffectBlock(bytearray(after[offset : offset + 29]))
        assert after_block.get_param(1, row.index) == value
        assert after[:offset] == original[:offset]
        assert after[offset + 29 :] == original[offset + 29 :]
    finally:
        device.write_program_record(original, 99)
        assert device.read_bank_dump("A").records[99] == original


def test_program_fx_type_and_restore(device) -> None:
    """Change FX1 type on A99, read it back, restore the record."""
    from x5 import effects

    original = device.read_bank_dump("A").records[99]
    offset = effects.block_offset("program")
    block = effects.EffectBlock(bytearray(original[offset : offset + 29]))
    current = block.type(1)
    new_type = 1 if current != 1 else 2
    new = bytearray(original)
    new[offset] = new_type
    writeflow.backup_bank(device, "A")
    try:
        device.write_program_record(bytes(new), 99)
        after = device.read_bank_dump("A").records[99]
        assert after[offset] == new_type
        assert after[offset + 1 : offset + 29] == original[offset + 1 : offset + 29]
    finally:
        device.write_program_record(original, 99)
        assert device.read_bank_dump("A").records[99] == original


def test_combination_fx_parameter_and_restore(device) -> None:
    """Edit one verified combination FX row on C99, verify, restore."""
    from x5 import effects

    original = device.read_bank_dump("C").records[99]
    offset = effects.block_offset("combination")
    block = effects.EffectBlock(bytearray(original[offset : offset + 29]))
    rows = block.params(1)
    if not rows:
        pytest.skip("C99 uses an effect type without verified rows")
    row = rows[0]
    current = block.get_param(1, row.index)
    value = row.maximum if current != row.maximum else row.minimum
    new = bytearray(original)
    block.set_param(1, row.index, value)
    new[offset : offset + 29] = bytes(block.raw)
    writeflow.backup_bank(device, "C")
    try:
        device.write_combination_record(bytes(new), 99)
        after = device.read_bank_dump("C").records[99]
        after_block = effects.EffectBlock(bytearray(after[offset : offset + 29]))
        assert after_block.get_param(1, row.index) == value
        assert after[:offset] == original[:offset]
        assert after[offset + 29 :] == original[offset + 29 :]
    finally:
        device.write_combination_record(original, 99)
        assert device.read_bank_dump("C").records[99] == original


def test_combination_timbre_fields_and_restore(device) -> None:
    """Edit the eight-timbre fields on C99, read back, restore."""
    from x5 import combination_change

    original = device.read_bank_dump("C").records[99]
    new = bytearray(original)
    combination_change.set_value(new, 0, 5)  # timbre 1 program
    combination_change.set_value(new, 8, 100)  # level
    combination_change.set_value(new, 16, 3)  # MIDI channel
    combination_change.set_value(new, 24, 60)  # key top
    combination_change.set_value(new, 32, 40)  # key bottom
    combination_change.set_value(new, 40, 110)  # velocity top
    combination_change.set_value(new, 48, 20)  # velocity bottom
    combination_change.set_value(new, 104, 64)  # pan
    combination_change.set_value(new, 5, 7)  # timbre 6 program
    combination_change.set_value(new, 28, 80)  # timbre 5 key top
    combination_change.set_value(new, 41, 81)  # timbre 2 velocity top
    combination_change.set_value(new, 42, 82)  # timbre 3 velocity top
    combination_change.set_value(new, 43, 83)  # timbre 4 velocity top
    writeflow.backup_bank(device, "C")
    try:
        device.write_combination_record(bytes(new), 99)
        after = device.read_bank_dump("C").records[99]
        for number, value in (
            (0, 5),
            (8, 100),
            (16, 3),
            (24, 60),
            (32, 40),
            (40, 110),
            (48, 20),
            (104, 64),
        ):
            assert combination_change.get_value(after, number) == value
    finally:
        device.write_combination_record(original, 99)
        assert device.read_bank_dump("C").records[99] == original


def test_multi_level_and_send_edit_restore(device) -> None:
    """Edit the live Multi body, read it back, restore it in finally."""
    from x5 import multi_change

    multi = device.multi_setup()
    original = b"".join(multi.parts) + multi.tail
    new = bytearray(original)
    multi_change.set_value(new, 16, 100)
    multi_change.set_value(new, 48, 10)
    multi_change.set_value(new, 64, 4)
    multi_change.set_value(new, 200, 5)
    multi_change.set_value(new, 300, 1)
    multi_change.set_value(new, 400, 99)
    try:
        device.write_multi_exp(bytes(new))
        after = device.multi_setup()
        body = b"".join(after.parts) + after.tail
        assert multi_change.get_value(body, 16) == 100
        assert multi_change.get_value(body, 48) == 10
        assert multi_change.get_value(body, 64) == 4
        assert multi_change.get_value(body, 200) == 5
        assert multi_change.get_value(body, 300) == 1
        assert multi_change.get_value(body, 400) == 99
        assert body[1] == 100
        assert body[5] == 0xA4
        assert body[11] == 0x14  # channel 5, switch OFF
        assert body[0] == 99
    finally:
        device.write_multi_exp(original)
        after = device.multi_setup()
        assert b"".join(after.parts) + after.tail == original
        device.switch_mode(m.Mode.PROGRAM)


def test_combination_parameter_store_and_restore(device) -> None:
    """Set one verified combination parameter on C99, verify, restore."""
    from x5 import combination_change

    original = device.read_bank_dump("C").records[99]
    current = combination_change.get_value(original, 0)
    assert current is not None
    new_value = 12 if current != 12 else 13
    new = bytearray(original)
    combination_change.set_value(new, 0, new_value)
    writeflow.backup_bank(device, "C")

    try:
        device.write_combination_record(bytes(new), 99)
        after = device.read_bank_dump("C").records[99]
        assert combination_change.get_value(after, 0) == new_value
        assert after[40] == new_value
        assert after[:40] == original[:40]
        assert after[41:] == original[41:]
    finally:
        device.write_combination_record(original, 99)
        assert device.read_bank_dump("C").records[99] == original
