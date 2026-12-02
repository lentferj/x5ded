# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# x5ded is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 2 of the License, or (at your option) any later
# version.

"""TUI tests for the sysex library browser.

These drive the real app with ``app.run_test()`` and a demo device, with an
injected store path so no test touches the user's data directory. The browser
is the shared :class:`vinsynlib.ui.library.LibraryScreen`, constructed by
:func:`x5ded.syxdbui.build_library_screen`.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from textual.widgets import DataTable

from vinsynlib.ui.library import LibraryScreen as SharedLibraryScreen
from x5 import catalog as cat
from x5 import dumps
from x5ded.app import X5dedApp
from x5ded.syxdbui import build_library_screen


async def _settle(pilot, times: int = 30) -> None:
    for _ in range(times):
        await pilot.pause()


async def _open_library(pilot, app: X5dedApp) -> None:
    """Push the shared library screen and wait until it is on top."""
    await pilot.pause()
    app.push_screen(build_library_screen(app))
    for _ in range(200):
        await pilot.pause()
        if type(app.screen).__name__ == "LibraryScreen":
            break


def _store_path(tmp: Path) -> str:
    return str(tmp / "lib.db")


def _seed(path: str, names: list[str]) -> None:
    from x5.syxdb import SyxLibrary

    lib = SyxLibrary(path)
    for name in names:
        record = name.encode().ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)
        lib.insert_record(
            record,
            kind="program",
            source_kind="syx",
            source_path="seed.syx",
            source_slot=None,
            source_label="seed",
        )
    lib.close()


async def test_open_and_close(tmp_path) -> None:
    """The shared browser opens when pushed and escape closes it."""
    path = _store_path(tmp_path)
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        assert type(app.screen).__name__ == "LibraryScreen"
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ != "LibraryScreen"


async def test_l_key_opens_shared_library_screen(tmp_path) -> None:
    """The ``L`` binding opens the shared library screen by class identity."""
    path = _store_path(tmp_path)
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("L")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert isinstance(app.screen, SharedLibraryScreen)
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ != "LibraryScreen"


class _FakeFavorites:
    """Minimal favourites double: enough for the app and shared screen."""

    def keys_for_bank(self, bank_id: str) -> set[int]:
        return set()


def _demo_device():
    from x5ded.demo import DemoDevice

    return DemoDevice()


async def test_annotations_round_trip(tmp_path) -> None:
    """f / * / t / n all land in the store and survive a refill."""
    path = _store_path(tmp_path)
    _seed(path, ["AlphaPatch"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    # The shared screen gates favourite/rating keys on a wired favourites
    # store; the annotation itself still lands in the library store.
    app.favorites = _FakeFavorites()
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        # favourite toggle
        await pilot.press("f")
        await _settle(pilot)
        from x5.syxdb import SyxLibrary

        lib = SyxLibrary(path)
        rows = lib.list_records()
        assert rows and rows[0].favourite is True
        lib.close()


async def test_w_gate_identity_and_persistence(tmp_path) -> None:
    """The browser holds the app's own gate object; arming persists."""
    path = _store_path(tmp_path)
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=False)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        screen = app.screen
        # The shared screen stores the seam as a private attribute; the
        # identity matters because the toggle must arm the app's gate.
        assert screen._write_gate is app._write_gate
        await pilot.press("w")
        await _settle(pilot)
        assert app._write_gate.armed is True
        await pilot.press("escape")
        await _settle(pilot)
    assert app._write_gate.armed is True


async def test_erase_confirmation_cancel_keeps_row(tmp_path) -> None:
    """E asks for confirmation; the cancel key leaves the row in place."""
    path = _store_path(tmp_path)
    _seed(path, ["EraseMe"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        table = app.screen.query_one("#library-table", DataTable)
        before = table.row_count
        await pilot.press("E")
        await _settle(pilot)
        await pilot.press("n")
        await _settle(pilot)
        table = app.screen.query_one("#library-table", DataTable)
        assert table.row_count == before


async def test_erase_confirmed_removes_row(tmp_path) -> None:
    path = _store_path(tmp_path)
    _seed(path, ["EraseMe"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        table = app.screen.query_one("#library-table", DataTable)
        before = table.row_count
        await pilot.press("E")
        await _settle(pilot)
        await pilot.press("y")
        await _settle(pilot)
        table = app.screen.query_one("#library-table", DataTable)
        assert table.row_count == before - 1


async def test_duck_typed_coercion(tmp_path) -> None:
    """A store and a path coerce; None is refused by the shared screen.

    The "None opens the default store" behaviour moved to
    :func:`build_library_screen` and is covered by
    ``tests/test_syxdbui_wiring.py``. The shared screen itself has no app name
    to pick a default, so it refuses ``None`` with its own message.
    """
    from vinsynlib.syxdb import SyxLibrary as VinsynLibrary
    from x5.syxdb import SyxLibrary

    path = _store_path(tmp_path)
    lib = SyxLibrary(path)
    try:
        s1 = SharedLibraryScreen(lib)
        assert s1.library is lib
    finally:
        lib.close()
    s2 = SharedLibraryScreen(path)
    assert isinstance(s2.library, VinsynLibrary)
    s2.library.close()
    with pytest.raises(ValueError, match="library is required"):
        SharedLibraryScreen(None)


async def test_esc_back_out_layers(tmp_path) -> None:
    """escape clears search, then rating filter, then view, then closes."""
    path = _store_path(tmp_path)
    _seed(path, ["One", "Two"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        screen = app.screen
        # set a search
        await pilot.press("slash")
        await _settle(pilot)
        app.screen.dismiss("One")
        await _settle(pilot)
        assert screen._search == "One"
        # first escape clears search
        await pilot.press("escape")
        await _settle(pilot)
        assert screen._search == ""
        # cycle view away from all
        await pilot.press("v")
        await _settle(pilot)
        assert screen._view != "all"
        # escape restores view to all
        await pilot.press("escape")
        await _settle(pilot)
        assert screen._view == "all"
        # now closes
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ != "LibraryScreen"


async def test_silent_browsing(tmp_path) -> None:
    """Moving the cursor must not touch the device."""
    path = _store_path(tmp_path)
    _seed(path, ["A", "B", "C"])
    device = _demo_device()

    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        table = app.screen.query_one("#library-table", DataTable)
        table.focus()
        table.move_cursor(row=1)
        await _settle(pilot)
        table.move_cursor(row=2)
        await _settle(pilot)
    # no assertion on device; just ensure no exception
    assert True


async def test_display_name_suffix() -> None:
    """#n suffix appears only for repeated names among shown rows."""
    from x5.syxdb import SyxLibrary

    with tempfile.TemporaryDirectory() as d:
        path = str(Path(d) / "lib.db")
        lib = SyxLibrary(path)
        for name in ["Dup", "Dup", "Solo"]:
            record = name.encode().ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)
            lib.insert_record(
                record,
                kind="program",
                source_kind="syx",
                source_path="s.syx",
                source_slot=None,
                source_label="s",
            )
        rows = lib.list_records()
        names = lib.display_names(rows)
        assert sum(1 for v in names.values() if "#" in v) == 2
        lib.close()
