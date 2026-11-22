# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass

from x5 import dumps, sysex
from x5 import messages as m


class BackupCancelled(Exception):
    """Raised when a backup is cancelled before or during reading."""


class _PathExistsError(FileExistsError, ValueError):
    pass


@dataclass(frozen=True)
class BackupResult:
    path: str
    byte_count: int
    programs: int
    combinations: int
    multi: int
    global_: int

    @property
    def count(self) -> int:
        return self.programs + self.combinations + self.multi + self.global_


def _count_bank(frame: bytes, record_size: int) -> int:
    packet = m.parse(frame)
    if packet is None:
        return 0
    _leading, data = m.split_bulk(packet.payload)
    if record_size <= 0:
        return 0
    return len(data) // record_size


def read_all(
    device,
    *,
    on_read: Callable[[str, int, int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> list[bytes]:
    total = 5
    frames: list[bytes] = []

    def check_cancelled() -> None:
        if cancelled is not None and cancelled():
            raise BackupCancelled()

    # Bank A
    check_cancelled()
    dump_a = device.read_bank_dump("A")
    frames.append(sysex.bank_frame("program", dump_a.records))
    if on_read is not None:
        on_read("Bank A", len(frames), total)

    # Bank C
    check_cancelled()
    dump_c = device.read_bank_dump("C")
    frames.append(sysex.bank_frame("combination", dump_c.records))
    if on_read is not None:
        on_read("Bank C", len(frames), total)

    # Multi exp (0x68)
    check_cancelled()
    multi = device.multi_setup()
    frames.append(sysex.multi_exp_frame(multi.body))
    if on_read is not None:
        on_read("Multi exp", len(frames), total)

    # Multi setup (0x55)
    check_cancelled()
    setup_payload = device.multi_setup_data()
    frames.append(sysex.multi_setup_frame(setup_payload))
    if on_read is not None:
        on_read("Multi setup", len(frames), total)

    # Global (0x51)
    check_cancelled()
    global_payload = device.global_settings()
    frames.append(sysex.global_frame(global_payload))
    if on_read is not None:
        on_read("Global", len(frames), total)

    return frames


def backup_device(
    device,
    path: str,
    *,
    overwrite: bool = False,
    on_read: Callable[[str, int, int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> BackupResult:
    if not overwrite and os.path.exists(path):
        raise _PathExistsError(f"refusing to overwrite existing file: {path}")

    frames = read_all(device, on_read=on_read, cancelled=cancelled)
    byte_count = sysex.write_frames(path, frames, overwrite=overwrite)

    programs = _count_bank(frames[0], dumps.PROGRAM_RECORD) if frames else 0
    combinations = (
        _count_bank(frames[1], dumps.COMBINATION_RECORD) if len(frames) > 1 else 0
    )
    multi = 1 if len(frames) > 2 else 0
    global_ = 1 if len(frames) > 4 else 0

    return BackupResult(
        path=path,
        byte_count=byte_count,
        programs=programs,
        combinations=combinations,
        multi=multi,
        global_=global_,
    )
