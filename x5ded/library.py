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

"""The browser is the shared :class:`vinsynlib.ui.library.LibraryScreen`.

Constructed by :func:`x5ded.syxdbui.build_library_screen` for this app.  The
screen, its adapters and the construction live in :mod:`x5ded.syxdbui`; this
module re-exports the screen name the app and tests import.
"""

from __future__ import annotations

from vinsynlib.ui.library import LibraryScreen as _SharedLibraryScreen
from x5ded.syxdbui import build_library_screen

LibraryScreen = _SharedLibraryScreen

__all__ = ["LibraryScreen", "build_library_screen"]
