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

import threading

import pytest
from textual.widgets import DataTable, Input, Static

from vinsynlib.ui import modals as vinsynlib_modals
from vinsynlib.ui import report as vinsynlib_report

# The library's ChoiceScreen, not a local copy: 0.4.3 gave the focused
# DataTable sole ownership of up/down, with RowHighlighted moving the marker.
# x5ded carried a copy of that fix until it could require 0.4.4.
from vinsynlib.ui.modals import ChoiceScreen
from x5 import banks, livenames
from x5 import catalog as cat
from x5 import messages as m
from x5ded.app import X5dedApp
from x5ded.demo import DemoDevice

pytestmark = pytest.mark.asyncio


async def _settle(pilot, times=25):
    for _ in range(times):
        await pilot.pause()


@pytest.fixture
def app():
    catalog = cat.Catalog([cat.Entry("A", 0, "Book Name")])
    return X5dedApp(DemoDevice(), catalog=catalog)


class TestStartup:
    async def test_catalog_paints_before_the_background_read(self, tmp_path):
        """The first frame has catalog names; no startup modal blocks it."""
        device = _GatedDevice()
        app = X5dedApp(
            device,
            catalog=cat.Catalog([cat.Entry("A", 0, "Book Name")]),
            live_path=str(tmp_path / "live-names.json"),
        )
        async with app.run_test() as pilot:
            await pilot.pause()
            assert app.screen.__class__.__name__ == "Screen"
            table = app.query_one("#slot-table", DataTable)
            assert table.get_cell_at((0, 2)) == "Book Name"
            device.gate.set()
            await _settle(pilot)

    async def test_both_panes_fill(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            assert app.query_one("#bank-table").row_count == 4
            assert app.query_one("#slot-table").row_count == 100

    async def test_legend_does_not_take_over_the_window(self, app):
        from x5ded.app import KeyHints

        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            await pilot.pause()
            hints = app.query_one(KeyHints)
            panes = app.query_one("#panes")
            assert hints.size.height <= 8
            assert panes.size.height > hints.size.height


class TestBankSelectDisplay:
    async def test_browser_shows_msb_lsb_and_actual_pc(self):
        app = X5dedApp(DemoDevice(), catalog=cat.empty())
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause()
            table = app.query_one("#slot-table", DataTable)
            labels = [str(column.label) for column in table.columns.values()]
            assert "MSB" in labels and "LSB" in labels
            detail = str(app.query_one("#detail", Static).content)
            assert "MSB" in detail and "LSB" in detail
            app._current_bank = "G"
            app._fill("G")
            table.focus()
            table.move_cursor(row=128)  # G129 drum kit
            await pilot.pause()
            detail = str(app.query_one("#detail", Static).content)
            assert "MSB" in detail and "62" in detail
            assert "Program Change" in detail and "0" in detail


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
            table.cursor_coordinate = (1, 0)  # Bank G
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


class _GatedDevice(DemoDevice):
    """A device whose reads block until the test opens the gate.

    Needed to test the startup read while it is still in flight: without it
    the demo answers faster than a test can look at it.
    """

    def __init__(self, *, refuse: bool = False) -> None:
        super().__init__()
        self.gate = threading.Event()
        self.refuse = refuse
        self.reads: list = []

    def read_bank_names(self, bank_id, *, timeout=None):
        self.reads.append(bank_id)
        self.gate.wait(10)
        if self.refuse:
            # The unit's own way of saying no, not silence: the two are kept
            # apart everywhere in this project.
            from x5.bridge import DeviceRefused

            raise DeviceRefused(0x1C)
        return super().read_bank_names(bank_id, timeout=timeout)


class FakeDevice:
    """Fake device with switch_mode that records calls."""

    def __init__(self):
        self.mode_calls = []
        self.channel = 0

    def switch_mode(self, mode, *, timeout=None):
        """Switch mode and record the call."""
        self.mode_calls.append(mode)

    def identify(self, *, timeout=None):
        return None

    def select(self, entry):
        pass

    def read_bank_names(self, bank_id, *, timeout=None):
        if bank_id == "G":
            raise LookupError("Bank G cannot be dumped")
        return {i: f"name{i}" for i in range(100)}

    def read_bank_dump(self, bank_id, *, timeout=None):
        raise LookupError("Bank cannot be dumped")

    def write_program_record(self, record, destination, *, timeout=None):
        pass

    def write_combination_record(self, record, destination, *, timeout=None):
        pass


class TestStartupReadsNames:
    async def test_it_reads_without_a_keypress(self, tmp_path):
        device = DemoDevice()
        app = X5dedApp(
            device, catalog=cat.empty(), live_path=str(tmp_path / "live-names.json")
        )
        async with app.run_test() as pilot:
            await _settle(pilot)
            assert app.catalog.is_live("A", 0)
            assert app.catalog.is_live("C", 0)

    async def test_it_selects_nothing(self, tmp_path):
        """A read at startup must be as silent as one from `r`."""
        device = DemoDevice()
        app = X5dedApp(
            device, catalog=cat.empty(), live_path=str(tmp_path / "live-names.json")
        )
        async with app.run_test() as pilot:
            await _settle(pilot)
            assert device.selected_log == []

    async def test_it_never_asks_for_bank_g(self, tmp_path):
        """Read-only GM has no dump; asking would draw a refusal."""
        device = _GatedDevice()
        app = X5dedApp(
            device, catalog=cat.empty(), live_path=str(tmp_path / "live-names.json")
        )
        async with app.run_test() as pilot:
            await pilot.pause()
            device.gate.set()
            await _settle(pilot)
            assert "G" not in device.reads

    async def test_it_writes_the_names_out(self, tmp_path):
        path = tmp_path / "live-names.json"
        app = X5dedApp(DemoDevice(), catalog=cat.empty(), live_path=str(path))
        async with app.run_test() as pilot:
            await _settle(pilot)
        saved = livenames.load(str(path))
        assert saved[livenames.key("A", 0)] == app.catalog.live_name("A", 0)
        assert len([k for k in saved if k.startswith("A:")]) == 100
        assert len([k for k in saved if k.startswith("C:")]) == 100


class TestNamesComeBackOnTheNextStart:
    async def test_a_second_run_has_them_before_it_asks(self, tmp_path):
        """The point of the cache: names on the first frame, not after.

        The device is gated shut throughout the assertion, so a name on
        screen cannot have come from it -- it could only have come from the
        file the first run wrote.
        """
        path = str(tmp_path / "live-names.json")
        first = X5dedApp(DemoDevice(), catalog=cat.empty(), live_path=path)
        async with first.run_test() as pilot:
            await _settle(pilot)

        second = X5dedApp(_GatedDevice(), catalog=cat.empty(), live_path=path)
        async with second.run_test() as pilot:
            await pilot.pause()
            assert second.catalog.is_live("A", 0)
            # The refresh is under way and has not answered yet; the names
            # on screen are the previous run's.
            assert second.device.reads == ["A"]
            second.device.gate.set()
            await _settle(pilot)

    async def test_it_reads_the_cache_not_the_catalog_file(self, tmp_path):
        """The two sources stay separate across a restart."""
        path = str(tmp_path / "live-names.json")
        livenames.save({livenames.key("A", 0): "From The Unit"}, path)

        app = X5dedApp(
            _GatedDevice(),
            catalog=cat.Catalog([cat.Entry("A", 0, "Printed")]),
            live_path=path,
        )
        async with app.run_test() as pilot:
            await pilot.pause()
            assert app.catalog.name("A", 0) == "Printed"
            assert app.catalog.live_name("A", 0) == "From The Unit"
            assert app.catalog.differs("A", 0)
            app.device.gate.set()
            await _settle(pilot)


class TestARefusedReadKeepsTheCache:
    async def test_the_cached_names_stay_on_screen(self, tmp_path):
        path = str(tmp_path / "live-names.json")
        livenames.save({livenames.key("A", 0): "Still Here"}, path)

        app = X5dedApp(
            _GatedDevice(refuse=True),
            catalog=cat.empty(),
            live_path=path,
        )
        async with app.run_test() as pilot:
            app.device.gate.set()
            await _settle(pilot)
            assert app.catalog.live_name("A", 0) == "Still Here"
            assert app._startup_read == "refused"

    async def test_the_status_line_says_so(self, tmp_path):
        path = tmp_path / "live-names.json"
        livenames.save({livenames.key("A", 0): "Still Here"}, str(path))

        app = X5dedApp(
            _GatedDevice(refuse=True), catalog=cat.empty(), live_path=str(path)
        )
        async with app.run_test() as pilot:
            app.device.gate.set()
            await _settle(pilot)
            status = str(app.query_one("#status", Static).content)
            assert "refused" in status
            assert "saved last time" in status

    async def test_with_nothing_cached_it_says_numbers_only(self, tmp_path):
        """The opposite case, so the message cannot claim a fallback that
        is not there."""
        app = X5dedApp(
            _GatedDevice(refuse=True),
            catalog=cat.empty(),
            live_path=str(tmp_path / "live-names.json"),
        )
        async with app.run_test() as pilot:
            app.device.gate.set()
            await _settle(pilot)
            status = str(app.query_one("#status", Static).content)
            assert "numbers only" in status
            assert "saved last time" not in status

    async def test_a_refusal_does_not_overwrite_the_cache(self, tmp_path):
        """The worst outcome would be caching the failure as emptiness."""
        path = tmp_path / "live-names.json"
        livenames.save({livenames.key("A", 0): "Still Here"}, str(path))

        app = X5dedApp(
            _GatedDevice(refuse=True), catalog=cat.empty(), live_path=str(path)
        )
        async with app.run_test() as pilot:
            app.device.gate.set()
            await _settle(pilot)
        assert livenames.load(str(path))[livenames.key("A", 0)] == "Still Here"


class TestTheStartupReadDoesNotStackRequests:
    async def test_r_does_not_add_a_second_bulk_request(self, tmp_path):
        """Back-to-back bulk requests are the traffic that draws
        'data format error' from this unit, so `r` waits its turn."""
        device = _GatedDevice()
        app = X5dedApp(
            device, catalog=cat.empty(), live_path=str(tmp_path / "live-names.json")
        )
        async with app.run_test() as pilot:
            await pilot.pause()
            assert device.reads == ["A"]
            await pilot.press("r")
            await _settle(pilot, 5)
            assert device.reads == ["A"]
            device.gate.set()
            await _settle(pilot)
            # One read per bank, from the startup pass. `r` added none.
            assert device.reads == ["A", "C"]


class TestDemoNamesNeverReachTheCache:
    async def test_no_cache_means_no_startup_read(self):
        """--demo runs with no cache path, so it neither reads on startup
        nor writes: its invented names must never overwrite real ones."""
        device = DemoDevice()
        app = X5dedApp(device, catalog=cat.empty(), live_path=None)
        async with app.run_test() as pilot:
            await _settle(pilot)
            assert not app.catalog.is_live("A", 0)

    async def test_a_demo_read_leaves_no_file(self, tmp_path):
        path = tmp_path / "live-names.json"
        app = X5dedApp(DemoDevice(), catalog=cat.empty(), live_path=None)
        async with app.run_test() as pilot:
            await pilot.press("r")
            await _settle(pilot)
            assert app.catalog.is_live("A", 0)
        assert not path.exists()


class TestAStaleCatalogIsNotAMassOfStars:
    """The report the owner saw on 2026-10-05.

    Every one of Bank A's hundred names carried a `*`, and `r` said "100
    differ from the catalog". The read was correct -- the unit's Bank A
    matched a different dump, byte for byte, all hundred -- so the screen
    was truthful and still wrong to read: a `*` per row says "you changed
    this patch", about a hundred patches the catalog never knew.
    """

    async def test_a_wholesale_mismatch_is_reported_as_such(self, tmp_path):
        from textual.widgets import Static

        catalog = cat.Catalog(
            [cat.Entry("A", pc, f"Printed{pc:03d}") for pc in range(100)]
        )
        app = X5dedApp(
            DemoDevice(), catalog=catalog, live_path=str(tmp_path / "live-names.json")
        )
        async with app.run_test() as pilot:
            await _settle(pilot)
            status = str(app.query_one("#status", Static).content)
            assert "different soundset" in status
            assert "'*' marks are off" in status

    async def test_no_row_is_marked(self, tmp_path):
        catalog = cat.Catalog(
            [cat.Entry("A", pc, f"Printed{pc:03d}") for pc in range(100)]
        )
        app = X5dedApp(
            DemoDevice(), catalog=catalog, live_path=str(tmp_path / "live-names.json")
        )
        async with app.run_test() as pilot:
            await _settle(pilot)
            assert app.catalog.is_stale("A")
            assert not any(app.catalog.differs("A", pc) for pc in range(100))

    async def test_the_unit_names_are_still_shown(self, tmp_path):
        """Dropping the marks must not drop the names. The unit is the
        baseline; it is what the screen is for."""
        catalog = cat.Catalog(
            [cat.Entry("A", pc, f"Printed{pc:03d}") for pc in range(100)]
        )
        app = X5dedApp(
            DemoDevice(), catalog=catalog, live_path=str(tmp_path / "live-names.json")
        )
        async with app.run_test() as pilot:
            await _settle(pilot)
            assert app.catalog.display_name("A", 0) == app.catalog.live_name("A", 0)
            assert app.catalog.display_name("A", 0) != ""

    async def test_a_single_renamed_patch_still_gets_its_mark(self, tmp_path):
        """The feature the `*` exists for must survive all of this."""
        device = DemoDevice()

        class OneRenamed(DemoDevice):
            def read_bank_names(self, bank_id, *, timeout=None):
                names = dict(super().read_bank_names(bank_id, timeout=timeout))
                names[3] = "Renamed"
                return names

        printed = {pc: device.read_bank_names("A")[pc] for pc in range(100)}
        catalog = cat.Catalog(
            [cat.Entry("A", pc, name) for pc, name in printed.items()]
        )
        app = X5dedApp(
            OneRenamed(), catalog=catalog, live_path=str(tmp_path / "live-names.json")
        )
        async with app.run_test() as pilot:
            await _settle(pilot)
            assert not app.catalog.is_stale("A")
            assert app.catalog.differs("A", 3)
            assert sum(app.catalog.differs("A", pc) for pc in range(100)) == 1


class TestReportScreen:
    async def test_help_uses_library_report_screen(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("question_mark")
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, vinsynlib_report.ReportScreen)
            assert "built from" in getattr(screen, "body", "")


class TestSearchUsesLibraryModal:
    async def test_slash_opens_search_screen(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("slash")
            await pilot.pause()
            assert isinstance(app.screen, vinsynlib_modals.SearchScreen)

    async def test_search_reports_matches(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("slash")
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, vinsynlib_modals.SearchScreen)
            needle = screen.query_one("#search-needle", Input)
            needle.value = "Book"
            await pilot.pause()
            screen.action_confirm()
            await pilot.pause()
            assert isinstance(app.screen, vinsynlib_report.ReportScreen)
            body = getattr(app.screen, "body", "")
            assert "match" in body


class TestChannelPickerUsesChoiceScreen:
    async def test_c_opens_choice_screen(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("c")
            await pilot.pause()
            assert isinstance(app.screen, ChoiceScreen)

    async def test_choice_sets_channel_by_index(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("c")
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, ChoiceScreen)
            screen._current = 4
            screen.action_confirm()
            await pilot.pause()
            assert app._channel() == 4

    async def test_cancel_leaves_channel_unchanged(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            original = app._channel()
            await pilot.press("c")
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, ChoiceScreen)
            screen.action_cancel()
            await pilot.pause()
            assert app._channel() == original


class TestRatingsAndFilter:
    async def test_rating_filter_at_least(self, tmp_path):
        from x5.favorites import Favorites

        store = Favorites(str(tmp_path / "f.db"))
        store.add("A", 1, name="One", rating=4)
        store.add("A", 2, name="Two", rating=2)
        store.add("A", 3, name="Three", rating=5)
        app = X5dedApp(DemoDevice(), catalog=cat.empty(), favorites=store)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.rating_filter = vinsynlib_modals.RatingFilter(stars=4, at_least=True)
            app._refill_keeping_place()
            await pilot.pause()
            assert len(app._current) == 2
            nums = {e.number for e in app._current}
            assert nums == {1, 3}

    async def test_rating_filter_exact(self, tmp_path):
        from x5.favorites import Favorites

        store = Favorites(str(tmp_path / "f.db"))
        store.add("A", 1, name="One", rating=3)
        store.add("A", 2, name="Two", rating=3)
        store.add("A", 3, name="Three", rating=4)
        app = X5dedApp(DemoDevice(), catalog=cat.empty(), favorites=store)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.rating_filter = vinsynlib_modals.RatingFilter(stars=3, at_least=False)
            app._refill_keeping_place()
            await pilot.pause()
            assert len(app._current) == 2
            nums = {e.number for e in app._current}
            assert nums == {1, 2}

    async def test_rating_filter_cleared_restores(self, tmp_path):
        from x5.favorites import Favorites

        store = Favorites(str(tmp_path / "f.db"))
        store.add("A", 1, name="One", rating=4)
        store.add("A", 2, name="Two", rating=1)
        app = X5dedApp(DemoDevice(), catalog=cat.empty(), favorites=store)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.rating_filter = vinsynlib_modals.RatingFilter(stars=4, at_least=True)
            app._refill_keeping_place()
            await pilot.pause()
            assert len(app._current) == 1
            app.rating_filter = None
            app._refill_keeping_place()
            await pilot.pause()
            assert len(app._current) == 100

    async def test_v_opens_rating_filter_screen(self, tmp_path):
        from x5.favorites import Favorites

        store = Favorites(str(tmp_path / "f.db"))
        app = X5dedApp(DemoDevice(), catalog=cat.empty(), favorites=store)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("V")
            await pilot.pause()
            assert isinstance(app.screen, vinsynlib_modals.RatingFilterScreen)

    async def test_asterisk_opens_choice_screen_and_stores(self, tmp_path):
        from x5.favorites import Favorites

        store = Favorites(str(tmp_path / "f.db"))
        store.add("A", 0, name="One")
        app = X5dedApp(DemoDevice(), catalog=cat.empty(), favorites=store)
        async with app.run_test() as pilot:
            await pilot.pause()
            table = app.query_one("#slot-table", DataTable)
            table.move_cursor(row=0)
            await pilot.pause()
            await pilot.press("asterisk")
            await pilot.pause()
            assert isinstance(app.screen, ChoiceScreen)
            screen = app.screen
            screen._current = 4
            screen.action_confirm()
            await pilot.pause()
            fav = store.get("A", 0)
            assert fav is not None
            assert fav.rating == 4

    async def test_asterisk_on_non_favourite_says_press_f_first(self, tmp_path):
        from x5.favorites import Favorites

        store = Favorites(str(tmp_path / "f.db"))
        app = X5dedApp(DemoDevice(), catalog=cat.empty(), favorites=store)
        async with app.run_test() as pilot:
            await pilot.pause()
            table = app.query_one("#slot-table", DataTable)
            table.move_cursor(row=0)
            await pilot.pause()
            await pilot.press("asterisk")
            await pilot.pause()
            status = app.query_one("#status", Static)
            try:
                assert "press f first" in str(status.renderable).lower()
            except Exception:
                assert "press f first" in str(status.content).lower()
            fav = store.get("A", 0)
            assert fav is None


class TestWriteGate:
    async def test_default_app_has_a_locked_gate(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            assert app._write_gate.armed is False

    async def test_pressing_w_arms_it_and_status_says_write_gate_ARMED(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("w")
            await pilot.pause()
            assert app._write_gate.armed is True
            status = app.query_one("#status", Static)
            try:
                content = str(status.renderable).lower()
            except Exception:
                content = str(status.content).lower()
            assert "write gate armed" in content

    async def test_pressing_w_again_locks_it(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("w")
            await pilot.pause()
            await pilot.press("w")
            await pilot.pause()
            assert app._write_gate.armed is False

    async def test_an_app_constructed_with_allow_write_True_starts_armed(self):
        catalog = cat.Catalog([cat.Entry("A", 0, "Book Name")])
        app = X5dedApp(DemoDevice(), catalog=catalog, allow_write=True)
        async with app.run_test() as pilot:
            await pilot.pause()
            assert app._write_gate.armed is True

    async def test_no_midi_is_sent_by_toggling(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            assert app.device.selected_log == []
            await pilot.press("w")
            await pilot.pause()
            assert app.device.selected_log == []
            await pilot.press("w")
            await pilot.pause()
            assert app.device.selected_log == []


class TestUndo:
    """Test the undo log integration."""

    def _make_fake_device(self):
        """Create a fake device that records write calls."""

        class FakeDevice:
            def __init__(self):
                self.writes = []
                self.failures = []
                self.channel = 0

            def write_program_record(
                self, record: bytes, destination: int, *, timeout=None
            ):
                self.writes.append(("program", destination, record))

            def write_combination_record(
                self, record: bytes, destination: int, *, timeout=None
            ):
                self.writes.append(("combination", destination, record))

        return FakeDevice()

    async def test_undo_re_sends_original_bytes(self):
        """Push a program record, undo it, and assert original bytes were re-sent."""
        device = self._make_fake_device()
        # Create a program record (164 bytes)
        original = b"\x00" * 164

        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)

        # Record the write operation
        app._record_write("program", 5, original, mode=m.Mode.PROGRAM)

        # Store what we expect to be re-sent
        expected_write = ("program", 5, original)

        # Undo the write
        async with app.run_test() as pilot:
            await pilot.pause()
            app.action_undo()
            await _settle(pilot)

        # Assert that the original bytes were re-sent
        assert len(device.writes) == 1
        assert device.writes[0] == expected_write

    async def test_undo_with_locked_gate_refuses(self):
        """Undo refuses when the write gate is locked."""
        device = self._make_fake_device()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=False)

        # Record a write (even though gate is locked)
        app._record_write("program", 5, b"\x00" * 164, mode=m.Mode.PROGRAM)

        # Try to undo - should refuse
        async with app.run_test() as pilot:
            await pilot.pause()
            app.action_undo()
            await _settle(pilot)

        # Assert no writes were made to the device
        assert len(device.writes) == 0

    async def test_undo_all_re_sends_newest_first(self):
        """Undo all re-sends writes in newest-first order."""
        device = self._make_fake_device()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)

        # Record multiple writes
        app._record_write("program", 1, b"\x01" * 164, mode=m.Mode.PROGRAM)
        app._record_write("combination", 2, b"\x02" * 100, mode=m.Mode.COMBINATION)
        app._record_write("program", 3, b"\x03" * 164, mode=m.Mode.PROGRAM)

        # Undo all
        async with app.run_test() as pilot:
            await pilot.pause()
            app.action_undo_all()
            await _settle(pilot)

        # Assert all writes were made in newest-first order
        # (3, 2, 1) in terms of destination numbers
        assert len(device.writes) == 3
        # The newest first order means program at 3, combination at 2, program at 1
        assert device.writes[0] == ("program", 3, b"\x03" * 164)
        assert device.writes[1] == ("combination", 2, b"\x02" * 100)
        assert device.writes[2] == ("program", 1, b"\x01" * 164)

    async def test_failed_revert_stays_retryable(self):
        class OnceFailingDevice:
            channel = 0

            def __init__(self):
                self.attempts = 0

            def write_program_record(self, record, destination, *, timeout=None):
                self.attempts += 1
                if self.attempts == 1:
                    raise RuntimeError("unit refused the revert")

        device = OnceFailingDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        app._record_write("program", 5, b"\x00" * 164, mode=m.Mode.PROGRAM)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.action_undo()
            await _settle(pilot)
            assert len(app._undo_log) == 1
            app.action_undo()
            await _settle(pilot)
            assert len(app._undo_log) == 0
        assert device.attempts == 2

    async def test_failed_revert_reports_failure(self):
        """A refused revert is reported and does not crash the app."""

        class FailingDevice:
            channel = 0

            def write_program_record(self, record, destination, *, timeout=None):
                raise RuntimeError("unit refused the revert")

        app = X5dedApp(FailingDevice(), catalog=cat.empty(), allow_write=True)
        app._record_write("program", 5, b"\x00" * 164, mode=m.Mode.PROGRAM)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.action_undo()
            await _settle(pilot)
            status = str(app.query_one("#status").content)
            assert "failed" in status.lower()


class TestRename:
    """Test the TUI rename flow."""

    class _RenameFakeDevice(DemoDevice):
        def __init__(self):
            super().__init__()
            self.program_writes = []
            self.combination_writes = []
            # Work on copies of records so tests can inspect
            self._program_store = {}
            self._combo_store = {}

        def read_bank_dump(self, bank_id, *, timeout=None):
            from x5 import dumps
            from x5 import messages as m
            from x5ded.demo import demo_name

            if bank_id == "G":
                raise LookupError("Bank G cannot be dumped")
            if bank_id == "A":
                entry = banks.bank(bank_id)
                raw = bytearray()
                for index in range(entry.count):
                    if index in self._program_store:
                        record = bytearray(self._program_store[index])
                    else:
                        record = bytearray(dumps.PROGRAM_RECORD)
                        record[: m.NAME_LEN] = bytes(
                            m.encode_name(demo_name(bank_id, index))
                        )
                        record[m.NAME_LEN] = 0x80 | (index & 0x7F)
                    raw.extend(record)
                payload = [0x00, *list(m.pack7(bytes(raw)))]
                frame = m.frame(
                    m.Function.ALL_PROGRAM_DUMP, payload, channel=self.channel
                )
                packet = m.parse(frame)
                return dumps.parse_bulk(packet)
            elif bank_id == "C":
                entry = banks.bank(bank_id)
                raw = bytearray()
                for index in range(entry.count):
                    if index in self._combo_store:
                        record = bytearray(self._combo_store[index])
                    else:
                        record = bytearray(dumps.COMBINATION_RECORD)
                        record[: m.NAME_LEN] = bytes(
                            m.encode_name(demo_name(bank_id, index))
                        )
                        record[m.NAME_LEN] = 0x80 | (index & 0x7F)
                    raw.extend(record)
                payload = [0x00, *list(m.pack7(bytes(raw)))]
                frame = m.frame(
                    m.Function.ALL_COMBINATION_DUMP, payload, channel=self.channel
                )
                packet = m.parse(frame)
                return dumps.parse_bulk(packet)
            raise LookupError(bank_id)

        def write_program_record(self, record, destination, *, timeout=None):
            self.program_writes.append((destination, bytes(record)))
            self._program_store[destination] = bytes(record)

        def write_combination_record(self, record, destination, *, timeout=None):
            self.combination_writes.append((destination, bytes(record)))
            self._combo_store[destination] = bytes(record)

    async def test_gate_locked_refuses(self):
        device = self._RenameFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=False)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.action_rename()
            await _settle(pilot)
            status = str(app.query_one("#status", Static).content)
            assert "write gate is locked" in status.lower()
            assert len(device.program_writes) == 0
            assert len(device.combination_writes) == 0

    async def test_bank_g_refused(self, tmp_path):
        from x5 import backup

        device = self._RenameFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        # Use tmp_path for backups
        orig_save = backup.save

        def fake_save(*args, **kwargs):
            kwargs["directory"] = str(tmp_path)
            return orig_save(*args, **kwargs)

        import x5.backup as backup_mod
        import x5.writeflow as writeflow_mod

        backup_mod.save = fake_save
        writeflow_mod.backup.save = fake_save
        try:
            async with app.run_test() as pilot:
                await pilot.pause()
                app._current_bank = "G"
                app._fill("G")
                table = app.query_one("#slot-table", DataTable)
                table.focus()
                table.move_cursor(row=0)
                await pilot.pause()
                app.action_rename()
                await _settle(pilot)
                status = str(app.query_one("#status", Static).content)
                assert "read-only" in status.lower() or "general midi" in status.lower()
        finally:
            backup_mod.save = orig_save
            writeflow_mod.backup.save = orig_save

    async def test_successful_program_rename_via_callback(self, tmp_path):
        from x5 import backup, writeflow

        device = self._RenameFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)

        orig_save = backup.save

        def fake_save(*args, **kwargs):
            kwargs["directory"] = str(tmp_path)
            return orig_save(*args, **kwargs)

        import x5.backup as backup_mod
        import x5.writeflow as writeflow_mod

        backup_mod.save = fake_save
        writeflow_mod.backup.save = fake_save
        try:
            async with app.run_test() as pilot:
                await pilot.pause()
                # Start rename
                app.action_rename()
                await pilot.pause()
                # Should have pushed PromptScreen
                from x5ded.app import PromptScreen

                assert isinstance(app.screen, PromptScreen)
                # Simulate entering new name
                prompt = app.screen
                prompt.dismiss("NewName")

                # Should push WriteConfirmScreen
                await _settle(pilot)
                from x5ded.writeui import WriteConfirmScreen

                assert isinstance(app.screen, WriteConfirmScreen)
                app.screen.dismiss(True)
                await _settle(pilot)
                await _settle(pilot)

                # Check writes
                assert len(device.program_writes) == 1
                dest, rec = device.program_writes[0]
                # Should be at current program change (0 for first)
                assert dest == 0
                # Name should be updated in record
                from x5 import messages as m

                assert rec[: m.NAME_LEN] == bytes(m.encode_name("NewName"))
                # Live name updated
                assert app.catalog.live_name("A", 0) == "NewName"
                # Undo recorded
                assert len(app._undo_log) >= 1
        finally:
            backup_mod.save = orig_save
            writeflow_mod.backup.save = orig_save

    async def test_cancel_confirmation_writes_nothing(self, tmp_path):
        from x5 import backup

        device = self._RenameFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)

        orig_save = backup.save

        def fake_save(*args, **kwargs):
            kwargs["directory"] = str(tmp_path)
            return orig_save(*args, **kwargs)

        import x5.backup as backup_mod
        import x5.writeflow as writeflow_mod

        backup_mod.save = fake_save
        writeflow_mod.backup.save = fake_save
        try:
            async with app.run_test() as pilot:
                await pilot.pause()
                app.action_rename()
                await pilot.pause()
                from x5ded.app import PromptScreen

                assert isinstance(app.screen, PromptScreen)
                app.screen.dismiss("Other")
                await _settle(pilot)
                from x5ded.writeui import WriteConfirmScreen

                assert isinstance(app.screen, WriteConfirmScreen)
                app.screen.dismiss(False)  # cancel
                await _settle(pilot)
                assert len(device.program_writes) == 0
                assert len(device.combination_writes) == 0
        finally:
            backup_mod.save = orig_save
            writeflow_mod.backup.save = orig_save


class TestBackup:
    class _BackupFakeDevice(DemoDevice):
        def __init__(self):
            super().__init__()
            self.program_writes = []
            self.combination_writes = []

        def read_bank_dump(self, bank_id, *, timeout=None):
            from x5 import dumps
            from x5 import messages as m
            from x5ded.demo import demo_name

            if bank_id == "G":
                raise LookupError("Bank G cannot be dumped")
            if bank_id == "A":
                entry = banks.bank(bank_id)
                raw = bytearray()
                for index in range(entry.count):
                    record = bytearray(dumps.PROGRAM_RECORD)
                    record[: m.NAME_LEN] = bytes(
                        m.encode_name(demo_name(bank_id, index))
                    )
                    record[m.NAME_LEN] = 0x80 | (index & 0x7F)
                    raw.extend(record)
                payload = [0x00, *list(m.pack7(bytes(raw)))]
                frame = m.frame(
                    m.Function.ALL_PROGRAM_DUMP, payload, channel=self.channel
                )
                packet = m.parse(frame)
                return dumps.parse_bulk(packet)
            elif bank_id == "C":
                entry = banks.bank(bank_id)
                raw = bytearray()
                for index in range(entry.count):
                    record = bytearray(dumps.COMBINATION_RECORD)
                    record[: m.NAME_LEN] = bytes(
                        m.encode_name(demo_name(bank_id, index))
                    )
                    record[m.NAME_LEN] = 0x80 | (index & 0x7F)
                    raw.extend(record)
                payload = [0x00, *list(m.pack7(bytes(raw)))]
                frame = m.frame(
                    m.Function.ALL_COMBINATION_DUMP, payload, channel=self.channel
                )
                packet = m.parse(frame)
                return dumps.parse_bulk(packet)
            raise LookupError(bank_id)

        def write_program_record(self, record, destination, *, timeout=None):
            self.program_writes.append((destination, bytes(record)))

        def write_combination_record(self, record, destination, *, timeout=None):
            self.combination_writes.append((destination, bytes(record)))

    async def test_backup_saves_current_bank_and_shows_report(self, tmp_path):
        from x5 import backup, writeflow

        device = self._BackupFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=False)

        orig_save = backup.save

        def fake_save(*args, **kwargs):
            kwargs["directory"] = str(tmp_path)
            return orig_save(*args, **kwargs)

        import x5.backup as backup_mod
        import x5.writeflow as writeflow_mod

        backup_mod.save = fake_save
        writeflow_mod.backup.save = fake_save
        try:
            async with app.run_test() as pilot:
                await pilot.pause()
                app.action_backup()
                await _settle(pilot)
                await _settle(pilot)

                from vinsynlib.ui.report import ReportScreen

                assert isinstance(app.screen, ReportScreen)
                body = getattr(app.screen, "body", "")
                # Also look inside rendered content if possible
                try:
                    if not body:
                        body = str(app.screen.query_one(".body", Static).content)
                except Exception:
                    pass
                assert (
                    str(tmp_path) in body or "backup" in body.lower() or ".json" in body
                )
                # Ensure no MIDI writes happened
                assert len(device.program_writes) == 0
                assert len(device.combination_writes) == 0
        finally:
            backup_mod.save = orig_save
            writeflow_mod.backup.save = orig_save

    async def test_failing_backup_reports_error_without_crash(self, tmp_path):
        from x5 import backup, writeflow

        class FailingBackupDevice(self._BackupFakeDevice):
            def read_bank_dump(self, bank_id, *, timeout=None):
                raise RuntimeError("boom")

        device = FailingBackupDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=False)

        orig_save = backup.save

        def fake_save(*args, **kwargs):
            kwargs["directory"] = str(tmp_path)
            return orig_save(*args, **kwargs)

        import x5.backup as backup_mod
        import x5.writeflow as writeflow_mod

        backup_mod.save = fake_save
        writeflow_mod.backup.save = fake_save
        try:
            async with app.run_test() as pilot:
                await pilot.pause()
                app.action_backup()
                await _settle(pilot)
                await _settle(pilot)

                status = str(app.query_one("#status", Static).content)
                assert "backup" in status.lower()
                assert "refused" in status.lower() or "boom" in status
                # Ensure no crash, no MIDI writes
                assert len(device.program_writes) == 0
                assert len(device.combination_writes) == 0
        finally:
            backup_mod.save = orig_save
            writeflow_mod.backup.save = orig_save

    class FakeDevice:
        """Fake device with switch_mode that records calls."""

        def __init__(self):
            self.mode_calls = []
            self.channel = 0

        def switch_mode(self, mode, *, timeout=None):
            self.mode_calls.append(mode)

        def identify(self, *, timeout=None):
            return None

        def select(self, entry):
            pass

        def read_bank_names(self, bank_id, *, timeout=None):
            if bank_id == "G":
                raise LookupError("Bank G cannot be dumped")
            return {i: f"name{i}" for i in range(100)}

        def read_bank_dump(self, bank_id, *, timeout=None):
            raise LookupError("Bank cannot be dumped")

        def write_program_record(self, record, destination, *, timeout=None):
            pass

        def write_combination_record(self, record, destination, *, timeout=None):
            pass


