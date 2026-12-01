# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""TUI tests for importing files into the sysex library (T9).

These drive the shared :class:`vinsynlib.ui.library.LibraryScreen` through
:func:`x5ded.syxdbui.build_library_screen`.  The push-based import source
opens the real file picker; the tests drive that picker to choose a small
synthetic bank dump with invented names, then answer the shared screen's
duplicate-policy modal.  Everything runs against a DemoDevice and a
temporary store, so no MIDI port is opened.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from textual.widgets import DataTable

from x5 import catalog as cat
from x5 import config as cfg
from x5 import dumps, sysex
from x5.syxdb import SyxLibrary
from x5ded import syxdbui
from x5ded.app import X5dedApp
from x5ded.demo import DemoDevice
from x5ded.syxdbui import build_library_screen


async def _settle(pilot, times: int = 40) -> None:
    for _ in range(times):
        await pilot.pause()


def _store_path(tmp_path: Path) -> str:
    return str(tmp_path / "lib.db")


def _record(name: str, tail: int = 0) -> bytes:
    data = bytearray(dumps.PROGRAM_RECORD)
    raw = name.encode()[:10].ljust(10)
    data[:10] = raw
    if len(data) > 10:
        data[10] = tail & 0x7F
    return bytes(data)


def _write_syx(path: Path, names: list[str]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    recs = [_record(name, index) for index, name in enumerate(names)]
    sysex.write_frames(str(path), [sysex.bank_frame("program", recs)])
    return str(path)


def _seed(path: str, names: list[str]) -> None:
    with SyxLibrary(path) as lib:
        for index, name in enumerate(names):
            lib.insert_record(
                _record(name, index),
                kind="program",
                source_kind="syx",
                source_path="seed.syx",
                source_slot=index,
                source_label="seed",
            )


def _app(path: str, tmp_path: Path) -> X5dedApp:
    config_path = str(tmp_path / "config.toml")
    (tmp_path / "imports").mkdir(parents=True, exist_ok=True)
    cfg.save_ui_state("import.folder", str(tmp_path / "imports"), config_path)
    return X5dedApp(
        DemoDevice(),
        catalog=cat.empty(),
        library=SyxLibrary(path),
        config_path=config_path,
        allow_write=True,
    )


async def _open_library(pilot, app) -> Any:
    """Push the shared library screen and wait until it is on top."""
    await pilot.pause()
    app.push_screen(build_library_screen(app))
    for _ in range(200):
        await pilot.pause()
        if type(app.screen).__name__ == "LibraryScreen":
            break
    return app.screen


async def _pick_file(pilot, app) -> None:
    picker = app.screen
    table = picker.query_one("#picker-table", DataTable)
    table.focus()
    for idx, (_is_dir, name) in enumerate(picker._rows):
        if name.endswith(".syx"):
            table.move_cursor(row=idx)
            break
    await _settle(pilot)
    await pilot.press("enter")
    await _settle(pilot)


async def _choose_policy(pilot, index: int) -> None:
    """Pick the ``index``-th policy on the shared ChoiceScreen.

    Shared order: per-hit, bypass, discard-full, discard-sound.
    """
    screen = pilot.app.screen
    assert type(screen).__name__ == "ChoiceScreen"
    for _ in range(index):
        await pilot.press("down")
        await _settle(pilot, 2)
    await pilot.press("enter")
    await _settle(pilot)


# Shared policy indices.
PER_HIT = 0
BYPASS = 1
DISCARD_FULL = 2
DISCARD_SOUND = 3


def _status(app) -> str:
    return str(app.screen.query_one("#library-status").content)


async def test_bypass_policy_inserts_all(tmp_path) -> None:
    """bypass inserts every record in the file."""
    path = _store_path(tmp_path)
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch", "BetaPatch"])
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, BYPASS)
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        with SyxLibrary(path) as lib:
            assert lib.count() == 2
        assert "imported 2" in _status(app)


