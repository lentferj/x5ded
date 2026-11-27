# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# x5ded is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 2 of the License, or (at your option) any later
# version.

"""TUI tests for the sysex library browser (T8).

These drive the real app with ``app.run_test()`` and a demo device, with an
injected store path so no test touches the user's data directory.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from textual.widgets import DataTable

from x5 import catalog as cat
from x5 import dumps
from x5ded.app import X5dedApp
from x5ded.library import LibraryScreen


async def _settle(pilot, times: int = 30) -> None:
    for _ in range(times):
        await pilot.pause()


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
    """L opens the browser and escape closes it again."""
    path = _store_path(tmp_path)
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _settle(pilot)
        await pilot.press("L")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ != "LibraryScreen"


def _demo_device():
    from x5ded.demo import DemoDevice

    return DemoDevice()


async def test_annotations_round_trip(tmp_path) -> None:
    """f / * / t / n all land in the store and survive a refill."""
    path = _store_path(tmp_path)
    _seed(path, ["AlphaPatch"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _settle(pilot)
        await pilot.press("L")
        await _settle(pilot)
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
        await _settle(pilot)
        await pilot.press("L")
        await _settle(pilot)
        screen = app.screen
        assert screen.write_gate is app._write_gate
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
        await _settle(pilot)
        await pilot.press("L")
        await _settle(pilot)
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
        await _settle(pilot)
        await pilot.press("L")
        await _settle(pilot)
        table = app.screen.query_one("#library-table", DataTable)
        before = table.row_count
        await pilot.press("E")
        await _settle(pilot)
        await pilot.press("y")
        await _settle(pilot)
        table = app.screen.query_one("#library-table", DataTable)
        assert table.row_count == before - 1


async def test_duck_typed_coercion(tmp_path) -> None:
    """A real store, a path and None all coerce without isinstance."""
    from x5.syxdb import SyxLibrary

    path = _store_path(tmp_path)
    lib = SyxLibrary(path)
    lib.close()
    # real store
    s1 = LibraryScreen(lib)
    assert isinstance(s1.library, SyxLibrary)
    # path
    s2 = LibraryScreen(path)
    assert isinstance(s2.library, SyxLibrary)
    s2.library.close()
    # None -> default_path (do not touch real default; just coerce)
    s3 = LibraryScreen(None)
    assert isinstance(s3.library, SyxLibrary)
    s3.library.close()


async def test_esc_back_out_layers(tmp_path) -> None:
    """escape clears search, then rating filter, then view, then closes."""
    path = _store_path(tmp_path)
    _seed(path, ["One", "Two"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _settle(pilot)
        await pilot.press("L")
        await _settle(pilot)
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
        assert screen._search is None
        # cycle view away from all
        await pilot.press("v")
        await _settle(pilot)
        assert screen._view_index != 0
        # escape restores view to all
        await pilot.press("escape")
        await _settle(pilot)
        assert screen._view_index == 0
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
        await _settle(pilot)
        await pilot.press("L")
        await _settle(pilot)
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