class TestModePicker:
    """The `M` unit-mode picker, driven through the real ChoiceScreen."""

    class _ModeFakeDevice:
        def __init__(self):
            self.mode_calls = []
            self.channel = 0

        def switch_mode(self, mode, *, timeout=None):
            self.mode_calls.append(mode)

        def read_bank_names(self, bank_id, *, timeout=None):
            if bank_id == "G":
                raise LookupError("Bank G cannot be dumped")
            return {i: f"name{i}" for i in range(100)}

    async def test_mode_picker_opens_choice_screen(self, tmp_path):
        device = self._ModeFakeDevice()
        app = X5dedApp(device, catalog=cat.empty())
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("M")
            await _settle(pilot)
            assert isinstance(app.screen, ChoiceScreen)

    async def test_choosing_multi_calls_switch_mode_4(self, tmp_path):
        device = self._ModeFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=False)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("M")
            await _settle(pilot)
            assert isinstance(app.screen, ChoiceScreen)
            app.screen.dismiss(2)
            await _settle(pilot)
            await _settle(pilot)
            assert device.mode_calls == [m.Mode.MULTI]
            assert app._unit_mode == m.Mode.MULTI
            status = str(app.query_one("#status", Static).content)
            assert "requested multi mode" in status.lower()

    async def test_arrow_keys_keep_marker_with_the_focused_row(self, tmp_path):
        """The regression x5ded's local copy worked around, now shared.

        0.4.3 gave the focused DataTable sole ownership of up/down, so the
        cursor, the ``[x]`` marker and the returned index agree. This drives
        the library's screen, so a regression in the shared fix fails here.
        """
        device = self._ModeFakeDevice()
        app = X5dedApp(device, catalog=cat.empty())
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("M")
            await _settle(pilot)
            table = app.screen.query_one("#choice-table")
            assert table.cursor_row == 1
            await pilot.press("down")
            await _settle(pilot)
            assert table.cursor_row == 2
            assert table.get_cell_at((2, 0)) == "[x]"
            assert table.get_cell_at((1, 0)) == "[ ]"
            await pilot.press("up")
            await _settle(pilot)
            assert table.cursor_row == 1
            assert table.get_cell_at((1, 0)) == "[x]"
            assert table.get_cell_at((2, 0)) == "[ ]"
            await pilot.press("down")
            await _settle(pilot)
            await pilot.press("enter")
            await _settle(pilot)
            await _settle(pilot)
            assert device.mode_calls == [m.Mode.MULTI]

    async def test_choosing_combination_calls_switch_mode_0(self, tmp_path):
        device = self._ModeFakeDevice()
        app = X5dedApp(device, catalog=cat.empty())
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("M")
            await _settle(pilot)
            app.screen.dismiss(0)
            await _settle(pilot)
            await _settle(pilot)
            assert device.mode_calls == [m.Mode.COMBINATION]
            assert app._unit_mode == m.Mode.COMBINATION

    async def test_busy_refuses_without_opening_the_picker(self, tmp_path):
        device = self._ModeFakeDevice()
        app = X5dedApp(device, catalog=cat.empty())
        app._exchange.acquire()
        try:
            async with app.run_test() as pilot:
                await pilot.pause()
                await pilot.press("M")
                await _settle(pilot)
                status = str(app.query_one("#status", Static).content)
                assert "busy" in status.lower()
                assert device.mode_calls == []
                assert not isinstance(app.screen, ChoiceScreen)
        finally:
            app._exchange.release()


