# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors

"""Finding and preparing X5 Init templates.

The X5 has no hardwired Off record to copy, so a template must come from a
record the user already has: a Bank A ``Init Voice`` or a Combination
``Init Combi``. Only the 10-byte name is changed. No parameter byte is
invented.
"""

from __future__ import annotations

from collections.abc import Sequence

from x5 import dumps, sysex
from x5 import messages as m

__all__ = [
    "COMBINATION_TEMPLATE_NAMES",
    "INIT_COMBI_NAME",
    "INIT_VOICE_NAME",
    "TEMPLATE_NAMES",
    "find_template",
    "find_template_in_library",
    "init_record",
]

INIT_VOICE_NAME = "Init Voice"
INIT_COMBI_NAME = "Init Combi"

#: Names accepted as a template, case-insensitively, per record kind.
COMBINATION_TEMPLATE_NAMES = frozenset({"init combi", "init"})
TEMPLATE_NAMES = frozenset({"init voice", "init"})

#: The name written into each created record.
_OUT_NAMES = {
    "program": INIT_VOICE_NAME,
    "combination": INIT_COMBI_NAME,
}

#: Sizes accepted for each kind.
_SIZES = {
    "program": dumps.PROGRAM_RECORD,
    "combination": dumps.COMBINATION_RECORD,
}

#: Input template names accepted for each kind.
_IN_NAMES = {
    "program": TEMPLATE_NAMES,
    "combination": COMBINATION_TEMPLATE_NAMES,
}


def _check_kind(kind: str) -> None:
    if kind not in _SIZES:
        raise ValueError(f"unknown init kind {kind!r}")


def find_template(
    records: Sequence[bytes], kind: str = "program"
) -> tuple[int, bytes] | None:
    """The first template record for ``kind`` and its index."""
    _check_kind(kind)
    size = _SIZES[kind]
    accepted = _IN_NAMES[kind]
    for index, record in enumerate(records):
        raw = bytes(record)
        if len(raw) != size:
            continue
        name = m.decode_name(raw[: m.NAME_LEN]).strip().lower()
        if name in accepted:
            return index, raw
    return None


def find_template_in_library(
    library: sysex.Library, kind: str = "program"
) -> tuple[int, bytes] | None:
    """The first Init template for ``kind`` in a parsed file."""
    _check_kind(kind)
    for bank in library.banks:
        if bank.kind != kind:
            continue
        found = find_template([record.record for record in bank.records], kind)
        if found is not None:
            return found
    return None


def init_record(template: bytes, kind: str = "program") -> bytes:
    """Copy a record and change only its name to the X5 Init name."""
    _check_kind(kind)
    size = _SIZES[kind]
    if len(template) != size:
        raise ValueError(f"{kind} template must be {size} bytes, got {len(template)}")
    record = bytearray(template)
    record[: m.NAME_LEN] = bytes(m.encode_name(_OUT_NAMES[kind]))
    return bytes(record)