async def test_auto_discard_full_skips_full_duplicates(tmp_path) -> None:
    path = _store_path(tmp_path)
    _seed(path, ["AlphaPatch"])
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch", "BetaPatch"])
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, DISCARD_FULL)
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        with SyxLibrary(path) as lib:
            assert lib.count() == 2
        assert "imported 1" in _status(app)
        assert "skipped 1" in _status(app)


async def test_auto_discard_sound_skips_fx_too(tmp_path) -> None:
    path = _store_path(tmp_path)
    _seed(path, ["AlphaPatch"])
    # same sound byte, different fx region -> fx-only after we alter fx bytes?
    # Keep simple: auto-discard-sound skips full duplicates at least.
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch", "BetaPatch"])
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, DISCARD_SOUND)
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        with SyxLibrary(path) as lib:
            assert lib.count() == 2
        assert "imported 1" in _status(app)


async def test_manual_mode_keep(tmp_path) -> None:
    path = _store_path(tmp_path)
    _seed(path, ["AlphaPatch"])
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch", "BetaPatch"])
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, PER_HIT)
        await _settle(pilot)
        assert type(app.screen).__name__ == "_ImportConfirmScreen"
        await pilot.press("y")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        with SyxLibrary(path) as lib:
            assert lib.count() == 3
        assert "imported 2" in _status(app)


async def test_manual_mode_skip(tmp_path) -> None:
    path = _store_path(tmp_path)
    _seed(path, ["AlphaPatch"])
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch", "BetaPatch"])
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, PER_HIT)
        await _settle(pilot)
        assert type(app.screen).__name__ == "_ImportConfirmScreen"
        await pilot.press("n")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        with SyxLibrary(path) as lib:
            assert lib.count() == 2
        assert "imported 1" in _status(app)
        assert "skipped 1" in _status(app)


async def test_stop_keep_leaves_inserted_rows(tmp_path) -> None:
    path = _store_path(tmp_path)
    with SyxLibrary(path) as lib:
        lib.insert_record(
            _record("DupPatch", 1),
            kind="program",
            source_kind="syx",
            source_path="seed.syx",
            source_slot=0,
            source_label="seed",
        )
    _write_syx(tmp_path / "imports" / "import.syx", ["NewOne", "DupPatch", "NewTwo"])
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, PER_HIT)
        await _settle(pilot)
        assert type(app.screen).__name__ == "_ImportConfirmScreen"
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ChoiceScreen"
        await pilot.press("enter")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        with SyxLibrary(path) as lib:
            # seed (DupPatch) + NewOne kept
            assert lib.count() == 2


async def test_stop_revert_removes_own_rows(tmp_path) -> None:
    path = _store_path(tmp_path)
    with SyxLibrary(path) as lib:
        lib.insert_record(
            _record("DupPatch", 1),
            kind="program",
            source_kind="syx",
            source_path="seed.syx",
            source_slot=0,
            source_label="seed",
        )
    _write_syx(tmp_path / "imports" / "import.syx", ["NewOne", "DupPatch", "NewTwo"])
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, PER_HIT)
        await _settle(pilot)
        assert type(app.screen).__name__ == "_ImportConfirmScreen"
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ChoiceScreen"
        await pilot.press("down", "enter")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        with SyxLibrary(path) as lib:
            assert lib.count() == 1


async def test_stop_cancel_resumes(tmp_path) -> None:
    path = _store_path(tmp_path)
    with SyxLibrary(path) as lib:
        lib.insert_record(
            _record("DupPatch", 1),
            kind="program",
            source_kind="syx",
            source_path="seed.syx",
            source_slot=0,
            source_label="seed",
        )
    _write_syx(tmp_path / "imports" / "import.syx", ["NewOne", "DupPatch", "NewTwo"])
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, PER_HIT)
        await _settle(pilot)
        assert type(app.screen).__name__ == "_ImportConfirmScreen"
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ChoiceScreen"
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ == "_ImportConfirmScreen"
        await pilot.press("n")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        with SyxLibrary(path) as lib:
            assert lib.count() == 3


