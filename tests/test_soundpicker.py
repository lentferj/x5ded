# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Tests for SoundPickerScreen."""

from __future__ import annotations

from textual.app import App, ComposeResult
from textual.widgets import DataTable, Static

from vinsynlib.ui.modals import RatingFilter, RatingFilterScreen
from x5 import banks
from x5.favorites import Favorites
from x5ded.soundpicker import SoundPickerScreen


class _Host(App):
    def compose(self) -> ComposeResult:
        yield Static("")


class _FakeCatalog:
    def display_name(self, bank_id: str, program_change: int) -> str:
        return f"Name {bank_id}{program_change}"


def _slots(count: int = 5):
    return banks.slots("A")[:count]


async def test_all_slots_listed(tmp_path) -> None:
    slots = banks.slots("A")
    fav = Favorites(str(tmp_path / "f.db"))
    fav.add("A", 0, name="Zero", rating=3)
    screen = SoundPickerScreen(slots, catalog=_FakeCatalog(), favorites=fav, current=0)
    async with _Host().run_test() as pilot:
        await pilot.app.push_screen(screen)
        await pilot.pause()
        table = screen.query_one(DataTable)
        assert len(screen._current) == 100
        assert table.row_count == 100
        assert table.get_cell_at((0, 0)) == "♥"
        assert table.get_cell_at((0, 2)) == "Name A0"
        assert "★" in str(table.get_cell_at((0, 3)))
        assert table.get_cell_at((0, 4)) == "0"


async def test_enter_returns_focused_program_change(tmp_path) -> None:
    slots = _slots()
    screen = SoundPickerScreen(slots, catalog=_FakeCatalog(), current=2)
    results: list = []
    async with _Host().run_test() as pilot:
        await pilot.app.push_screen(screen, results.append)
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        assert results == [("A", 2)]


async def test_f_toggles_favourite_and_marker(tmp_path) -> None:
    slots = _slots()
    fav = Favorites(str(tmp_path / "f.db"))
    screen = SoundPickerScreen(slots, catalog=_FakeCatalog(), favorites=fav, current=0)
    async with _Host().run_test() as pilot:
        await pilot.app.push_screen(screen)
        await pilot.pause()
        table = screen.query_one(DataTable)
        assert table.get_cell_at((0, 0)) == ""
        await pilot.press("f")
        await pilot.pause()
        # Force a manual refresh since async tests may not trigger it automatically
        screen._refresh()
        await pilot.pause()
        await pilot.pause()
        assert table.get_cell_at((0, 0)) == "♥"
        await pilot.press("f")
        await pilot.pause()
        screen._refresh()
        await pilot.pause()
        await pilot.pause()
        assert table.get_cell_at((0, 0)) == ""


async def test_F_shows_only_favourites_then_all(tmp_path) -> None:
    slots = banks.slots("A")[:10]
    fav = Favorites(str(tmp_path / "f.db"))
    fav.add("A", 0, name="Zero")
    fav.add("A", 3, name="Three")
    screen = SoundPickerScreen(slots, catalog=_FakeCatalog(), favorites=fav, current=0)
    async with _Host().run_test() as pilot:
        await pilot.app.push_screen(screen)
        await pilot.pause()
        assert len(screen._current) == 10
        await pilot.press("F")
        await pilot.pause()
        assert len(screen._current) == 2
        await pilot.press("F")
        await pilot.pause()
        assert len(screen._current) == 10


async def test_V_filter_returns_matching_rating(tmp_path) -> None:
    slots = banks.slots("A")[:10]
    fav = Favorites(str(tmp_path / "f.db"))
    fav.add("A", 0, name="Zero", rating=4)
    fav.add("A", 1, name="One", rating=2)
    fav.add("A", 2, name="Two", rating=4)
    screen = SoundPickerScreen(slots, catalog=_FakeCatalog(), favorites=fav, current=0)
    async with _Host().run_test() as pilot:
        await pilot.app.push_screen(screen)
        await pilot.pause()
        await pilot.press("V")
        await pilot.pause()
        assert isinstance(pilot.app.screen, RatingFilterScreen)
        rf_screen = pilot.app.screen
        rf_screen.dismiss(RatingFilter(stars=4, at_least=True))
        await pilot.pause()
        await pilot.pause()
        nums = {s.program_change for s in screen._current}
        assert nums == {0, 2}


async def test_no_favourites_store_does_not_crash(tmp_path) -> None:
    slots = _slots()
    screen = SoundPickerScreen(slots, catalog=_FakeCatalog(), favorites=None, current=0)
    async with _Host().run_test() as pilot:
        await pilot.app.push_screen(screen)
        await pilot.pause()
        status = screen.query_one(Static)
        await pilot.press("f")
        await pilot.pause()
        assert "no favourites database" in str(status.content)
        await pilot.press("F")
        await pilot.pause()
        assert "no favourites database" in str(status.content)
        await pilot.press("V")
        await pilot.pause()
        assert "no favourites database" in str(status.content)


async def test_bank_g_section_uses_gm_names_and_returns_bank(tmp_path) -> None:
    from x5 import banks as _banks
    from x5 import gm as _gm

    slots = _banks.slots("A")[:3]
    slots_g = _banks.slots("G")[:5]
    screen = SoundPickerScreen(slots, slots_g=slots_g, catalog=None, favorites=None)
    async with _Host().run_test() as pilot:
        await pilot.app.push_screen(screen)
        await pilot.pause()
        table = screen.query_one(DataTable)
        # 3 A rows + header + 5 G rows + header
        assert table.row_count == 3 + 1 + 5 + 1
        assert table.get_cell_at((0, 0)) == "Bank A (A00-A99)"
        assert table.get_cell_at((1, 1)) == slots[0].display
        names = [table.get_cell_at((r, 2)) for r in range(table.row_count)]
        assert _gm.MELODIC_NAMES[0] in names
        assert _gm.MELODIC_NAMES[4] in names


async def test_bank_g_pick_returns_tuple(tmp_path) -> None:
    from x5 import banks as _banks

    slots = _banks.slots("A")[:3]
    slots_g = _banks.slots("G")[:5]
    screen = SoundPickerScreen(slots, slots_g=slots_g, catalog=None, favorites=None)
    results: list = []
    async with _Host().run_test() as pilot:
        await pilot.app.push_screen(screen, results.append)
        await pilot.pause()
        table = screen.query_one(DataTable)
        # header-A, A0..A2, header-G, G0..G4 -> G2 is at row 4 + 1 + 2 = 7
        table.move_cursor(row=7)
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        assert results == [("G", 2)]


async def test_escape_returns_none(tmp_path) -> None:
    slots = _slots()
    screen = SoundPickerScreen(slots, catalog=_FakeCatalog(), current=0)
    results: list = []
    async with _Host().run_test() as pilot:
        await pilot.app.push_screen(screen, results.append)
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()
        assert results == [None]


async def test_cursor_kept_on_same_program_after_refresh(tmp_path) -> None:
    slots = banks.slots("A")[:10]
    fav = Favorites(str(tmp_path / "f.db"))
    fav.add("A", 3, name="Three")
    screen = SoundPickerScreen(slots, catalog=_FakeCatalog(), favorites=fav, current=3)
    async with _Host().run_test() as pilot:
        await pilot.app.push_screen(screen)
        await pilot.pause()
        assert screen.query_one(DataTable).cursor_row == 3
        await pilot.press("F")
        await pilot.pause()
        assert len(screen._current) == 1
        await pilot.press("F")
        await pilot.pause()
        assert screen.query_one(DataTable).cursor_row == 3
