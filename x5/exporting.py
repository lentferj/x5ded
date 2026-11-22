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

"""Export X5 records to ``.syx`` files.

Selected and favourite exports write one Program Parameter Dump (0x40) or
Combination Parameter Dump (0x49) message per record, in source order. These
messages carry no slot number, so import assigns order or appends.

Full-bank exports write one All Program (0x4C) or All Combination (0x4D)
message containing the whole bank.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from x5 import banks, dumps, sysex

__all__ = [
    "ExportResult",
    "export_bank",
    "export_favourites",
    "export_selected",
]

OnRead = Callable[[str, int, str, int, int], None]


@dataclass(frozen=True)
class ExportResult:
    path: str
    count: int
    byte_count: int


def _export_kind(bank_id: str) -> str:
    entry = banks.bank(bank_id)
    if entry.id == "G":
        raise ValueError("Bank G is ROM and cannot be exported")
    if entry.kind == banks.Kind.PROGRAM and entry.id == "A":
        return "program"
    if entry.kind == banks.Kind.COMBINATION and entry.id == "C":
        return "combination"
    raise ValueError(f"bank {bank_id!r} cannot be exported; only A and C are supported")


def _validate_target(bank_id: str, pc: int) -> str:
    kind = _export_kind(bank_id)
    entry = banks.bank(bank_id)
    if not isinstance(pc, int) or isinstance(pc, bool):
        raise ValueError(f"program change must be an integer, got {pc!r}")
    if not 0 <= pc < entry.count:
        raise ValueError(
            f"{bank_id}{pc:02d} is out of range; {bank_id} has 0-{entry.count - 1}"
        )
    return kind


def export_selected(
    device,
    targets: Sequence[tuple[str, int]],
    path: str,
    *,
    overwrite: bool = False,
    on_read: OnRead | None = None,
) -> ExportResult:
    """Export selected A/C records as one 0x40/0x49 frame per record.

    ``targets`` is a sequence of ``(bank_id, pc)`` for Bank A/C only; ``pc`` is
    0..99. Targets are validated before reading. Every read succeeds before any
    file is written. The output preserves the caller's target order.

    Selected/favourite files use one 0x40/0x49 message per record and therefore
    carry no slot number; import assigns order or appends.
    """
    targets = list(targets)
    if not targets:
        raise ValueError("no targets to export")

    for bank_id, pc in targets:
        _validate_target(bank_id, pc)

    needed: list[str] = []
    for bank_id, _pc in targets:
        if bank_id not in needed:
            needed.append(bank_id)

    dumps_by_bank: dict[str, dumps.BulkDump] = {}
    for bank_id in needed:
        dumps_by_bank[bank_id] = device.read_bank_dump(bank_id)

    frames: list[bytes] = []
    total = len(targets)
    for done, (bank_id, pc) in enumerate(targets, start=1):
        kind = _export_kind(bank_id)
        record = bytes(dumps_by_bank[bank_id].records[pc])
        frames.append(sysex.record_frame(kind, record))
        if on_read is not None:
            on_read(bank_id, pc, dumps.program_name(record), done, total)

    byte_count = sysex.write_frames(path, frames, overwrite=overwrite)
    return ExportResult(path=path, count=len(frames), byte_count=byte_count)


def export_favourites(
    device,
    favorites,
    path: str,
    *,
    overwrite: bool = False,
    on_read: OnRead | None = None,
) -> ExportResult:
    """Export active Bank A/C favourites as one 0x40/0x49 frame per record.

    Active favourites in Bank A and C only are exported; Bank G is ROM and is
    refused/skipped. A/C display numbers equal program change. Targets are
    sorted A then C then number. Raises ``ValueError`` when no A/C favourites
    are active.

    Selected/favourite files use one 0x40/0x49 message per record and therefore
    carry no slot number; import assigns order or appends.
    """
    targets: list[tuple[str, int]] = []
    for bank_id in ("A", "C"):
        pcs = sorted(favorites.keys_for_bank(bank_id))
        for pc in pcs:
            targets.append((bank_id, pc))
    if not targets:
        raise ValueError("no active favourites in Bank A or C to export")
    return export_selected(device, targets, path, overwrite=overwrite, on_read=on_read)


def export_bank(
    device,
    bank_id: str,
    path: str,
    *,
    overwrite: bool = False,
    on_read: OnRead | None = None,
) -> ExportResult:
    """Export a full A/C bank as one 0x4C/0x4D bank frame.

    Bank A or C only. The whole dump is read before writing; count is the dump
    record count. This is a full-bank ``.syx``.
    """
    kind = _export_kind(bank_id)
    dump = device.read_bank_dump(bank_id)
    records = [bytes(record) for record in dump.records]
    total = len(records)
    if on_read is not None:
        for done, (pc, record) in enumerate(
            zip(range(total), records, strict=True), start=1
        ):
            on_read(bank_id, pc, dumps.program_name(record), done, total)
    frame = sysex.bank_frame(kind, records)
    byte_count = sysex.write_frames(path, [frame], overwrite=overwrite)
    return ExportResult(path=path, count=total, byte_count=byte_count)
