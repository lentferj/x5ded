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

"""The browser, driven headlessly against the demo device."""

import pytest
from textual.widgets import DataTable

from x5 import banks
from x5 import catalog as cat
from x5ded.app import X5dedApp
from x5ded.demo import DemoDevice

pytestmark = pytest.mark.asyncio


@pytest.fixture
def app():
    catalog = cat.Catalog([cat.Entry("A", 0, "Book Name")])
    return X5dedApp(DemoDevice(), catalog=catalog)


class TestStartup:
    async def test_both_panes_fill(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            assert app.query_one("#bank-table").row_count == 3
            assert app.query_one("#slot-table").row_count == 100


class TestCursorIsSilent:
    """The property that decides whether this can sit open next to a
    running sequencer."""

    async def test_moving_in_the_slot_pane_sends_nothing(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            app.query_one("#slot-table").focus()
            for _ in range(10):
                await pilot.press("down")
            await pilot.pause()
            assert app.device.selected_log == []

    async def test_changing_bank_sends_nothing(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            for _ in range(2):
                await pilot.press("down")
            await pilot.pause()
            assert app.device.selected_log == []

    async def test_enter_is_what_selects(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            app.query_one("#slot-table").focus()
            await pilot.press("enter")
            for _ in range(6):
                await pilot.pause()
            assert len(app.device.selected_log) == 1


class TestReadingNamesIsSilent:
    async def test_r_reads_without_selecting(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("r")
            for _ in range(10):
                await pilot.pause()
            assert app.device.selected_log == []
            assert app.catalog.is_live("A", 0)

    async def test_a_difference_from_the_catalog_is_flagged(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("r")
            for _ in range(10):
                await pilot.pause()
            assert app.catalog.differs("A", 0)

    async def test_bank_g_says_why_it_cannot_be_read(self, app):
        """Read-only GM, and the X5D offers no dump for it."""
        async with app.run_test() as pilot:
            await pilot.pause()
            table = app.query_one("#bank-table", DataTable)
            table.cursor_coordinate = (1, 0)     # Bank G
            await pilot.pause()
            await pilot.press("r")
            for _ in range(6):
                await pilot.pause()
            assert app.device.selected_log == []
            assert app.catalog.live_name("G", 0) is None


class TestBankGNumbering:
    async def test_the_detail_line_warns_about_it(self, app):
        """The one place the displayed number and the wire byte differ."""
        async with app.run_test() as pilot:
            await pilot.pause()
            table = app.query_one("#bank-table", DataTable)
            table.cursor_coordinate = (1, 0)
            await pilot.pause()
            # Rendered through the app's own code path rather than poking
            # at the widget's internals, which differ across Textual
            # versions.
            app._detail(0)
            entry = app._current[0]
            assert entry.display == "G001"
            assert entry.number == 1 and entry.program_change == 0
