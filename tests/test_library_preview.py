# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Preview + audition in the sysex library (``l``/``a``/``p``)."""

from __future__ import annotations

from x5 import catalog as cat
from x5 import dumps
from x5ded.app import X5dedApp
from x5ded.demo import DemoDevice


def _demo_device() -> DemoDevice:
    return DemoDevice()


def _settle(pilot, times: int = 40) -> None:
    for _ in range(times):
        pilot.pause()


async def _open_library(pilot, app):
    await pilot.pause()
    await pilot.press("L")
    for _ in range(200):
        await pilot.pause()
        if type(app.screen).__name__ == "LibraryScreen":
            break
    return app.screen


def _seed(path: str, names: list[str]) -> None:
    from x5.syxdb import SyxLibrary

    lib = SyxLibrary(path)
    for i, name in enumerate(names):
        record = bytearray(dumps.PROGRAM_RECORD)
        record[:10] = name.encode().ljust(10)[:10]
        record[10] = 0x80 | (i & 0x7F)
        lib.insert_record(
            bytes(record),
            kind="program",
            source_kind="syx",
            source_path="seed.syx",
            source_slot=i,
            source_label="seed",
        )
    lib.close()


def _status(screen) -> str:
    return str(screen.query_one("#library-status").content)


async def test_preview_sends_edit_dump_and_stores_nothing(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        before_edits = len(device.program_edits)
        before_writes = (
            len(device.program_writes) if hasattr(device, "program_writes") else 0
        )
        await pilot.press("l")
        for _ in range(200):
            await pilot.pause()
            if "loaded/verified" in _status(app.screen) or "mismatch" in _status(
                app.screen
            ):
                break
        assert len(device.program_edits) == before_edits + 1
        assert before_writes == 0


async def test_audition_notes_only_with_p_on(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        before_notes = len(device.audition_log)
        await pilot.press("l")
        for _ in range(200):
            await pilot.pause()
            if "loaded/verified" in _status(app.screen) or "mismatch" in _status(
                app.screen
            ):
                break
        assert len(device.audition_log) == before_notes

        await pilot.press("p")
        await pilot.pause()
        await pilot.press("l")
        for _ in range(200):
            await pilot.pause()
            if "notes played" in _status(app.screen) or "loaded/verified" in _status(
                app.screen
            ):
                break
        assert len(device.audition_log) == before_notes + 1


async def test_gate_refusal_when_unarmed(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=False)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        before = len(device.program_edits)
        await pilot.press("l")
        await pilot.pause()
        assert (
            "write gate" in _status(app.screen).lower()
            or "locked" in _status(app.screen).lower()
        )
        assert len(device.program_edits) == before


async def test_mismatch_named_when_read_differs(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch"])
    device = _demo_device()

    original = device.current_program

    def read_altered(*, timeout=None):
        data = bytearray(original(timeout=timeout))
        data[10] ^= 0xFF
        return bytes(data)

    device.current_program = read_altered
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        await pilot.press("l")
        for _ in range(200):
            await pilot.pause()
            if "mismatch" in _status(app.screen):
                break
        assert "mismatch" in _status(app.screen)
        assert "10" in _status(app.screen)


async def test_audition_plays_with_p_on_even_when_the_readback_differs(
    tmp_path,
) -> None:
    """Auto-play is the audition's only condition, per the plan.

    A read-back that differs is a report of its own; the edit buffer was
    still loaded and acknowledged, so the phrase plays while the unit is
    in the edit mode either way.
    """
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch"])
    device = _demo_device()

    original = device.current_program

    def read_altered(*, timeout=None):
        data = bytearray(original(timeout=timeout))
        data[10] ^= 0xFF
        return bytes(data)

    device.current_program = read_altered
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        before_notes = len(device.audition_log)
        await pilot.press("p")
        await pilot.pause()
        await pilot.press("l")
        for _ in range(200):
            await pilot.pause()
            status = _status(app.screen)
            if "mismatch" in status or "loaded/verified" in status:
                break
        assert "mismatch" in status
        assert len(device.audition_log) == before_notes + 1


async def test_toggles_persist(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    cfg_path = str(tmp_path / "config.toml")
    device = _demo_device()
    app = X5dedApp(
        device,
        catalog=cat.empty(),
        library=path,
        config_path=cfg_path,
        allow_write=True,
    )
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        await pilot.press("a")
        await pilot.pause()
        await pilot.press("p")
        await pilot.pause()
    from x5 import config as cfg

    assert cfg._settings.load_ui_bool("library.autopreview", cfg_path) is True
    assert cfg._settings.load_ui_bool("library.autoplay", cfg_path) is True


async def test_cursor_movement_silent_by_default(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch", "BetaPatch"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        table = app.screen.query_one("#library-table")
        table.focus()
        await pilot.pause()
        before = len(device.program_edits)
        await pilot.press("down")
        await pilot.pause()
        for _ in range(50):
            await pilot.pause()
        assert len(device.program_edits) == before
        assert len(device.audition_log) == 0


async def test_auto_preview_debounce_fires(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch", "BetaPatch"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        screen = app.screen
        screen._auto_preview = True
        await pilot.pause()
        table = screen.query_one("#library-table")
        table.focus()
        await pilot.pause()
        before = len(device.program_edits)
        table.move_cursor(row=1)
        await pilot.pause()
        for _ in range(100):
            await pilot.pause()
        assert len(device.program_edits) == before + 1


async def test_auto_preview_locked_gate_skipped(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch", "BetaPatch"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=False)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        screen = app.screen
        screen._auto_preview = True
        await pilot.pause()
        before = len(device.program_edits)
        table = screen.query_one("#library-table")
        table.focus()
        await pilot.pause()
        table.move_cursor(row=1)
        await pilot.pause()
        for _ in range(50):
            await pilot.pause()
        assert len(device.program_edits) == before


async def test_turning_auto_preview_on_reports_locked_gate(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=False)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        await pilot.press("a")
        await pilot.pause()
        assert "auto-preview on" in _status(app.screen).lower()
        assert "write gate is locked" in _status(app.screen).lower()


async def test_turning_auto_preview_on_reports_missing_gate(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        app.screen._write_gate = None
        await pilot.press("a")
        await pilot.pause()
        assert "no write gate" in _status(app.screen).lower()


async def test_toggle_favourite_does_not_trigger_auto_play(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        screen = app.screen
        screen._auto_preview = True
        screen._auto_play = True
        await pilot.pause()
        before_edits = len(device.program_edits)
        before_notes = len(device.audition_log)
        await pilot.press("f")
        for _ in range(50):
            await pilot.pause()
        assert len(device.program_edits) == before_edits
        assert len(device.audition_log) == before_notes


async def test_auto_preview_skipped_while_dialog_open(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch", "BetaPatch"])
    device = _demo_device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        screen = app.screen
        screen._auto_preview = True
        await pilot.pause()
        table = screen.query_one("#library-table")
        table.focus()
        await pilot.pause()
        table.move_cursor(row=1)
        await pilot.pause()
        from vinsynlib.ui.confirm import ConfirmScreen

        app.push_screen(ConfirmScreen("busy dialog"))
        await pilot.pause()
        before = len(device.program_edits)
        for _ in range(50):
            await pilot.pause()
        assert len(device.program_edits) == before
        app.pop_screen()
        await pilot.pause()
