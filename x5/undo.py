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

"""Undo log binding for x5ded."""

from __future__ import annotations

from collections.abc import Callable

from vinsynlib.undo import Record, UndoLog

__all__ = ["Record", "UndoLog", "make_log"]


def make_log(
    apply_hook: Callable[[Record], bool | None] | None = None,
    gate_hook: Callable[[], str | None] | None = None,
    status_hook: Callable[[str], None] | None = None,
) -> UndoLog:
    """Thin constructor."""
    return UndoLog(apply_hook=apply_hook, gate_hook=gate_hook, status_hook=status_hook)