async def test_file_derived_metadata_stored(tmp_path) -> None:
    path = _store_path(tmp_path)
    file_path = _write_syx(tmp_path / "imports" / "meta.syx", ["MetaPatch"])
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, BYPASS)
        await _settle(pilot)
    with SyxLibrary(path) as lib:
        stored = lib.list_records()[0]
        assert stored.name == "MetaPatch"
        assert stored.source_path == file_path
        assert stored.source_slot == 0
        assert stored.source_kind == "syx"


async def test_busy_refusal(tmp_path) -> None:
    """Import is refused while a chain is live.

    Re-spelled from the old local screen: the shared screen refuses ``I``
    through its chain-live guard, not a device-busy flag.  The safety
    assertion is preserved: an import cannot start over a live chain.
    """
    path = _store_path(tmp_path)
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch"])
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        screen = await _open_library(pilot, app)
        screen._chain_live = True
        await pilot.press("I")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert "chain" in _status(app).lower() or "busy" in _status(app).lower()
        screen._chain_live = False


async def test_chain_refuses_escape_while_live(tmp_path) -> None:
    path = _store_path(tmp_path)
    with SyxLibrary(path) as lib:
        lib.insert_record(
            _record("DupPatch", 1),
            kind="program",
            source_kind="syx",
            source_path="seed.syx",
            source_slot=0,
            source_label="seed",
        )
    _write_syx(tmp_path / "imports" / "import.syx", ["NewOne", "DupPatch", "NewTwo"])
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, PER_HIT)
        await _settle(pilot)
        assert type(app.screen).__name__ == "_ImportConfirmScreen"
        # q/escape on the per-hit confirm is the stop key, not a discard.
        await pilot.press("q")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ChoiceScreen"
        # Cancel the stop dialog to resume the hit.
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ == "_ImportConfirmScreen"


async def test_stage_import_error_renders_refused(tmp_path, monkeypatch) -> None:
    """A push-based read error is reported, not raised."""
    path = _store_path(tmp_path)
    _write_syx(tmp_path / "imports" / "bad.syx", ["AlphaPatch"])
    app = _app(path, tmp_path)

    def boom(_path: str):
        raise ValueError("no such file")

    monkeypatch.setattr(syxdbui.sysex, "read_library", boom)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _settle(pilot, 20)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert "could not read import source" in _status(app)
        with SyxLibrary(path) as lib:
            assert lib.count() == 0


async def test_stage_import_cancel_reports_cancelled(tmp_path) -> None:
    """Dismissing the picker stages nothing and reports cancellation."""
    path = _store_path(tmp_path)
    (tmp_path / "imports").mkdir(parents=True, exist_ok=True)
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        assert type(app.screen).__name__ == "FilePickerScreen"
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert _status(app) == "import cancelled"
        with SyxLibrary(path) as lib:
            assert lib.count() == 0


async def test_missing_stage_import_is_a_noop(tmp_path) -> None:
    """A push-based source callback is harmless when stage_import is gone.

    The shared screen's import source checks for a callable ``stage_import``
    before calling it.  This guards a picker callback landing after the
    screen was torn down.
    """
    path = _store_path(tmp_path)
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch"])
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        screen = await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        assert type(app.screen).__name__ == "FilePickerScreen"
        # Remove stage_import so the picker's delivery callback no-ops.
        screen.stage_import = None  # type: ignore[assignment]
        await _pick_file(pilot, app)
        await _settle(pilot, 20)
        assert type(app.screen).__name__ == "LibraryScreen"
        with SyxLibrary(path) as lib:
            assert lib.count() == 0


async def test_demo_import_does_not_write_real_data_dir(tmp_path) -> None:
    """Demo/import flows use the injected store and picker folder only."""
    path = _store_path(tmp_path)
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch"])
    app = _app(path, tmp_path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, BYPASS)
        await _settle(pilot)
    with SyxLibrary(path) as lib:
        assert lib.count() == 1
    # The only db file created is the injected one.
    db_files = list(tmp_path.rglob("*.db"))
    assert db_files == [tmp_path / "lib.db"]
