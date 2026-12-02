# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# x5ded is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 2 of the License, or (at your option) any later
# version.

"""SysEx file formats: reading and writing ``.syx`` / ``.sqs`` libraries."""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass, field

from vinsynlib.sysex import is_sqs, read_sqs_bytes
from x5 import dumps
from x5 import messages as m

__all__ = [
    "Library",
    "LibraryRecord",
    "SourceBank",
    "bank_frame",
    "global_frame",
    "is_free_record",
    "multi_exp_frame",
    "multi_setup_frame",
    "read_library",
    "record_frame",
    "split_messages",
    "write_frames",
]


@dataclass(frozen=True)
class LibraryRecord:
    function: int
    kind: str
    slot: int | None
    record: bytes
    source: str


@dataclass(frozen=True)
class SourceBank:
    index: int
    kind: str
    label: str
    records: tuple[LibraryRecord, ...]


@dataclass
class Library:
    banks: tuple[SourceBank, ...]
    global_payload: bytes | None
    multi_setup: bytes | None
    multi_exp: bytes | None
    foreign: int
    skipped: int

    def summary(self) -> str:
        parts: list[str] = []
        for bank in self.banks:
            parts.append(f"{bank.label}: {len(bank.records)} {bank.kind}")
        if self.global_payload is not None:
            parts.append("global")
        if self.multi_setup is not None:
            parts.append("multi setup")
        if self.multi_exp is not None:
            parts.append("multi exp")
        if self.foreign:
            parts.append(f"{self.foreign} foreign")
        if self.skipped:
            parts.append(f"{self.skipped} skipped")
        return ", ".join(parts) if parts else "empty"

    def is_empty(self) -> bool:
        return (
            not self.banks
            and self.global_payload is None
            and self.multi_setup is None
            and self.multi_exp is None
        )


class _PathExistsError(FileExistsError, ValueError):
    pass


def split_messages(raw: bytes) -> list[bytes]:
    out: list[bytes] = []
    cursor = 0
    while True:
        start = raw.find(b"\xf0", cursor)
        if start < 0:
            break
        end = raw.find(b"\xf7", start)
        if end < 0:
            break
        out.append(raw[start : end + 1])
        cursor = end + 1
    return out


def _record_size(kind: str) -> int:
    if kind == "program":
        return dumps.PROGRAM_RECORD
    if kind == "combination":
        return dumps.COMBINATION_RECORD
    raise ValueError(f"unknown kind {kind!r}")


