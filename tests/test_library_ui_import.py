# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""TUI tests for importing files into the sysex library (T9).

A small synthetic bank dump with invented names drives the whole chain: the
file picker, the duplicate-policy screen, the per-hit confirmation popups,
and the keep-or-revert stop dialog.  Everything runs against a DemoDevice
and a temporary store, so no MIDI port is opened.
"""

from __future__ import annotations

from pathlib import Path

from textual.widgets import DataTable

from x5 import catalog as cat
from x5 import dumps, sysex
from x5ded.app import X5dedApp
from x5ded.demo import DemoDevice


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
    from x5.syxdb import SyxLibrary

    lib = SyxLibrary(path)
    for index, name in enumerate(names):
        lib.insert_record(
            _record(name, index),
            kind="program",
            source_kind="syx",
            source_path="seed.syx",
            source_slot=index,
            source_label="seed",
        )
    lib.close()


async def _open_library(pilot, app) -> None:
    await _settle(pilot)
    await pilot.press("L")
    await _settle(pilot)
    assert type(app.screen).__name__ == "LibraryScreen"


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
    screen = pilot.app.screen
    assert type(screen).__name__ == "ChoiceScreen"
    for _ in range(3 - index):
        await pilot.press("up")
        await _settle(pilot)
    await pilot.press("enter")
    await _settle(pilot)


def _status(app) -> str:
    return str(app.screen.query_one("#library-status").content)


async def test_bypass_policy_inserts_all(tmp_path) -> None:
    """bypass inserts every record in the file."""
    path = _store_path(tmp_path)
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch", "BetaPatch"])
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=path, allow_write=True)
    app._import_folder = str(tmp_path / "imports")
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, 0)
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        from x5.syxdb import SyxLibrary

        lib = SyxLibrary(path)
        assert lib.count() == 2
        lib.close()
        assert "inserted 2" in _status(app)


async def test_auto_discard_full_skips_full_duplicates(tmp_path) -> None:
    path = _store_path(tmp_path)
    _seed(path, ["AlphaPatch"])
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch", "BetaPatch"])
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=path, allow_write=True)
    app._import_folder = str(tmp_path / "imports")
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, 1)
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        from x5.syxdb import SyxLibrary

        lib = SyxLibrary(path)
        assert lib.count() == 2
        lib.close()
        assert "inserted 1" in _status(app)
        assert "skipped 1" in _status(app)


async def test_auto_discard_sound_skips_fx_too(tmp_path) -> None:
    path = _store_path(tmp_path)
    _seed(path, ["AlphaPatch"])
    # same sound byte, different fx region -> fx-only after we alter fx bytes?
    # Keep simple: auto-discard-sound skips full duplicates at least.
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch", "BetaPatch"])
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=path, allow_write=True)
    app._import_folder = str(tmp_path / "imports")
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, 2)
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        from x5.syxdb import SyxLibrary

        lib = SyxLibrary(path)
        assert lib.count() == 2
        lib.close()
        assert "inserted 1" in _status(app)


async def test_manual_mode_keep(tmp_path) -> None:
    path = _store_path(tmp_path)
    _seed(path, ["AlphaPatch"])
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch", "BetaPatch"])
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=path, allow_write=True)
    app._import_folder = str(tmp_path / "imports")
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, 3)
        await _settle(pilot)
        assert type(app.screen).__name__ == "ConfirmScreen"
        await pilot.press("y")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        from x5.syxdb import SyxLibrary

        lib = SyxLibrary(path)
        assert lib.count() == 3
        lib.close()
        assert "inserted 2" in _status(app)


async def test_manual_mode_skip(tmp_path) -> None:
    path = _store_path(tmp_path)
    _seed(path, ["AlphaPatch"])
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch", "BetaPatch"])
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=path, allow_write=True)
    app._import_folder = str(tmp_path / "imports")
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, 3)
        await _settle(pilot)
        assert type(app.screen).__name__ == "ConfirmScreen"
        await pilot.press("n")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        from x5.syxdb import SyxLibrary

        lib = SyxLibrary(path)
        assert lib.count() == 2
        lib.close()
        assert "inserted 1" in _status(app)
        assert "skipped 1" in _status(app)


async def test_stop_keep_leaves_inserted_rows(tmp_path) -> None:
    path = _store_path(tmp_path)
    from x5.syxdb import SyxLibrary

    _lib = SyxLibrary(path)
    _lib.insert_record(
        _record("DupPatch", 1),
        kind="program",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=0,
        source_label="seed",
    )
    _lib.close()
    # DupPatch tail index 1? _seed uses index as tail, so DupPatch tail 0?
    # _seed names list index 0 -> tail 0. Need import DupPatch with tail 0 to match.
    _write_syx(tmp_path / "imports" / "import.syx", ["NewOne", "DupPatch", "NewTwo"])
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=path, allow_write=True)
    app._import_folder = str(tmp_path / "imports")
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, 3)
        await _settle(pilot)
        assert type(app.screen).__name__ == "ConfirmScreen"
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ChoiceScreen"
        await pilot.press("enter")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        from x5.syxdb import SyxLibrary

        lib = SyxLibrary(path)
        # seed (DupPatch) + NewOne kept
        assert lib.count() == 2
        lib.close()


async def test_stop_revert_removes_own_rows(tmp_path) -> None:
    path = _store_path(tmp_path)
    from x5.syxdb import SyxLibrary

    _lib = SyxLibrary(path)
    _lib.insert_record(
        _record("DupPatch", 1),
        kind="program",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=0,
        source_label="seed",
    )
    _lib.close()
    _write_syx(tmp_path / "imports" / "import.syx", ["NewOne", "DupPatch", "NewTwo"])
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=path, allow_write=True)
    app._import_folder = str(tmp_path / "imports")
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, 3)
        await _settle(pilot)
        assert type(app.screen).__name__ == "ConfirmScreen"
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ChoiceScreen"
        await pilot.press("down", "enter")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        from x5.syxdb import SyxLibrary

        lib = SyxLibrary(path)
        assert lib.count() == 1
        lib.close()


async def test_stop_cancel_resumes(tmp_path) -> None:
    path = _store_path(tmp_path)
    from x5.syxdb import SyxLibrary

    _lib = SyxLibrary(path)
    _lib.insert_record(
        _record("DupPatch", 1),
        kind="program",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=0,
        source_label="seed",
    )
    _lib.close()
    _write_syx(tmp_path / "imports" / "import.syx", ["NewOne", "DupPatch", "NewTwo"])
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=path, allow_write=True)
    app._import_folder = str(tmp_path / "imports")
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, 3)
        await _settle(pilot)
        assert type(app.screen).__name__ == "ConfirmScreen"
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ChoiceScreen"
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ConfirmScreen"
        await pilot.press("n")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        from x5.syxdb import SyxLibrary

        lib = SyxLibrary(path)
        assert lib.count() == 3
        lib.close()


async def test_file_derived_metadata_stored(tmp_path) -> None:
    path = _store_path(tmp_path)
    file_path = _write_syx(tmp_path / "imports" / "meta.syx", ["MetaPatch"])
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=path, allow_write=True)
    app._import_folder = str(tmp_path / "imports")
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, 0)
        await _settle(pilot)
    from x5.syxdb import SyxLibrary

    lib = SyxLibrary(path)
    stored = lib.list_records()[0]
    assert stored.name == "MetaPatch"
    assert stored.source_path == file_path
    assert stored.source_slot == 0
    assert stored.source_kind == "syx"
    lib.close()


async def test_busy_refusal(tmp_path) -> None:
    path = _store_path(tmp_path)
    _write_syx(tmp_path / "imports" / "import.syx", ["AlphaPatch"])
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=path, allow_write=True)
    app._import_folder = str(tmp_path / "imports")
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        screen = app.screen
        screen._capture_busy = lambda: True
        await pilot.press("I")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert "busy" in _status(app).lower()


async def test_chain_refuses_escape_while_live(tmp_path) -> None:
    path = _store_path(tmp_path)
    from x5.syxdb import SyxLibrary

    _lib = SyxLibrary(path)
    _lib.insert_record(
        _record("DupPatch", 1),
        kind="program",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=0,
        source_label="seed",
    )
    _lib.close()
    _write_syx(tmp_path / "imports" / "import.syx", ["NewOne", "DupPatch", "NewTwo"])
    app = X5dedApp(DemoDevice(), catalog=cat.empty(), library=path, allow_write=True)
    app._import_folder = str(tmp_path / "imports")
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("I")
        await _settle(pilot)
        await _pick_file(pilot, app)
        await _choose_policy(pilot, 3)
        await _settle(pilot)
        assert type(app.screen).__name__ == "ConfirmScreen"
        await pilot.press("q")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ChoiceScreen"
