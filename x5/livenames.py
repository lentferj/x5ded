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

"""Names read off the unit, kept between runs.

The printed catalog says what the user's own dumps contained when it was
generated; the live layer says what the unit answers now. They are kept
apart all the way to the screen, and the live layer is cached here so a
restart shows the unit's names before it has asked the unit anything.

The format, the path convention and the atomic write are the family's
(``vinsynlib.livenames``); this module adds the per-platform default path
and the one-time migration from x5ded's old ``x5/data/live.json``. A
missing cache is normal; a damaged one is a warning, not a crash, because
names are a convenience and refusing to open the browser over one would be
the wrong trade.
"""

from __future__ import annotations

import json
import os

from vinsynlib import livenames as _livenames
from vinsynlib.catalog import split_key
from vinsynlib.livenames import FILE_NAME, key
from x5 import favorites

__all__ = [
    "FILE_NAME",
    "apply_to",
    "default_path",
    "key",
    "load",
    "migrate_legacy",
    "names_from_snapshot",
    "save",
]


def default_path() -> str:
    """Where the hardware-read names live, per platform."""
    return os.path.join(favorites.data_dir(), FILE_NAME)


def load(path: str | None = None) -> dict[str, str]:
    """Previously-read names, keyed ``"BANK:NNN"``. Empty if there are none."""
    return _livenames.load(path or default_path())


def save(names: dict[str, str], path: str | None = None) -> None:
    """Write the live layer out. Best effort -- a cache is not required."""
    _livenames.save(path or default_path(), names)


def apply_to(catalog, path: str | None = None) -> int:
    """Lay the stored names over ``catalog``. Returns how many applied."""
    applied = 0
    for stored, name in load(path).items():
        try:
            bank_id, _kind, number = split_key(stored)
        except ValueError:
            continue
        catalog.set_live_name(bank_id, number, name)
        applied += 1
    return applied


def names_from_snapshot(snapshot: dict[str, dict[int, str]]) -> dict[str, str]:
    """Convert a live snapshot to the flat key: name format.

    The input is the dict returned by Catalog.live_snapshot():
    {bank_id: {program_change: name}}

    The output is the flat {key(bank_id, pc): name} dict that the library
    writes to disk.
    """
    flat: dict[str, str] = {}
    for bank_id, names in snapshot.items():
        for program_change, name in names.items():
            flat[key(bank_id, program_change)] = name
    return flat


def _legacy_path(legacy: str | None) -> str:
    """Where the old nested sidecar lives, unless the caller names one."""
    return legacy or os.path.join(os.path.dirname(__file__), "data", "live.json")


def _rows_to_names(bank_id: str, rows: object) -> dict[str, str]:
    """One bank's ``[{"pc": n, "name": s}]`` rows, as flat keys."""
    if not isinstance(rows, list):
        return {}
    names: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            number = int(row["pc"])
            name = row["name"]
        except (KeyError, TypeError, ValueError):
            continue
        if isinstance(name, str):
            names[key(bank_id, number)] = name
    return names


def _read_legacy(path: str) -> dict[str, str]:
    """The old nested file, as flat names. Empty if it is missing or bad."""
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    banks = payload.get("banks", {})
    if not isinstance(banks, dict):
        return {}
    names: dict[str, str] = {}
    for bank_id, rows in banks.items():
        names.update(_rows_to_names(bank_id, rows))
    return names


def migrate_legacy(path: str | None = None, legacy: str | None = None) -> str | None:
    """Migrate the old nested format once. Never delete the old file.

    Returns the new path when something was written, ``None`` when there was
    nothing to migrate or the target already exists. The old file is read,
    never moved or removed: a migration that picked the wrong file must cost
    nothing.
    """
    target = path or default_path()
    if os.path.exists(target):
        return None
    names = _read_legacy(_legacy_path(legacy))
    if not names:
        return None
    save(names, target)
    return target if os.path.exists(target) else None