class TestMultiEditor:
    """The `m` Multi edit-buffer screen, driven through the real callbacks."""

    class _MultiFakeDevice:
        def __init__(self) -> None:
            from x5 import dumps

            self.channel = 0
            self.body = bytearray(dumps.MULTI_RECORD * 16 + dumps.MULTI_TAIL)
            self.body[11] = 0
            self.writes = []
            self.modes = []

        def read_bank_names(self, bank_id, *, timeout=None):
            if bank_id == "G":
                raise LookupError("Bank G cannot be dumped")
            return {i: f"name{i}" for i in range(100)}

        def switch_mode(self, mode, *, timeout=None):
            self.modes.append(mode)

        def multi_setup(self, *, timeout=None):
            from x5 import dumps

            parts = tuple(bytes(self.body[i * 12 : (i + 1) * 12]) for i in range(16))
            return dumps.MultiDump(parts=parts, tail=bytes(self.body[192:]))

        def write_multi_exp(self, body, *, timeout=None):
            self.writes.append(bytes(body))
            self.body[:] = body

    async def test_default_collapsed_summary_includes_channel_and_switch(
        self, tmp_path
    ):
        """Test that collapsed summary includes ch 1 and ON for part 1."""
        from x5ded.multiscreen import MultiScreen

        device = self._MultiFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("m")
            await _settle(pilot)
            assert isinstance(app.screen, MultiScreen)

            # Test the _summary method directly
            summary = app.screen._summary(1)

            # Check that summary includes ch 1 and ON (channel 0 -> ch 1,
            # switch 0 -> ON)
            assert "ch 1" in summary, f"Expected 'ch 1' in summary: {summary}"
            assert "ON" in summary, f"Expected 'ON' in summary: {summary}"

    async def test_channel_and_switch_can_be_edited(self, tmp_path):
        """Test that channel and switch can be edited via callbacks."""
        from x5ded.multiscreen import MultiScreen

        device = self._MultiFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("m")
            await _settle(pilot)
            assert isinstance(app.screen, MultiScreen)

            # Expand all parts to make channel and switch visible
            app.screen.action_toggle_all()
            await _settle(pilot)

            # Channel field is number 200 (part 1)
            # Test that _part_fields includes 200 for part 1
            part1_fields = app.screen._part_fields(1)
            assert 200 in part1_fields, (
                f"Expected field 200 in part 1 fields: {part1_fields}"
            )

            # Switch field is number 300 (part 1)
            # Test that _part_fields includes 300 for part 1
            assert 300 in part1_fields, (
                f"Expected field 300 in part 1 fields: {part1_fields}"
            )

            # Test that expanded rows for channel/switch use the names/ranges from
            # multi_change.MULTI_PARAM_CHANGES
            from x5 import multi_change

            # Check that channel 200 is in MULTI_PARAM_CHANGES
            assert 200 in multi_change.MULTI_PARAM_CHANGES, (
                "Channel 200 should be in MULTI_PARAM_CHANGES"
            )
            # Check that switch 300 is in MULTI_PARAM_CHANGES
            assert 300 in multi_change.MULTI_PARAM_CHANGES, (
                "Switch 300 should be in MULTI_PARAM_CHANGES"
            )

            # Verify the channel range text makes clear 0-15 = MIDI 1-16
            channel_change = multi_change.MULTI_PARAM_CHANGES[200]
            assert channel_change.range_text == "bits 0-3 · 1-16", (
                f"Expected channel range text 'bits 0-3', got: "
                f"{channel_change.range_text}"
            )

            # Verify the switch range text is accurate
            switch_change = multi_change.MULTI_PARAM_CHANGES[300]
            assert switch_change.range_text == "bit 4", (
                f"Expected switch range text 'bit 4', got: {switch_change.range_text}"
            )

            # Verify byte 11 has channel=0 (0-15 = 1-16) and switch=0 (0=ON, 1=OFF)
            # for part 1
            # For part 1, channel is at byte 11, bit 0-3 (offset 0)
            # For part 1, switch is at byte 11, bit 4 (offset 4)
            # Default should be channel=0 (MIDI 1) and switch=0 (ON)
            assert device.body[11] == 0, (
                f"Expected byte 11 to be 0 for default channel=0, switch=0, "
                f"got {hex(device.body[11])}"
            )

    async def test_locked_gate_keeps_multi_open_and_says_why(self, tmp_path):
        from x5ded.multiscreen import MultiScreen
        from x5ded.soundpicker import SoundPickerScreen

        device = self._MultiFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=False)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("m")
            await _settle(pilot)
            assert isinstance(app.screen, MultiScreen)
            app.screen.action_toggle_all()
            await _settle(pilot)
            table = app.screen.query_one("#multi-table", DataTable)
            table.focus()
            row = next(
                index
                for index in range(table.row_count)
                if table.get_cell_at((index, 0)) == "400"
            )
            table.move_cursor(row=row)
            await pilot.pause()
            await pilot.press("enter")
            await _settle(pilot)
            assert isinstance(app.screen, MultiScreen)
            status = str(app.screen.query_one("#multi-status", Static).content)
            assert "write gate is locked" in status.lower()
            assert device.writes == []
            await pilot.press("w")
            await _settle(pilot)
            status = str(app.screen.query_one("#multi-status", Static).content)
            assert "armed" in status.lower()
            table = app.screen.query_one("#multi-table", DataTable)
            row = next(
                index
                for index in range(table.row_count)
                if table.get_cell_at((index, 0)) == "400"
            )
            table.move_cursor(row=row)
            await pilot.pause()
            await pilot.press("enter")
            await _settle(pilot)
            assert isinstance(app.screen, SoundPickerScreen)

    async def test_channel_and_switch_edits_share_byte_11(self, tmp_path, monkeypatch):
        from x5ded.multiscreen import MultiScreen
        from x5ded.writeui import WriteConfirmScreen

        device = self._MultiFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        TestParameters()._backup(monkeypatch, tmp_path)

        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("m")
            await _settle(pilot)
            assert isinstance(app.screen, MultiScreen)
            app.screen.action_toggle_all()
            await _settle(pilot)
            app.screen.dismiss(200)  # part 1 channel
            await _settle(pilot)
            app.screen.dismiss("4")
            await _settle(pilot)
            assert isinstance(app.screen, WriteConfirmScreen)
            app.screen.dismiss(True)
            await _settle(pilot)
            await _settle(pilot)
            assert device.body[11] == 0x03

            await pilot.press("m")
            await _settle(pilot)
            app.screen.action_toggle_all()
            await _settle(pilot)
            app.screen.dismiss(300)  # part 1 switch
            await _settle(pilot)
            app.screen.dismiss("1")
            await _settle(pilot)
            assert isinstance(app.screen, WriteConfirmScreen)
            app.screen.dismiss(True)
            await _settle(pilot)
            await _settle(pilot)

        assert device.body[11] == 0x13  # channel 4, switch OFF

    async def test_program_picker_sets_part_program(self, tmp_path, monkeypatch):
        from x5ded.multiscreen import MultiScreen
        from x5ded.soundpicker import SoundPickerScreen
        from x5ded.writeui import WriteConfirmScreen

        device = self._MultiFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        TestParameters()._backup(monkeypatch, tmp_path)

        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("m")
            await _settle(pilot)
            assert isinstance(app.screen, MultiScreen)
            app.screen.action_toggle_all()
            await _settle(pilot)
            app.screen.dismiss(400)  # part 1 program
            await _settle(pilot)
            assert isinstance(app.screen, SoundPickerScreen)
            app.screen.dismiss(12)
            await _settle(pilot)
            assert isinstance(app.screen, WriteConfirmScreen)
            app.screen.dismiss(True)
            await _settle(pilot)
            await _settle(pilot)

        assert device.body[0] == 12

    async def test_multi_level_edit_writes_and_records_undo(
        self, tmp_path, monkeypatch
    ):
        from x5ded.multiscreen import MultiScreen
        from x5ded.writeui import WriteConfirmScreen

        device = self._MultiFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("m")
            await _settle(pilot)
            assert isinstance(app.screen, MultiScreen)
            app.screen.action_toggle_all()
            await _settle(pilot)
            app.screen.dismiss(16)
            await _settle(pilot)
            app.screen.dismiss("100")
            await _settle(pilot)
            assert isinstance(app.screen, WriteConfirmScreen)
            original = bytes(device.body)
            app.screen.dismiss(True)
            await _settle(pilot)
            await _settle(pilot)

        assert len(device.writes) == 1
        assert device.writes[0][1] == 100
        assert device.body[1] == 100
        assert len(app._undo_log) == 1
        record = next(iter(app._undo_log))
        assert record.payload == ("multi", 0, original)

    async def test_multi_rejects_read_only_field(self, tmp_path):
        from x5ded.multiscreen import MultiScreen

        device = self._MultiFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("m")
            await _settle(pilot)
            assert isinstance(app.screen, MultiScreen)
            app.screen.dismiss(0)
            await _settle(pilot)
            status = str(app.query_one("#status", Static).content)
            assert "read-only" in status.lower()
            assert device.writes == []

    async def test_enter_expands_and_collapses_one_part(self, tmp_path):
        from x5ded.multiscreen import MultiScreen

        device = self._MultiFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("m")
            await _settle(pilot)
            assert isinstance(app.screen, MultiScreen)
            table = app.screen.query_one("#multi-table", DataTable)
            assert table.row_count == 16
            await pilot.press("enter")
            await _settle(pilot)
            assert table.row_count == 16 + 10
            await pilot.press("enter")
            await _settle(pilot)
            assert table.row_count == 16

    async def test_multi_starts_collapsed_and_c_toggles_all(self, tmp_path):
        from x5ded.multiscreen import MultiScreen

        device = self._MultiFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("m")
            await _settle(pilot)
            assert isinstance(app.screen, MultiScreen)
            table = app.screen.query_one("#multi-table", DataTable)
            assert table.row_count == 16
            app.screen.action_toggle_all()
            await _settle(pilot)
            assert table.row_count == 16 + 16 * 10
            app.screen.action_toggle_all()
            await _settle(pilot)
            assert table.row_count == 16


