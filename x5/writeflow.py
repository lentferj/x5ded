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

"""Backup-before-write: read the target, save it, and never write first.

A failed backup must abort the write. These functions only read and save;
they never send a write frame.
"""

from __future__ import annotations

from x5 import backup, banks

__all__ = ["backup_bank", "backup_slot", "restore_backup"]


def backup_bank(device, bank_id: str, *, directory: str | None = None) -> str:
    """Save a whole bank's raw records before any write touches it.

    Refuses Bank G before reading. Returns the backup path. A failure
    propagates, so the caller aborts the write.
    """
    if bank_id == "G":
        raise LookupError(
            f"{banks.bank(bank_id).label} cannot be dumped: it is read-only "
            f"General MIDI, and the X5D offers no request for it. Its names "
            "are the standard GM set."
        )

    bank_dump = device.read_bank_dump(bank_id)
    blocks = {
        f"{bank_id}:{index:03d}": bank_dump.records[index]
        for index in range(bank_dump.count)
    }
    return backup.save(
        kind="bank",
        slot=bank_id,
        name=f"Bank {bank_id}",
        device_id=getattr(device, "description", ""),
        source="x5ded",
        blocks=blocks,
        directory=directory,
    )


def backup_slot(
    device, bank_id: str, number: int, *, directory: str | None = None
) -> str:
    """Save one program or combination before any write touches it.

    ``number`` is the displayed number, not the program change; the two
    differ on Bank G, which is refused. Returns the backup path. A failure
    propagates, so the caller aborts the write.
    """
    if bank_id == "G":
        raise LookupError(
            f"{banks.bank(bank_id).label} cannot be dumped: it is read-only "
            f"General MIDI, and the X5D offers no request for it. Its names "
            "are the standard GM set."
        )

    bank_dump = device.read_bank_dump(bank_id)
    slot = banks.by_number(bank_id, number)
    record = bank_dump.records[slot.program_change]
    kind = "program" if slot.bank.kind == "program" else "combination"
    return backup.save(
        kind=kind,
        slot=slot.key,
        name=f"Bank {bank_id} {slot.display}",
        device_id=getattr(device, "description", ""),
        source="x5ded",
        blocks={f"{bank_id}:{slot.program_change:03d}": record},
        directory=directory,
    )


def restore_backup(device, backup_obj, *, directory: str | None = None) -> int:
    """Restore blocks from a backup to the device.

    A restore is a write; it validates all blocks and backs up first.
    """

    parsed_blocks: list[tuple[str, int, bytes]] = []
    for key, record in backup_obj.blocks.items():
        if ":" not in key:
            raise ValueError(f"malformed block key {key!r}")
        bank_prefix, pc_str = key.split(":", 1)
        if bank_prefix not in ("A", "C"):
            raise LookupError(
                f"{banks.bank(bank_prefix).label} cannot be dumped: it is read-only "
                f"General MIDI, and the X5D offers no request for it. Its names "
                "are the standard GM set."
                if bank_prefix == "G"
                else f"no bank {bank_prefix!r}; have {', '.join(banks.bank_ids())}"
            )
        try:
            pc = int(pc_str)
        except Exception as exc:
            raise ValueError(f"malformed block key {key!r}") from exc
        if not 0 <= pc <= 99:
            raise ValueError(f"block key {key!r} has a program change outside 0-99")
        parsed_blocks.append((bank_prefix, pc, record))

    blocks_by_bank: dict[str, list[tuple[int, bytes]]] = {}
    for bank_prefix, pc, record in parsed_blocks:
        blocks_by_bank.setdefault(bank_prefix, []).append((pc, record))

    count_written = 0
    for bank_id, blocks in blocks_by_bank.items():
        backup_bank(device, bank_id, directory=directory)

        for pc, record in blocks:
            bank = banks.bank(bank_id)
            if bank.kind == "program":
                device.write_program_record(record, pc)
            else:
                device.write_combination_record(record, pc)
            count_written += 1

    return count_written
