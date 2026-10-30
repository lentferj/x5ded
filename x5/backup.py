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

"""Backups of the user's own data, never committed; the envelope is the family's.

This is the user's own data, never committed; the envelope is the family's.
"""

from __future__ import annotations

import os
from datetime import datetime

from vinsynlib import backup as _backup

__all__ = ["DEFAULT_ROOT", "list_backups", "load", "new_backup_dir", "save"]


DEFAULT_ROOT = os.path.expanduser("~/temp/x5ded-backups")


def new_backup_dir() -> str:
    """DEFAULT_ROOT/<YYYYMMDD-HHMMSS>, created."""
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    directory = os.path.join(DEFAULT_ROOT, timestamp)
    os.makedirs(directory, exist_ok=True)
    return directory


def save(  # noqa: PLR0913
    *,
    kind: str,
    slot: str,
    name: str,
    device_id: str,
    source: str,
    blocks: dict[str, bytes],
    directory: str | None = None,
) -> str:
    """Wrapper over vinsynlib.backup.save with defaults."""
    target_dir = directory if directory is not None else new_backup_dir()
    return _backup.save(
        target_dir,
        kind=kind,
        slot=slot,
        name=name,
        device_id=device_id,
        source=source,
        blocks=blocks,
    )


load = _backup.load
list_backups = _backup.list_backups