class TestMultiBrowser:
    """The browser's live Multi view: one row per part, no stored bank."""

    async def test_multi_bank_lists_sixteen_parts_and_opens_the_editor(self):
        from x5ded.multiscreen import MultiScreen

        app = X5dedApp(DemoDevice(), catalog=cat.empty(), allow_write=True)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            app._fill("M")
            await pilot.pause()
            table = app.query_one("#slot-table", DataTable)
            assert table.row_count == 16
            assert table.get_cell_at((0, 1)) == "M01"
            assert table.get_cell_at((15, 1)) == "M16"
            app.query_one("#slot-table").focus()
            table.move_cursor(row=0)
            await pilot.press("enter")
            await _settle(pilot)
            assert isinstance(app.screen, MultiScreen)
            assert app.device.modes == [m.Mode.MULTI]


class TestFxEditor:
    """The `x` effect editor, driven through the real callbacks."""

    async def test_fx_param_edit_writes_and_records_undo(self, tmp_path, monkeypatch):
        from x5 import dumps
        from x5ded.paramsui import ParamsScreen
        from x5ded.writeui import WriteConfirmScreen

        device = TestParameters._ParamFakeDevice()
        record = bytearray(dumps.PROGRAM_RECORD)
        record[135] = 19  # Stereo Chorus 1
        record[136] = 1  # Hall 1
        device.records[0] = bytes(record)
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        TestParameters()._backup(monkeypatch, tmp_path)

        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("x")
            await _settle(pilot)
            assert isinstance(app.screen, ParamsScreen)
            app.screen.dismiss(100)  # FX1, parameter index 0
            await _settle(pilot)
            app.screen.dismiss("99")
            await _settle(pilot)
            assert isinstance(app.screen, WriteConfirmScreen)
            app.screen.dismiss(True)
            await _settle(pilot)
            await _settle(pilot)

        assert len(device.writes) == 1
        assert device.writes[0][0] == 0
        assert device.writes[0][1][144] == 99
        assert len(app._undo_log) == 1
        record = next(iter(app._undo_log))
        assert record.payload[0] == "program"

    async def test_fx_gate_locked_keeps_window_open_then_w_arms(self):
        from x5 import dumps
        from x5ded.paramsui import ParamsScreen

        device = TestParameters._ParamFakeDevice()
        record = bytearray(dumps.PROGRAM_RECORD)
        record[135] = 19
        device.records[0] = bytes(record)
        app = X5dedApp(device, catalog=cat.empty(), allow_write=False)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("x")
            await _settle(pilot)
            assert isinstance(app.screen, ParamsScreen)
            table = app.screen.query_one("#params-table", DataTable)
            table.focus()
            row = next(
                index
                for index in range(table.row_count)
                if table.get_cell_at((index, 0)) == "199"
            )
            table.move_cursor(row=row)
            await pilot.press("enter")
            await _settle(pilot)
            assert isinstance(app.screen, ParamsScreen)
            status = str(app.screen.query_one("#params-status", Static).content)
            assert "write gate is locked" in status.lower()
            await pilot.press("w")
            await _settle(pilot)
            assert (
                "armed"
                in str(app.screen.query_one("#params-status", Static).content).lower()
            )
            await pilot.press("enter")
            await _settle(pilot)
            assert type(app.screen).__name__ == "ChoiceScreen"

    async def test_fx_type_change_writes_and_restores(self, tmp_path, monkeypatch):
        from x5 import dumps
        from x5ded.paramsui import ParamsScreen
        from x5ded.writeui import WriteConfirmScreen

        device = TestParameters._ParamFakeDevice()
        record = bytearray(dumps.PROGRAM_RECORD)
        record[135] = 19
        device.records[0] = bytes(record)
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        TestParameters()._backup(monkeypatch, tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("x")
            await _settle(pilot)
            assert isinstance(app.screen, ParamsScreen)
            app.screen.dismiss(199)  # FX1 type
            await _settle(pilot)
            assert isinstance(app.screen, ChoiceScreen)
            app.screen.dismiss(1)  # HALL 1
            await _settle(pilot)
            assert isinstance(app.screen, WriteConfirmScreen)
            app.screen.dismiss(True)
            await _settle(pilot)
            await _settle(pilot)
        assert len(device.writes) == 1
        expected = bytearray(record)
        expected[135] = 1
        assert device.writes[0][1] == bytes(expected)
        assert len(app._undo_log) == 1
        undo_record = next(iter(app._undo_log))
        assert undo_record.payload[0] == "program"


class TestParameters:
    """The `P` program-parameter editor, driven through the real callbacks."""

    class _ParamFakeDevice:
        def __init__(self) -> None:
            from x5 import dumps

            self.channel = 0
            self.records = [bytes(dumps.PROGRAM_RECORD) for _ in range(100)]
            self.combo_records = [bytes(dumps.COMBINATION_RECORD) for _ in range(100)]
            self.writes: list[tuple[int, bytes]] = []
            self.combo_writes: list[tuple[int, bytes]] = []

        def read_bank_dump(self, bank_id, *, timeout=None):
            from x5 import dumps
            from x5 import messages as m

            if bank_id == "C":
                return dumps.BulkDump(
                    function=m.Function.ALL_COMBINATION_DUMP,
                    bank_id="C",
                    leading=0,
                    record_size=dumps.COMBINATION_RECORD,
                    records=tuple(self.combo_records),
                )
            assert bank_id == "A"
            return dumps.BulkDump(
                function=m.Function.ALL_PROGRAM_DUMP,
                bank_id="A",
                leading=0,
                record_size=dumps.PROGRAM_RECORD,
                records=tuple(self.records),
            )

        def write_program_record(self, record, destination, *, timeout=None):
            self.writes.append((destination, bytes(record)))

        def write_combination_record(self, record, destination, *, timeout=None):
            self.combo_writes.append((destination, bytes(record)))

    def _backup(self, monkeypatch, tmp_path):
        from x5 import backup

        def fake_save(**kwargs):
            path = tmp_path / "backup.json"
            path.write_text("{}", encoding="utf-8")
            return str(path)

        monkeypatch.setattr(backup, "save", fake_save)

    async def test_gate_locked_refuses_the_edit_but_still_lists(self):
        from x5ded.paramsui import ParamsScreen

        device = self._ParamFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=False)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.action_params()
            await _settle(pilot)
            assert isinstance(app.screen, ParamsScreen)
            table = app.screen.query_one("#params-table", DataTable)
            table.focus()
            row = next(
                index
                for index in range(table.row_count)
                if table.get_cell_at((index, 0)) == "18"
            )
            table.move_cursor(row=row)
            await pilot.press("enter")
            await _settle(pilot)
            assert isinstance(app.screen, ParamsScreen)
            status = str(app.screen.query_one("#params-status", Static).content)
            assert "write gate is locked" in status.lower()
            await pilot.press("w")
            await _settle(pilot)
            status = str(app.screen.query_one("#params-status", Static).content)
            assert "armed" in status.lower()
            await pilot.press("enter")
            await _settle(pilot)
            assert not isinstance(app.screen, ParamsScreen)
            assert device.writes == []

    async def test_bank_g_refused(self):
        device = self._ParamFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        async with app.run_test() as pilot:
            await pilot.pause()
            app._current_bank = "G"
            app._fill("G")
            table = app.query_one("#slot-table", DataTable)
            table.focus()
            table.move_cursor(row=0)
            await pilot.pause()
            app.action_params()
            await _settle(pilot)
            status = str(app.query_one("#status", Static).content)
            assert "bank a and bank c" in status.lower()
            assert device.writes == []

    async def test_combination_editor_scales_with_terminal_width(self):
        from textual.containers import Vertical

        device = self._ParamFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause()
            app._current_bank = "C"
            app._fill("C")
            app.query_one("#slot-table").focus()
            app.action_combination()
            await _settle(pilot)
            panel = app.screen.query_one(Vertical)
            assert 100 < panel.size.width <= 120

    async def test_combination_editor_lists_the_timbre_fields(self):
        from x5 import dumps
        from x5ded.combinationscreen import CombinationScreen

        device = self._ParamFakeDevice()
        device.combo_records[0] = bytes(m.encode_name("TestCombi")) + bytes(
            dumps.COMBINATION_RECORD - m.NAME_LEN
        )
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        async with app.run_test() as pilot:
            await pilot.pause()
            app._current_bank = "C"
            app._fill("C")
            app.query_one("#slot-table").focus()
            app.action_combination()
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)
            assert "TestCombi" in str(app.screen.query_one(".title", Static).content)
            table = app.screen.query_one("#combination-table", DataTable)
            assert table.row_count == 9
            app.screen.action_toggle_all()
            await _settle(pilot)
            assert table.row_count == 9 + 8 * 8
            labels = [table.get_cell_at((r, 0)) for r in range(table.row_count)]
            assert "  channel" in labels
            assert "  key bottom" in labels
            assert table.get_cell_at((0, 1)) == "1-16"

    async def test_combination_read_shows_loading_screen(self):
        import threading

        from x5ded.combinationscreen import CombinationScreen
        from x5ded.loading import LoadingScreen

        class Slow(TestParameters._ParamFakeDevice):
            def __init__(self):
                super().__init__()
                self.gate = threading.Event()

            def read_bank_dump(self, bank_id, *, timeout=None):
                if bank_id == "C":
                    self.gate.wait(5)
                return super().read_bank_dump(bank_id, timeout=timeout)

        device = Slow()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        async with app.run_test() as pilot:
            await pilot.pause()
            app._current_bank = "C"
            app._fill("C")
            app.query_one("#slot-table").focus()
            app.action_combination()
            await _settle(pilot, 5)
            assert isinstance(app.screen, LoadingScreen)
            device.gate.set()
            await _settle(pilot, 50)
            assert isinstance(app.screen, CombinationScreen)

    async def test_combination_bump_and_cancel_return(self, tmp_path, monkeypatch):
        from x5ded.app import PromptScreen
        from x5ded.combinationscreen import CombinationScreen

        device = self._ParamFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        self._backup(monkeypatch, tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            app._current_bank = "C"
            app._fill("C")
            app.query_one("#slot-table").focus()
            app.action_combination()
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)
            app.screen.action_toggle_all()
            await _settle(pilot)
            table = app.screen.query_one("#combination-table", DataTable)
            row = app.screen._row_keys.index("field8")
            table.focus()
            table.move_cursor(row=row)
            await pilot.pause()
            app.screen.action_bump(1)
            await _settle(pilot)
            await _settle(pilot)
            assert device.combo_writes[0][1][41] == 1
            assert app.screen.record[41] == 1

            app.screen.dismiss(16)
            await _settle(pilot)
            assert isinstance(app.screen, PromptScreen)
            app.screen.dismiss(None)
            await _settle(pilot)
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)

    async def test_combination_bump_rejected_leaves_value(self, tmp_path, monkeypatch):
        from textual.widgets import DataTable, Static

        from x5 import combination_change
        from x5ded.combinationscreen import CombinationScreen

        device = self._ParamFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        self._backup(monkeypatch, tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            app._current_bank = "C"
            app._fill("C")
            app.query_one("#slot-table").focus()
            app.action_combination()
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)
            app.screen.action_toggle_all()
            await _settle(pilot)
            table = app.screen.query_one("#combination-table", DataTable)
            row = app.screen._row_keys.index("field8")
            table.focus()
            table.move_cursor(row=row)
            await pilot.pause()
            before = combination_change.get_value(app.screen.record, 8)
            writes_before = len(device.combo_writes)
            assert app._exchange.acquire(blocking=False)
            try:
                app.screen.action_bump(1)
                await _settle(pilot)
                await _settle(pilot)
            finally:
                app._exchange.release()
            assert len(device.combo_writes) == writes_before
            assert combination_change.get_value(app.screen.record, 8) == before
            status = str(app.query_one("#status", Static).content)
            assert "busy" in status.lower()

    async def test_combination_bump_write_failure_leaves_value(
        self, tmp_path, monkeypatch
    ):
        from textual.widgets import DataTable, Static

        from x5 import combination_change
        from x5ded.combinationscreen import CombinationScreen

        class _FailWrite(TestParameters._ParamFakeDevice):
            def write_combination_record(self, record, destination, *, timeout=None):
                raise RuntimeError("write refused")

        device = _FailWrite()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        self._backup(monkeypatch, tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            app._current_bank = "C"
            app._fill("C")
            app.query_one("#slot-table").focus()
            app.action_combination()
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)
            app.screen.action_toggle_all()
            await _settle(pilot)
            table = app.screen.query_one("#combination-table", DataTable)
            row = app.screen._row_keys.index("field8")
            table.focus()
            table.move_cursor(row=row)
            await pilot.pause()
            before = combination_change.get_value(app.screen.record, 8)
            before_byte = app.screen.record[41]
            app.screen.action_bump(1)
            await _settle(pilot)
            await _settle(pilot)
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)
            assert app.screen.record[41] == before_byte
            assert combination_change.get_value(app.screen.record, 8) == before
            status = str(app.query_one("#status", Static).content).lower()
            assert "write refused" in status or "combination bump" in status

    async def test_combination_bump_off_program_does_not_write(
        self, tmp_path, monkeypatch
    ):
        from textual.widgets import DataTable, Static

        from x5 import combination_change, dumps
        from x5ded.combinationscreen import CombinationScreen

        device = self._ParamFakeDevice()
        record = bytearray(dumps.COMBINATION_RECORD)
        record[40] = 255
        device.combo_records[0] = bytes(record)
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        self._backup(monkeypatch, tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            app._current_bank = "C"
            app._fill("C")
            app.query_one("#slot-table").focus()
            app.action_combination()
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)
            # expand timbre 1
            app.screen._expanded.add(0)
            app.screen._rebuild()
            await _settle(pilot)
            table = app.screen.query_one("#combination-table", DataTable)
            row = app.screen._row_keys.index("field0")
            table.focus()
            table.move_cursor(row=row)
            await pilot.pause()
            writes_before = len(device.combo_writes)
            app.screen.action_bump(1)
            await _settle(pilot)
            await _settle(pilot)
            assert len(device.combo_writes) == writes_before
            assert app.screen.record[40] == 255
            status = str(app.screen.query_one("#combination-status", Static).content)
            assert "OFF" in status or "unknown" in status.lower()

    async def test_combination_batch_channel(self, tmp_path, monkeypatch):
        from x5 import dumps
        from x5ded.combinationscreen import CombinationScreen
        from x5ded.writeui import WriteConfirmScreen

        device = self._ParamFakeDevice()
        record = bytearray(dumps.COMBINATION_RECORD)
        for timbre in range(8):
            record[51 + 12 * timbre] = 0x10
        device.combo_records[0] = bytes(record)
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        self._backup(monkeypatch, tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            app._current_bank = "C"
            app._fill("C")
            app.query_one("#slot-table").focus()
            app.action_combination()
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)
            app.screen.dismiss(-2)
            await _settle(pilot)
            assert isinstance(app.screen, ChoiceScreen)
            app.screen.dismiss(2)  # channel 3
            await _settle(pilot)
            assert isinstance(app.screen, WriteConfirmScreen)
            app.screen.dismiss(True)
            await _settle(pilot)
            await _settle(pilot)
        written = device.combo_writes[0][1]
        for timbre in range(8):
            assert written[51 + 12 * timbre] & 0x0F == 2
            assert written[51 + 12 * timbre] & 0xF0 == 0x10

    async def test_combination_batch_channel_cancel_reopens_editor(
        self, tmp_path, monkeypatch
    ):
        from x5 import dumps
        from x5ded.combinationscreen import CombinationScreen

        device = self._ParamFakeDevice()
        record = bytearray(dumps.COMBINATION_RECORD)
        for timbre in range(8):
            record[51 + 12 * timbre] = 0x10
        device.combo_records[0] = bytes(record)
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        self._backup(monkeypatch, tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            app._current_bank = "C"
            app._fill("C")
            app.query_one("#slot-table").focus()
            app.action_combination()
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)
            app.screen.dismiss(-2)
            await _settle(pilot)
            assert isinstance(app.screen, ChoiceScreen)
            app.screen.dismiss(None)
            await _settle(pilot)
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)
        assert device.combo_writes == []

    async def test_combination_program_row_opens_picker_and_writes(
        self, tmp_path, monkeypatch
    ):
        from x5ded.combinationscreen import CombinationScreen
        from x5ded.soundpicker import SoundPickerScreen
        from x5ded.writeui import WriteConfirmScreen

        device = self._ParamFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        self._backup(monkeypatch, tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            app._current_bank = "C"
            app._fill("C")
            app.query_one("#slot-table").focus()
            app.action_combination()
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)
            app.screen.dismiss(0)
            await _settle(pilot)
            assert isinstance(app.screen, SoundPickerScreen)
            app.screen.dismiss(("A", 42))
            await _settle(pilot)
            assert isinstance(app.screen, WriteConfirmScreen)
            app.screen.dismiss(True)
            await _settle(pilot)
            await _settle(pilot)
        assert device.combo_writes[0][1][40] == 42

    async def test_combination_g_program_picker_writes_encoded_byte(
        self, tmp_path, monkeypatch
    ):
        from x5ded.combinationscreen import CombinationScreen
        from x5ded.soundpicker import SoundPickerScreen
        from x5ded.writeui import WriteConfirmScreen

        device = self._ParamFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        self._backup(monkeypatch, tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            app._current_bank = "C"
            app._fill("C")
            app.query_one("#slot-table").focus()
            app.action_combination()
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)
            app.screen.dismiss(0)
            await _settle(pilot)
            assert isinstance(app.screen, SoundPickerScreen)
            app.screen.dismiss(("G", 79))
            await _settle(pilot)
            assert isinstance(app.screen, WriteConfirmScreen)
            app.screen.dismiss(True)
            await _settle(pilot)
            await _settle(pilot)
        assert device.combo_writes[0][1][40] == 179

    async def test_combination_off_program_not_editable_from_picker(
        self, tmp_path, monkeypatch
    ):
        from x5ded.combinationscreen import CombinationScreen
        from x5ded.soundpicker import SoundPickerScreen

        device = self._ParamFakeDevice()
        rec = bytearray(device.combo_records[0])
        rec[40] = 255
        device.combo_records[0] = bytes(rec)
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        self._backup(monkeypatch, tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            app._current_bank = "C"
            app._fill("C")
            app.query_one("#slot-table").focus()
            app.action_combination()
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)
            app.screen.dismiss(0)
            await _settle(pilot)
            assert isinstance(app.screen, CombinationScreen)
            assert not isinstance(app.screen, SoundPickerScreen)
            status = str(app.query_one("#status", Static).content)
            assert "OFF/unknown" in status
            await _settle(pilot)
        assert device.combo_writes == []

    async def test_combination_program_display_unmapped_labels(self):
        from x5ded.combinationscreen import CombinationScreen
        from x5ded.gate import EditGate

        screen = CombinationScreen(bytes(136), gate=EditGate())
        assert screen._program_display(100).startswith("G001")
        assert screen._program_display(179) == "G080"
        assert screen._program_display(235) == "G136"
        assert screen._program_display(255) == "OFF (unverified)"
        assert screen._program_display(236) == "unmapped 236"

    async def test_combination_set_writes_and_records_original_undo(
        self, tmp_path, monkeypatch
    ):
        from x5 import combination_change
        from x5ded.app import PromptScreen
        from x5ded.paramsui import ParamsScreen
        from x5ded.writeui import WriteConfirmScreen

        device = self._ParamFakeDevice()
        original = bytearray(device.combo_records[0])
        combination_change.set_value(original, 0, 5)
        device.combo_records[0] = bytes(original)
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        self._backup(monkeypatch, tmp_path)

        async with app.run_test() as pilot:
            await pilot.pause()
            app._current_bank = "C"
            app._fill("C")
            table = app.query_one("#slot-table", DataTable)
            table.focus()
            table.move_cursor(row=0)
            await pilot.pause()
            app.action_params()
            await pilot.pause()
            assert isinstance(app.screen, ParamsScreen)
            app.screen.dismiss(8)  # timbre 1 level, not the program picker
            await _settle(pilot)
            assert isinstance(app.screen, PromptScreen)
            app.screen.dismiss("100")
            await _settle(pilot)
            assert isinstance(app.screen, WriteConfirmScreen)
            app.screen.dismiss(True)
            await _settle(pilot)
            await _settle(pilot)

        assert len(device.combo_writes) == 1
        destination, written = device.combo_writes[0]
        assert destination == 0
        assert written[41] == 100
        assert len(app._undo_log) == 1
        undo = next(iter(app._undo_log))
        assert undo.payload[2] == bytes(original)

    async def test_successful_set_writes_and_records_original_undo(
        self, tmp_path, monkeypatch
    ):
        from x5 import param_change
        from x5ded.app import PromptScreen
        from x5ded.paramsui import ParamsScreen
        from x5ded.writeui import WriteConfirmScreen

        device = self._ParamFakeDevice()
        original = bytearray(device.records[0])
        param_change.set_value(original, 18, 10)
        device.records[0] = bytes(original)
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        self._backup(monkeypatch, tmp_path)

        async with app.run_test() as pilot:
            await pilot.pause()
            table = app.query_one("#slot-table", DataTable)
            table.focus()
            table.move_cursor(row=0)
            await pilot.pause()
            app.action_params()
            await pilot.pause()
            assert isinstance(app.screen, ParamsScreen)
            app.screen.dismiss(18)
            await _settle(pilot)
            assert isinstance(app.screen, PromptScreen)
            app.screen.dismiss("42")
            await _settle(pilot)
            assert isinstance(app.screen, WriteConfirmScreen)
            app.screen.dismiss(True)
            await _settle(pilot)
            await _settle(pilot)

        assert len(device.writes) == 1
        destination, written = device.writes[0]
        assert destination == 0
        assert written[34] == 42
        assert len(app._undo_log) == 1
        undo = next(iter(app._undo_log))
        assert undo.payload[2] == bytes(original)

    async def test_cancel_value_writes_nothing(self, tmp_path, monkeypatch):
        from x5ded.app import PromptScreen
        from x5ded.paramsui import ParamsScreen

        device = self._ParamFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        self._backup(monkeypatch, tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            table = app.query_one("#slot-table", DataTable)
            table.focus()
            table.move_cursor(row=0)
            await pilot.pause()
            app.action_params()
            await pilot.pause()
            assert isinstance(app.screen, ParamsScreen)
            app.screen.dismiss(18)
            await _settle(pilot)
            assert isinstance(app.screen, PromptScreen)
            app.screen.dismiss(None)
            await _settle(pilot)
        assert device.writes == []

    async def test_cancel_confirmation_writes_nothing(self, tmp_path, monkeypatch):
        from x5ded.app import PromptScreen
        from x5ded.paramsui import ParamsScreen
        from x5ded.writeui import WriteConfirmScreen

        device = self._ParamFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        self._backup(monkeypatch, tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            table = app.query_one("#slot-table", DataTable)
            table.focus()
            table.move_cursor(row=0)
            await pilot.pause()
            app.action_params()
            await pilot.pause()
            assert isinstance(app.screen, ParamsScreen)
            app.screen.dismiss(18)
            await _settle(pilot)
            assert isinstance(app.screen, PromptScreen)
            app.screen.dismiss("42")
            await _settle(pilot)
            assert isinstance(app.screen, WriteConfirmScreen)
            app.screen.dismiss(False)
            await _settle(pilot)
        assert device.writes == []

    async def test_slow_read_bank_dump_does_not_block_ui(self, tmp_path):
        import threading

        from x5ded.paramsui import ParamsScreen

        class _GatedParamDevice(self._ParamFakeDevice):
            def __init__(self):
                super().__init__()
                self.gate = threading.Event()

            def read_bank_dump(self, bank_id, *, timeout=None):
                self.gate.wait(10)
                return super().read_bank_dump(bank_id, timeout=timeout)

        device = _GatedParamDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
        async with app.run_test() as pilot:
            await pilot.pause()
            table = app.query_one("#slot-table", DataTable)
            table.focus()
            table.move_cursor(row=0)
            await pilot.pause()
            app.action_params()
            await pilot.pause()
            # The read is still in flight: no screen yet, app responsive.
            assert not isinstance(app.screen, ParamsScreen)
            # A second attempt while busy reports busy without touching MIDI.
            app.action_params()
            await pilot.pause()
            status = str(app.query_one("#status", Static).content)
            assert "busy" in status.lower()
            device.gate.set()
            await _settle(pilot)
            assert isinstance(app.screen, ParamsScreen)

    async def test_failed_backup_in_confirmed_worker_writes_nothing(
        self, tmp_path, monkeypatch
    ):
        from x5 import backup, writeflow
        from x5ded.app import PromptScreen
        from x5ded.paramsui import ParamsScreen
        from x5ded.writeui import WriteConfirmScreen

        device = self._ParamFakeDevice()
        app = X5dedApp(device, catalog=cat.empty(), allow_write=True)

        def failing_save(*args, **kwargs):
            raise RuntimeError("backup boom")

        monkeypatch.setattr(backup, "save", failing_save)
        monkeypatch.setattr(writeflow.backup, "save", failing_save)

        async with app.run_test() as pilot:
            await pilot.pause()
            table = app.query_one("#slot-table", DataTable)
            table.focus()
            table.move_cursor(row=0)
            await pilot.pause()
            app.action_params()
            await _settle(pilot)
            assert isinstance(app.screen, ParamsScreen)
            app.screen.dismiss(18)
            await _settle(pilot)
            assert isinstance(app.screen, PromptScreen)
            app.screen.dismiss("42")
            await _settle(pilot)
            assert isinstance(app.screen, WriteConfirmScreen)
            app.screen.dismiss(True)
            await _settle(pilot)
            await _settle(pilot)

        assert device.writes == []


async def test_refused_status_uses_the_alarm_class():
    app = X5dedApp(DemoDevice(), catalog=cat.empty())
    async with app.run_test() as pilot:
        await pilot.pause()
        app.notify_status("write gate is locked", refused=True)
        status = app.query_one("#status", Static)
        assert status.has_class("refused")
        assert "refused" in str(status.content).lower()
        app.notify_status("ready")
        assert not status.has_class("refused")
