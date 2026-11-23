# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors

"""Finding and preparing the X5 Init Voice template.

The X5 has no hardwired Off program to copy, so the template must come from
a record the user already has: a Bank A slot named ``Init Voice`` (or
``Init``), or a program bank in a ``.syx``/``.sqs`` file. Only the 10-byte
name is changed. No parameter byte is invented.
"""

from __future__ import annotations

from collections.abc import Sequence

from x5 import dumps, sysex
from x5 import messages as m

__all__ = [
    "INIT_NAME",
    "TEMPLATE_NAMES",
    "find_template",
    "find_template_in_library",
    "init_record",
]

INIT_NAME = "Init"

#: Names accepted as an Init template, case-insensitively. ``Init Voice`` is
#: what the factory/user banks use; ``Init`` is what this module writes.
TEMPLATE_NAMES = frozenset({"init voice", "init"})


def find_template(records: Sequence[bytes]) -> tuple[int, bytes] | None:
    """The first program record named Init Voice/Init, and its index."""
    for index, record in enumerate(records):
        raw = bytes(record)
        if len(raw) != dumps.PROGRAM_RECORD:
            continue
        name = m.decode_name(raw[: m.NAME_LEN]).strip().lower()
        if name in TEMPLATE_NAMES:
            return index, raw
    return None


def find_template_in_library(library: sysex.Library) -> tuple[int, bytes] | None:
    """The first Init template in any program bank of a parsed file."""
    for bank in library.banks:
        if bank.kind != "program":
            continue
        found = find_template([record.record for record in bank.records])
        if found is not None:
            return found
    return None


def init_record(template: bytes) -> bytes:
    """Copy a program and change only its name to ``Init``."""
    if len(template) != dumps.PROGRAM_RECORD:
        raise ValueError(
            f"program template must be {dumps.PROGRAM_RECORD} bytes, "
            f"got {len(template)}"
        )
    record = bytearray(template)
    record[: m.NAME_LEN] = bytes(m.encode_name(INIT_NAME))
    return bytes(record)
