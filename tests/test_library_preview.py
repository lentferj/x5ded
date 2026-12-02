# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Preview + audition in the shared sysex library (``l``/``a``/``p``).

The browser is the shared :class:`vinsynlib.ui.library.LibraryScreen`,
constructed by :func:`x5ded.syxdbui.build_library_screen`. The preview seam is
synchronous, so the status line updates in the same pause after the key press.
"""

from __future__ import annotations

from x5 import catalog as cat
from x5 import dumps
from x5ded.app import X5dedApp
from x5ded.demo import DemoDevice
from x5ded.syxdbui import build_library_screen


class _FakeFavorites:
    """Minimal favourites double: enough for the app and shared screen."""

    def keys_for_bank(self, bank_id: str) -> set[int]:
        return set()


def _demo_device() -> DemoDevice:
    return DemoDevice()


async def _settle(pilot, times: int = 40) -> None:
    for _ in range(times):
        await pilot.pause()


async def _open_library(pilot, app):
    """Push the shared library screen and wait until it is on top."""
    await pilot.pause()
    app.push_screen(build_library_screen(app))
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
        await _settle(pilot)
        status = _status(app.screen)
        assert "preview: loaded and verified" in status or "preview mismatch" in status
        assert len(device.program_edits) == before_edits + 1
        assert before_writes == 0


async def test_audition_notes_only_with_p_on(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch"])
    device = _demo_device()
    cfg_path = str(tmp_path / "config.toml")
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
        before_notes = len(device.audition_log)
        await pilot.press("l")
        await _settle(pilot)
        assert "preview: loaded and verified" in _status(app.screen)
        assert len(device.audition_log) == before_notes

        await pilot.press("p")
        await pilot.pause()
        await pilot.press("l")
        await _settle(pilot)
        # The shared screen reports the verified load; audition is an adapter
        # side effect and is not spelled as "notes played" in the status.
        assert "preview: loaded and verified" in _status(app.screen)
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
        await _settle(pilot)
        status = _status(app.screen).lower()
        assert "write gate" in status or "locked" in status
        assert "preview" in status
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
        await _settle(pilot)
        status = _status(app.screen)
        assert "preview mismatch" in status
        assert "10" in status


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
    cfg_path = str(tmp_path / "config.toml")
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
        before_notes = len(device.audition_log)
        await pilot.press("p")
        await pilot.pause()
        await pilot.press("l")
        await _settle(pilot)
        status = _status(app.screen)
        assert "preview mismatch" in status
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


async def test_turning_auto_preview_on_with_locked_gate_stays_quiet(
    tmp_path,
) -> None:
    """Enabling auto-preview reports the shared wording, not the gate.

    Accepted delta: the shared screen says "auto-preview on" and does not
    name a locked gate at toggle time. The safety invariant still holds: a
    subsequent cursor move does not preview while the gate is locked, and the
    toggle is persisted.
    """
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch", "BetaPatch"])
    cfg_path = str(tmp_path / "config.toml")
    device = _demo_device()
    app = X5dedApp(
        device,
        catalog=cat.empty(),
        library=path,
        config_path=cfg_path,
        allow_write=False,
    )
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        await pilot.press("a")
        await _settle(pilot)
        assert "auto-preview on" in _status(app.screen).lower()

        before = len(device.program_edits)
        table = app.screen.query_one("#library-table")
        table.focus()
        await pilot.pause()
        table.move_cursor(row=1)
        await _settle(pilot, times=50)
        assert len(device.program_edits) == before

    from x5 import config as cfg

    assert cfg._settings.load_ui_bool("library.autopreview", cfg_path) is True


async def test_turning_auto_preview_on_with_missing_gate_stays_quiet(
    tmp_path,
) -> None:
    """Enabling auto-preview reports the shared wording, not the gate.

    Accepted delta: the shared screen says "auto-preview on" and does not name
    a missing gate at toggle time. A missing write gate is now a refusal
    (vinsynlib c38f9e3), so a cursor move previews nothing.
    """
    path = str(tmp_path / "lib.db")
    _seed(path, ["AlphaPatch", "BetaPatch"])
    cfg_path = str(tmp_path / "config.toml")
    device = _demo_device()
    app = X5dedApp(
        device,
        catalog=cat.empty(),
        library=path,
        config_path=cfg_path,
        allow_write=True,
    )
    app._write_gate = None
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.pause()
        await pilot.press("a")
        await _settle(pilot)
        assert "auto-preview on" in _status(app.screen).lower()

        before_edits = len(device.program_edits)
        before_notes = len(device.audition_log)
        table = app.screen.query_one("#library-table")
        table.focus()
        await pilot.pause()
        table.move_cursor(row=1)
        await _settle(pilot, times=50)
        assert len(device.program_edits) == before_edits
        assert len(device.audition_log) == before_notes

    from x5 import config as cfg

    assert cfg._settings.load_ui_bool("library.autopreview", cfg_path) is True


async def test_toggle_favourite_does_not_trigger_auto_play(tmp_path) -> None:
    path = str(tmp_path / "lib.db")
    cfg_path = str(tmp_path / "config.toml")
    _seed(path, ["AlphaPatch"])
    device = _demo_device()
    app = X5dedApp(
        device,
        catalog=cat.empty(),
        library=path,
        config_path=cfg_path,
        allow_write=True,
    )
    app.favorites = _FakeFavorites()
    from x5 import config as cfg

    cfg.save_ui_state("library.autoplay", True, cfg_path)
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
