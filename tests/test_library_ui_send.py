# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#

"""TUI tests for sending library records to the unit (T12).

A synthetic library store drives the ``i`` key: the filtered rows become a
``sysex.SourceBank`` that flows through the app's existing
``_prepare_import_plan`` → ``WriteConfirmScreen`` → ``_import_worker`` path.
Everything runs against a :class:`TransferDevice` and a temporary store, so
no MIDI port is opened and no second write executor is introduced. The
browser is the shared :class:`vinsynlib.ui.library.LibraryScreen`,
constructed by :func:`x5ded.syxdbui.build_library_screen`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from textual.widgets import Static

from x5 import catalog as cat
from x5 import dumps
from x5ded.app import WriteConfirmScreen, X5dedApp
from x5ded.syxdbui import build_library_screen


async def _settle(pilot, times: int = 40) -> None:
    for _ in range(times):
        await pilot.pause()


def _store_path(tmp_path: Path) -> str:
    return str(tmp_path / "lib.db")


def _record(name: str, tail: int = 0) -> bytes:
    data = bytearray(dumps.PROGRAM_RECORD)
    data[:10] = name.encode()[:10].ljust(10)
    if len(data) > 10:
        data[10] = tail & 0x7F
    return bytes(data)


def _seed(path: str, names: list[str]) -> None:
    from x5.syxdb import SyxLibrary

    lib = SyxLibrary(path)
    for index, name in enumerate(names):
        lib.insert_record(
            _record(name, index),
            kind="program",
            source_kind="syx",
            source_path="seed.syx",
            source_slot=None,
            source_label="seed",
        )
    lib.close()


def _backup(monkeypatch, tmp_path):
    def fake_save(**kwargs):
        path = tmp_path / "backup.json"
        path.write_text("{}", encoding="utf-8")
        return str(path)

    from x5 import backup

    monkeypatch.setattr(backup, "save", fake_save)


def _device():
    from tests.test_transfer_app import TransferDevice

    return TransferDevice()


async def _open_library(pilot, app) -> None:
    """Push the shared library screen and wait until it is on top."""
    await _settle(pilot)
    app.push_screen(build_library_screen(app))
    for _ in range(200):
        await pilot.pause()
        if type(app.screen).__name__ == "LibraryScreen":
            break
    assert type(app.screen).__name__ == "LibraryScreen"


async def test_send_lands_and_readback_verifies(tmp_path, monkeypatch) -> None:
    """A fake send writes through the import path and the slot now holds it."""
    path = _store_path(tmp_path)
    _seed(path, ["SendAlpha", "SendBeta"])
    _backup(monkeypatch, tmp_path)
    device = _device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("i")
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 60)
    assert [target for target, _record in device.writes] == [0, 1]
    assert device.records[0][:10].rstrip() == b"SendAlpha"
    assert device.records[1][:10].rstrip() == b"SendBeta"
    assert len(app._undo_log) == 2
    from x5.syxdb import SyxLibrary

    lib = SyxLibrary(path)
    assert lib.count() == 2
    lib.close()


async def test_send_refused_when_unarmed(tmp_path) -> None:
    """With the gate locked, ``i`` refuses and sends nothing."""
    path = _store_path(tmp_path)
    _seed(path, ["SendAlpha"])
    device = _device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=False)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("i")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        status = str(app.screen.query_one("#library-status", Static).content)
        assert "locked" in status.lower() or "refused" in status.lower()
    assert device.writes == []


async def test_send_duplicate_target_reported_on_library_line(tmp_path) -> None:
    """Two rows both from slot 0 refuse on the line the user can see."""
    path = _store_path(tmp_path)
    from x5.syxdb import SyxLibrary

    lib = SyxLibrary(path)
    for index, (name, source_path) in enumerate(
        [("DupAlpha", "one.syx"), ("DupBeta", "two.syx")]
    ):
        lib.insert_record(
            _record(name, index),
            kind="program",
            source_kind="syx",
            source_path=source_path,
            source_slot=0,
            source_label="seed",
        )
    lib.close()
    device = _device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("i")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert not isinstance(app.screen, WriteConfirmScreen)
        status = str(app.screen.query_one("#library-status", Static).content)
        assert "send:" in status
        assert "duplicate target" in status
    assert device.writes == []


def test_library_send_unwired_raises() -> None:
    """A missing bank refuses out loud instead of returning silently."""
    app = X5dedApp(_device(), catalog=cat.empty(), allow_write=True)
    with pytest.raises(ValueError, match=r"^send is not wired$"):
        app.library_send(None)


def test_library_send_locked_gate_raises() -> None:
    """A locked gate refuses out loud with the gate's own sentence."""
    from x5 import messages as m
    from x5 import sysex

    app = X5dedApp(_device(), catalog=cat.empty(), allow_write=False)
    bank = sysex.SourceBank(
        index=0,
        kind="program",
        label="seed",
        records=(
            sysex.LibraryRecord(
                function=m.Function.PROGRAM_DUMP,
                kind="program",
                slot=0,
                record=_record("Solo", 0),
                source="seed",
            ),
        ),
    )
    with pytest.raises(ValueError, match="write gate is locked"):
        app.library_send(bank)


