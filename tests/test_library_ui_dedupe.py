# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# x5ded is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 2 of the License, or (at your option) any later
# version.

"""TUI tests for deduplicating the sysex library (``D`` in LibraryScreen).

A small synthetic store with invented names drives the scan: one group of
full duplicates plus a distinct record.  Everything runs against a
DemoDevice and a temporary store, so no MIDI port is opened. The browser is
the shared :class:`vinsynlib.ui.library.LibraryScreen`, constructed by
:func:`x5ded.syxdbui.build_library_screen`.
"""

from __future__ import annotations

from x5 import catalog as cat
from x5 import dumps, syxdb
from x5ded.app import X5dedApp
from x5ded.demo import DemoDevice
from x5ded.syxdbui import build_library_screen


async def _settle(pilot, times: int = 60) -> None:
    for _ in range(times):
        await pilot.pause()


def _record(name: str, tail: int = 0) -> bytes:
    data = bytearray(dumps.PROGRAM_RECORD)
    raw = name.encode()[:10].ljust(10)
    data[:10] = raw
    if len(data) > 10:
        data[10] = tail & 0x7F
    return bytes(data)


async def _open_library(pilot, app) -> object:
    """Push the shared library screen and wait until it is on top."""
    await _settle(pilot)
    app.push_screen(build_library_screen(app))
    for _ in range(200):
        await pilot.pause()
        if type(app.screen).__name__ == "LibraryScreen":
            break
    assert type(app.screen).__name__ == "LibraryScreen"
    return app.screen


def _status(screen) -> str:
    return str(screen.query_one("#library-status").content)


async def test_dedupe_discards_and_merges(tmp_path) -> None:
    """The best row survives and absorbs the duplicates' annotations.

    The shared screen is two-press: the first ``D`` reports the groups, the
    second walks them. The old single-press-open-confirm mechanism is
    re-spelled to that flow; the behavioural assertions are preserved.
    """
    store = syxdb.SyxLibrary(str(tmp_path / "library.db"))
    doomed_id = store.insert_record(
        _record("Other Sound", 0),
        kind="program",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=0,
        source_label="seed",
        favourite=True,
        rating=3,
        tags="warm, pad",
        note="from doomed",
    )
    best_id = store.insert_record(
        _record("Best Sound", 0),
        kind="program",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=1,
        source_label="seed",
        favourite=False,
        rating=5,
        tags="",
        note="",
    )
    distinct_id = store.insert_record(
        _record("Distinct Sound", 1),
        kind="program",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=2,
        source_label="seed",
    )
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=store, allow_write=True)
    async with app.run_test() as pilot:
        screen = await _open_library(pilot, app)
        # First press: read-only report. The store is unchanged.
        await pilot.press("D")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert "duplicate groups" in _status(screen)
        assert "D again to clean" in _status(screen)
        assert store.count() == 3

        # Second press: the walk opens a per-group confirmation.
        await pilot.press("D")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ConfirmScreen"
        prompt = str(app.screen.query_one("#confirm-prompt").content)
        assert str(best_id) in prompt
        assert str(doomed_id) in prompt
        assert "100% duplicate" in prompt
        # Re-spelled from the old "names differ" label: the shared screen's
        # dedupe detail names each row (`row {id} '{name}': ...`) rather than
        # appending "; names differ". Both names are present, so the user can
        # still see the difference. The 10-char name field truncates
        # "Other Sound" to "Other Soun" in the stored/decoded record.
        assert "Other Soun" in prompt
        assert "Best Sound" in prompt
        await pilot.press("y")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        text = _status(screen)
        # Re-spelled to the shared screen's closing wording.
        assert "1 discarded" in text
        assert "1 groups" in text

    assert store.get(doomed_id) is None
    survivor = store.get(best_id)
    assert survivor is not None
    assert store.get(distinct_id) is not None
    assert survivor.rating == 5
    assert survivor.favourite is True
    assert survivor.tags == "warm, pad"
    assert survivor.note == "from doomed"
    store.close()


async def test_dedupe_declined_leaves_group_untouched(tmp_path) -> None:
    """Pressing ``n`` on a group leaves every row in place."""
    store = syxdb.SyxLibrary(str(tmp_path / "library.db"))
    store.insert_record(
        _record("A Sound", 0),
        kind="program",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=0,
        source_label="seed",
        rating=1,
    )
    store.insert_record(
        _record("B Sound", 0),
        kind="program",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=1,
        source_label="seed",
        rating=2,
    )
    before = store.count()
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=store, allow_write=True)
    async with app.run_test() as pilot:
        screen = await _open_library(pilot, app)
        await pilot.press("D")
        await _settle(pilot)
        assert "duplicate groups" in _status(screen)
        await pilot.press("D")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ConfirmScreen"
        await pilot.press("n")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert store.count() == before
        text = _status(screen)
        # Re-spelled to the shared screen's closing wording.
        assert "0 discarded" in text
        assert "0 groups" in text
    store.close()


async def test_close_refused_while_dedupe_live(tmp_path) -> None:
    """The modal refuses to close mid-chain."""
    store = syxdb.SyxLibrary(str(tmp_path / "library.db"))
    store.insert_record(
        _record("A Sound", 0),
        kind="program",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=0,
        source_label="seed",
    )
    store.insert_record(
        _record("B Sound", 0),
        kind="program",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=1,
        source_label="seed",
    )
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=store, allow_write=True)
    async with app.run_test() as pilot:
        screen = await _open_library(pilot, app)
        # Two-press: report, then the walk opens the per-group confirm.
        await pilot.press("D")
        await _settle(pilot)
        assert "duplicate groups" in _status(screen)
        await pilot.press("D")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ConfirmScreen"
        screen.action_close()
        await _settle(pilot)
        assert type(app.screen).__name__ == "ConfirmScreen"
        assert "busy — a chain is live" in _status(screen)
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
    store.close()


async def test_no_duplicates_reports_cleanly(tmp_path) -> None:
    """A store with no duplicates reports so and changes nothing."""
    store = syxdb.SyxLibrary(str(tmp_path / "library.db"))
    store.insert_record(
        _record("Solo Sound", 0),
        kind="program",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=0,
        source_label="seed",
    )
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=store, allow_write=True)
    async with app.run_test() as pilot:
        screen = await _open_library(pilot, app)
        await pilot.press("D")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert "no duplicates" in _status(screen)
    store.close()


async def test_counts_add_up(tmp_path) -> None:
    """Groups, discarded and kept counts are consistent with the rows."""
    store = syxdb.SyxLibrary(str(tmp_path / "library.db"))
    for index in range(3):
        store.insert_record(
            _record(f"Dup Sound {index}", 0),
            kind="program",
            source_kind="syx",
            source_path="seed.syx",
            source_slot=index,
            source_label="seed",
        )
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=store, allow_write=True)
    async with app.run_test() as pilot:
        screen = await _open_library(pilot, app)
        await pilot.press("D")
        await _settle(pilot)
        assert "duplicate groups" in _status(screen)
        await pilot.press("D")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ConfirmScreen"
        await pilot.press("y")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        text = _status(screen)
        # Re-spelled to the shared screen's closing wording.
        assert "2 discarded" in text
        assert "1 groups" in text
    assert store.count() == 1
    store.close()