def _bulk_bank(
    packet: m.Packet,
    kind: str,
    size: int,
    basename: str,
    counter: int,
) -> tuple[SourceBank, int]:
    _leading, data = m.split_bulk(packet.payload)
    if len(data) == 0 or len(data) % size != 0:
        raise ValueError(
            f"all {kind} dump unpacked to {len(data)} bytes, which is "
            f"not a whole number of {size}-byte records"
        )
    chunks = [data[i * size : (i + 1) * size] for i in range(len(data) // size)]
    if not chunks:
        raise ValueError(f"all {kind} dump contains zero records")
    func = (
        m.Function.ALL_PROGRAM_DUMP
        if kind == "program"
        else m.Function.ALL_COMBINATION_DUMP
    )
    records = tuple(
        LibraryRecord(
            function=func,
            kind=kind,
            slot=index,
            record=chunk,
            source=basename,
        )
        for index, chunk in enumerate(chunks)
    )
    counter += 1
    bank = SourceBank(
        index=0,
        kind=kind,
        label=f"bank {counter}",
        records=records,
    )
    return bank, counter


@dataclass
class _Ctx:
    basename: str
    banks: list[SourceBank] = field(default_factory=list)
    individual_programs: list[LibraryRecord] = field(default_factory=list)
    individual_combinations: list[LibraryRecord] = field(default_factory=list)
    global_payload: bytes | None = None
    multi_setup: bytes | None = None
    multi_exp: bytes | None = None
    foreign: int = 0
    skipped: int = 0
    bulk_count: int = 0


def _handle_all_program_dump(packet: m.Packet, ctx: _Ctx) -> None:
    try:
        bank, ctx.bulk_count = _bulk_bank(
            packet,
            "program",
            dumps.PROGRAM_RECORD,
            ctx.basename,
            ctx.bulk_count,
        )
    except m.ProtocolError:
        ctx.skipped += 1
        return
    ctx.banks.append(bank)


def _handle_all_combination_dump(packet: m.Packet, ctx: _Ctx) -> None:
    try:
        bank, ctx.bulk_count = _bulk_bank(
            packet,
            "combination",
            dumps.COMBINATION_RECORD,
            ctx.basename,
            ctx.bulk_count,
        )
    except m.ProtocolError:
        ctx.skipped += 1
        return
    ctx.banks.append(bank)


def _handle_program_dump(packet: m.Packet, ctx: _Ctx) -> None:
    try:
        data = m.unpack7(packet.payload)
    except m.ProtocolError:
        ctx.skipped += 1
        return
    if len(data) < dumps.PROGRAM_RECORD:
        ctx.skipped += 1
        return
    record = data[: dumps.PROGRAM_RECORD]
    ctx.individual_programs.append(
        LibraryRecord(
            function=packet.function,
            kind="program",
            slot=None,
            record=record,
            source=ctx.basename,
        )
    )


def _handle_combination_dump(packet: m.Packet, ctx: _Ctx) -> None:
    try:
        data = m.unpack7(packet.payload)
    except m.ProtocolError:
        ctx.skipped += 1
        return
    if len(data) < dumps.COMBINATION_RECORD:
        ctx.skipped += 1
        return
    record = data[: dumps.COMBINATION_RECORD]
    ctx.individual_combinations.append(
        LibraryRecord(
            function=packet.function,
            kind="combination",
            slot=None,
            record=record,
            source=ctx.basename,
        )
    )


def _handle_global_dump(packet: m.Packet, ctx: _Ctx) -> None:
    if len(packet.payload) == 33:
        ctx.global_payload = bytes(packet.payload)
    else:
        ctx.skipped += 1


def _handle_multi_setup_dump(packet: m.Packet, ctx: _Ctx) -> None:
    if len(packet.payload) == 35:
        ctx.multi_setup = bytes(packet.payload)
    else:
        ctx.skipped += 1


def _handle_multi_dump(packet: m.Packet, ctx: _Ctx) -> None:
    try:
        data = m.unpack7(packet.payload)
    except m.ProtocolError:
        ctx.skipped += 1
        return
    if len(data) != 208:
        ctx.skipped += 1
        return
    ctx.multi_exp = bytes(data)


_HANDLERS = {
    m.Function.ALL_PROGRAM_DUMP: _handle_all_program_dump,
    m.Function.ALL_COMBINATION_DUMP: _handle_all_combination_dump,
    m.Function.PROGRAM_DUMP: _handle_program_dump,
    m.Function.COMBINATION_PARAMETER_DUMP: _handle_combination_dump,
    m.Function.GLOBAL_DUMP: _handle_global_dump,
    m.Function.MULTI_SETUP_DUMP: _handle_multi_setup_dump,
    m.Function.MULTI_DUMP: _handle_multi_dump,
}


def _sqs_payloads(raw: bytes) -> list[bytes]:
    """Return the per-bank SysEx payloads carried by a ``.sqs`` container.

    The container walk is ``vinsynlib.sysex``'s: this function only hands
    the library's :class:`~vinsynlib.sysex.SqsFile` banks to the message
    parser. X5 messages are a SysEx stream (F0..F7 frames carrying bulk or
    individual dumps), not a fixed-slot body array, so ``banks`` -- one
    payload per ``FORM`` in file order -- is the right seam. ``bodies`` (one
    raw ``BODY`` chunk per entry) is the ensqsqed lesson for fixed-slot
    layouts and is not needed here.

    The library's listed-dialect rule is the family's: a message that
    precedes every ``FORM`` belongs to no bank and stays only in
    ``stream``. The local container walk used to parse that leading slice;
    the library's bank model deliberately has no slot for it, so it is not
    parsed here either. No fixture carries such a message, and re-slicing
    the container locally would be the second copy this adoption removed.
    """
    return list(read_sqs_bytes(raw).banks)


def read_library(path: str) -> Library:
    with open(path, "rb") as handle:
        raw = handle.read()

    ctx = _Ctx(basename=os.path.basename(path))

    payloads = _sqs_payloads(raw) if is_sqs(raw) else [raw]

    for sl in payloads:
        ctx.individual_programs = []
        ctx.individual_combinations = []

        for msg in split_messages(sl):
            packet = m.parse(msg)
            if packet is None:
                ctx.foreign += 1
                continue

            handler = _HANDLERS.get(packet.function)
            if handler is None:
                ctx.skipped += 1
                continue
            handler(packet, ctx)

        if ctx.individual_programs:
            ctx.banks.append(
                SourceBank(
                    index=len(ctx.banks),
                    kind="program",
                    label=ctx.basename,
                    records=tuple(ctx.individual_programs),
                )
            )
        if ctx.individual_combinations:
            ctx.banks.append(
                SourceBank(
                    index=len(ctx.banks),
                    kind="combination",
                    label=ctx.basename,
                    records=tuple(ctx.individual_combinations),
                )
            )

    final_banks: list[SourceBank] = []
    for i, bank in enumerate(ctx.banks):
        final_banks.append(
            SourceBank(
                index=i,
                kind=bank.kind,
                label=bank.label,
                records=bank.records,
            )
        )

    return Library(
        banks=tuple(final_banks),
        global_payload=ctx.global_payload,
        multi_setup=ctx.multi_setup,
        multi_exp=ctx.multi_exp,
        foreign=ctx.foreign,
        skipped=ctx.skipped,
    )


def write_frames(path: str, frames: Sequence[bytes], *, overwrite: bool = False) -> int:
    if not overwrite and os.path.exists(path):
        raise _PathExistsError(f"refusing to overwrite existing file: {path}")

    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)

    tmp = path + ".tmp"
    try:
        with open(tmp, "wb") as handle:
            for frame in frames:
                handle.write(frame)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise

    total = 0
    for frame in frames:
        total += len(frame)
    return total


def record_frame(kind: str, record: bytes) -> bytes:
    if kind == "program":
        if len(record) != dumps.PROGRAM_RECORD:
            raise ValueError(
                f"program record must be {dumps.PROGRAM_RECORD} bytes, "
                f"got {len(record)}"
            )
        func = m.Function.PROGRAM_DUMP
    elif kind == "combination":
        if len(record) != dumps.COMBINATION_RECORD:
            raise ValueError(
                f"combination record must be {dumps.COMBINATION_RECORD} bytes, "
                f"got {len(record)}"
            )
        func = m.Function.COMBINATION_PARAMETER_DUMP
    else:
        raise ValueError(f"unknown kind {kind!r}")
    return m.frame(func, m.pack7(record))


def bank_frame(kind: str, records: Sequence[bytes]) -> bytes:
    if kind == "program":
        func = m.Function.ALL_PROGRAM_DUMP
        size = dumps.PROGRAM_RECORD
    elif kind == "combination":
        func = m.Function.ALL_COMBINATION_DUMP
        size = dumps.COMBINATION_RECORD
    else:
        raise ValueError(f"unknown kind {kind!r}")

    records = list(records)
    if not records:
        raise ValueError("bank must contain at least one record")
    for record in records:
        if len(record) != size:
            raise ValueError(f"{kind} record must be {size} bytes, got {len(record)}")

    payload = bytes([0x00]) + m.pack7(b"".join(records))
    return m.frame(func, payload)


def global_frame(payload: bytes) -> bytes:
    if len(payload) != 33:
        raise ValueError(f"global payload must be 33 bytes, got {len(payload)}")
    return m.frame(m.Function.GLOBAL_DUMP, payload)


def multi_setup_frame(payload: bytes) -> bytes:
    if len(payload) != 35:
        raise ValueError(f"multi setup payload must be 35 bytes, got {len(payload)}")
    return m.frame(m.Function.MULTI_SETUP_DUMP, payload)


def multi_exp_frame(body: bytes) -> bytes:
    if len(body) != 208:
        raise ValueError(f"multi exp body must be 208 bytes, got {len(body)}")
    return m.frame(m.Function.MULTI_DUMP, m.pack7(body))


_INIT_NAMES = {
    "program": "init voice",
    "combination": "init combi",
}


def is_free_record(record: bytes, kind: str) -> bool:
    """Return True if the record is an unoccupied init slot.

    A slot is free when its name is blank/whitespace, or exactly the known
    init name for that kind: ``Init Voice`` for programs, ``Init Combi`` for
    combinations (case-insensitive). Real names such as ``Initial Bass`` are
    not treated as free.
    """
    size = _record_size(kind)
    if len(record) != size:
        raise ValueError(f"{kind} record must be {size} bytes, got {len(record)}")
    name = m.decode_name(record[: m.NAME_LEN]).strip()
    if not name:
        return True
    return name.lower() == _INIT_NAMES.get(kind)