async def test_real_names_reach_writer(tmp_path, monkeypatch) -> None:
    """The bytes the writer receives carry the library row's real name."""
    path = _store_path(tmp_path)
    _seed(path, ["RealNameX"])
    _backup(monkeypatch, tmp_path)
    device = _device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("i")
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 60)
    assert device.writes
    assert device.writes[0][1][:10].rstrip() == b"RealNameX"


async def test_send_filtered_rows_only(tmp_path, monkeypatch) -> None:
    """Only the rows surviving the search are sent."""
    path = _store_path(tmp_path)
    _seed(path, ["AlphaKeep", "BetaDrop", "GammaKeep"])
    _backup(monkeypatch, tmp_path)
    device = _device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("slash")
        await _settle(pilot)
        app.screen.dismiss("Keep")
        await _settle(pilot)
        await pilot.press("i")
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 60)
    assert len(device.writes) == 2
    names = {w[1][:10].rstrip() for w in device.writes}
    assert names == {b"AlphaKeep", b"GammaKeep"}


async def test_store_unchanged_by_send(tmp_path, monkeypatch) -> None:
    """Sending does not add, remove or alter library rows."""
    path = _store_path(tmp_path)
    _seed(path, ["SendAlpha", "SendBeta"])
    _backup(monkeypatch, tmp_path)
    device = _device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("i")
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 60)
    from x5.syxdb import SyxLibrary

    lib = SyxLibrary(path)
    assert lib.count() == 2
    assert [r.name for r in lib.list_records()] == ["SendAlpha", "SendBeta"]
    lib.close()


async def test_send_uses_import_path_writer(tmp_path, monkeypatch) -> None:
    """The writer invoked is the import path's ``write_program_record``."""
    path = _store_path(tmp_path)
    _seed(path, ["SendAlpha"])
    _backup(monkeypatch, tmp_path)
    device = _device()
    calls = {"n": 0}
    original = device.write_program_record

    def wrapped(record, destination, *, timeout=None):
        calls["n"] += 1
        return original(record, destination, timeout=timeout)

    device.write_program_record = wrapped
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("i")
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 60)
    assert calls["n"] == 1


async def test_send_chain_refusal(tmp_path) -> None:
    """While a chain is live, ``i`` refuses."""
    path = _store_path(tmp_path)
    _seed(path, ["SendAlpha"])
    device = _device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        screen = app.screen
        screen._import_token = object()
        screen._chain_live = True
        await pilot.press("i")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert (
            "chain is live"
            in str(app.screen.query_one("#library-status", Static).content).lower()
        )
    assert device.writes == []


async def test_send_refused_for_mixed_kinds(tmp_path) -> None:
    """A selection holding two kinds is refused; nothing is sent."""
    path = _store_path(tmp_path)
    from x5.syxdb import SyxLibrary

    lib = SyxLibrary(path)
    lib.insert_record(
        _record("ProgOne", 0),
        kind="program",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=0,
        source_label="seed",
    )
    combo = bytearray(dumps.COMBINATION_RECORD)
    combo[:10] = b"ComboOne  "[:10]
    lib.insert_record(
        bytes(combo),
        kind="combination",
        source_kind="syx",
        source_path="seed.syx",
        source_slot=0,
        source_label="seed",
    )
    lib.close()
    device = _device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("i")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        status = str(app.screen.query_one("#library-status", Static).content).lower()
        assert "single record kind" in status
    assert device.writes == []


async def test_erase_confirmed_removes_row(tmp_path) -> None:
    """``E`` asks for confirmation through the shared confirm screen."""
    path = _store_path(tmp_path)
    _seed(path, ["EraseMe"])
    device = _device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("E")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ConfirmScreen"
        await pilot.press("y")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert (
            "erased row"
            in str(app.screen.query_one("#library-status", Static).content).lower()
        )
    from x5.syxdb import SyxLibrary

    lib = SyxLibrary(path)
    assert lib.count() == 0
    lib.close()


async def test_erase_refused_while_chain_live(tmp_path) -> None:
    """While a chain is live, ``E`` refuses and the row stays."""
    path = _store_path(tmp_path)
    _seed(path, ["KeepMe"])
    device = _device()
    app = X5dedApp(device, catalog=cat.empty(), library=path, allow_write=True)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        screen = app.screen
        screen._import_token = object()
        screen._chain_live = True
        await pilot.press("E")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert (
            "chain is live"
            in str(app.screen.query_one("#library-status", Static).content).lower()
        )
    from x5.syxdb import SyxLibrary

    lib = SyxLibrary(path)
    assert lib.count() == 1
    lib.close()
