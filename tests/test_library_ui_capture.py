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

"""TUI tests for capturing the unit into the sysex library (T10).

A fake device serves small, invented whole banks; the app is built the way
the transfer tests build it, with an injected library path and favourites
store.  Each run drives the real ``c`` key through the policy dialog, so the
busy checks, the read worker, the loading screen and the insert chain are all
exercised together.  No port is opened and no real data directory is touched.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest
from textual.widgets import DataTable

from x5 import catalog as cat
from x5 import dumps, effects, syxdb
from x5 import favorites as fav
from x5 import messages as m
from x5ded.app import X5dedApp
from x5ded.demo import DemoDevice


async def _settle(pilot, times: int = 40) -> None:
    for _ in range(times):
        await pilot.pause()


def _record(name: str, kind: str, sound: int, *, fx: bool = False) -> bytes:
    """An invented record: the sound byte makes each slot its own patch."""
    size = dumps.PROGRAM_RECORD if kind == "program" else dumps.COMBINATION_RECORD
    data = bytearray(size)
    data[: m.NAME_LEN] = name.ljust(m.NAME_LEN).encode()[: m.NAME_LEN]
    data[50] = sound & 0x7F
    if fx:
        data[effects.block_offset(kind)] ^= 0x01
    return bytes(data)


def _bulk(bank_id: str, records: list[bytes]) -> dumps.BulkDump:
    kind = "program" if bank_id == "A" else "combination"
    return dumps.BulkDump(
        function=(
            m.Function.ALL_PROGRAM_DUMP
            if kind == "program"
            else m.Function.ALL_COMBINATION_DUMP
        ),
        bank_id=bank_id,
        leading=0,
        record_size=(
            dumps.PROGRAM_RECORD if kind == "program" else dumps.COMBINATION_RECORD
        ),
        records=tuple(records),
    )


class CaptureDevice(DemoDevice):
    """The demo unit with loggable banks, named refusals and a hold gate."""

    def __init__(
        self,
        *,
        a: dumps.BulkDump | None = None,
        c: dumps.BulkDump | None = None,
        fail: dict[str, str] | None = None,
        hold: threading.Event | None = None,
    ) -> None:
        super().__init__()
        self.a = a or _bulk(
            "A", [_record(f"Wisp {i:02d}", "program", i) for i in range(100)]
        )
        self.c = c or _bulk(
            "C", [_record(f"Drift {i:02d}", "combination", i) for i in range(100)]
        )
        self.fail = fail or {}
        self.hold = hold
        self.reads: list[str] = []

    def read_bank_dump(self, bank_id: str, *, timeout: Any = None) -> dumps.BulkDump:
        self.reads.append(bank_id)
        if bank_id in self.fail:
            raise RuntimeError(self.fail[bank_id])
        if self.hold is not None and bank_id == "A":
            self.hold.wait(5.0)
        return self.a if bank_id == "A" else self.c


def _rows(path: str) -> list[Any]:
    with syxdb.SyxLibrary(path) as library:
        return library.list_records(order="id")


def _status(app: X5dedApp, screen: Any = None) -> str:
    target = app.screen if screen is None else screen
    return str(target.query_one("#library-status").content)


async def _open_library(pilot, app: X5dedApp) -> Any:
    await _settle(pilot)
    await pilot.press("L")
    await _settle(pilot)
    assert type(app.screen).__name__ == "LibraryScreen"
    return app.screen


async def _choose_policy(pilot, index: int) -> None:
    assert type(pilot.app.screen).__name__ == "ChoiceScreen"
    for _ in range(3 - index):
        await pilot.press("up")
        await _settle(pilot, 5)
    await pilot.press("enter")
    await _settle(pilot)


def _app(device: CaptureDevice, path: str, favorites: Any = None) -> X5dedApp:
    return X5dedApp(
        device,
        catalog=cat.empty(),
        favorites=favorites,
        library=path,
        allow_write=True,
    )


async def test_demo_capture_inserts_both_whole_banks(tmp_path) -> None:
    """One ``c`` run reads A and C once each and lands a hundred of each."""
    path = str(tmp_path / "capture.db")
    device = CaptureDevice()
    app = _app(device, path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("c")
        await _settle(pilot)
        await _choose_policy(pilot, 0)
        await _settle(pilot, 80)
        assert type(app.screen).__name__ == "LibraryScreen"
        table = app.screen.query_one("#library-table", DataTable)
        assert table.row_count == 200
        assert device.reads == ["A", "C"]
        assert "inserted 200" in _status(app)

    rows = _rows(path)
    assert len(rows) == 200
    programs = [row for row in rows if row.kind == "program"]
    combos = [row for row in rows if row.kind == "combination"]
    assert len(programs) == len(combos) == 100
    assert [row.source_slot for row in programs] == list(range(100))
    assert [row.source_slot for row in combos] == list(range(100))
    assert {row.source_kind for row in rows} == {"device"}
    assert {row.source_label for row in programs} == {"device A"}
    assert {row.source_label for row in combos} == {"device C"}
    assert programs[0].name == "Wisp 00"
    assert combos[0].name == "Drift 00"


async def test_cancel_at_the_policy_screen_reads_nothing(tmp_path) -> None:
    """Escape on the policy dialog leaves the library and the unit alone."""
    path = str(tmp_path / "capture.db")
    device = CaptureDevice()
    app = _app(device, path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("c")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ChoiceScreen"
        await pilot.press("escape")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert "capture cancelled" in _status(app)
    assert device.reads == []
    assert _rows(path) == []


@pytest.mark.parametrize("failed", ["A", "C"])
async def test_a_refused_bank_is_named_and_the_other_still_lands(
    tmp_path, failed: str
) -> None:
    """A whole-bank refusal is named; the independent read still inserts."""
    path = str(tmp_path / "capture.db")
    device = CaptureDevice(fail={failed: "data format error"})
    app = _app(device, path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("c")
        await _settle(pilot)
        await _choose_policy(pilot, 0)
        await _settle(pilot, 80)
        assert f"device {failed}: data format error" in _status(app)
        assert "inserted 100" in _status(app)
    assert device.reads == ["A", "C"]
    rows = _rows(path)
    assert len(rows) == 100
    assert {row.source_label for row in rows} == {
        "device C" if failed == "A" else "device A"
    }


async def test_favourite_annotations_are_copied_once(tmp_path) -> None:
    """A slot's rating, tags and note travel in as a snapshot, not a link."""
    path = str(tmp_path / "capture.db")
    fav_path = str(tmp_path / "fav.db")
    with fav.Favorites(fav_path) as store:
        store.add("A", 3, name="Wisp 03", rating=4, tags="glass, warm", note="keep")
        store.add("C", 5, name="Drift 05", rating=2, tags="soft", note="combo")
    app = _app(CaptureDevice(), path, fav.Favorites(fav_path))
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("c")
        await _settle(pilot)
        await _choose_policy(pilot, 0)
        await _settle(pilot, 80)

    rows = _rows(path)
    a3 = next(row for row in rows if row.kind == "program" and row.source_slot == 3)
    c5 = next(row for row in rows if row.kind == "combination" and row.source_slot == 5)
    plain = next(row for row in rows if row.kind == "program" and row.source_slot == 4)
    assert (a3.favourite, a3.rating, a3.tags, a3.note) == (
        True,
        4,
        "glass, warm",
        "keep",
    )
    assert (c5.favourite, c5.rating, c5.tags, c5.note) == (True, 2, "soft", "combo")
    assert (plain.favourite, plain.rating, plain.tags, plain.note) == (
        False,
        0,
        "",
        "",
    )
    with fav.Favorites(fav_path) as store:
        store.set_rating("A", 3, 1)
        store.remove("C", 5)
    with syxdb.SyxLibrary(path) as library:
        assert library.get(a3.id).rating == 4
        assert library.get(c5.id).rating == 2


async def test_a_skipped_duplicate_keeps_its_own_annotations(tmp_path) -> None:
    """Auto-discard leaves the surviving row and its annotations untouched."""
    path = str(tmp_path / "capture.db")
    fav_path = str(tmp_path / "fav.db")
    with fav.Favorites(fav_path) as store:
        store.add("A", 3, name="Wisp 03", rating=1, tags="new", note="incoming")
    with syxdb.SyxLibrary(path) as library:
        seed = library.insert_record(
            _record("Wisp 03", "program", 3),
            kind="program",
            source_kind="syx",
            source_path="seed.syx",
            source_slot=3,
            source_label="seed",
        )
        library.set_rating(seed, 5)
        library.set_note(seed, "original")
    app = _app(CaptureDevice(), path, fav.Favorites(fav_path))
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("c")
        await _settle(pilot)
        await _choose_policy(pilot, 1)
        await _settle(pilot, 80)
        assert "skipped 1" in _status(app)

    rows = _rows(path)
    assert len(rows) == 200  # the seed plus 199 new rows
    survivor = next(row for row in rows if row.source_label == "seed")
    assert (survivor.rating, survivor.note, survivor.tags) == (5, "original", "")
    assert survivor.source_slot == 3


@pytest.mark.parametrize(
    ("policy", "expected", "skipped"),
    [(1, 201, False), (2, 200, True)],
)
async def test_both_auto_discard_policies_handle_an_fx_only_hit(
    tmp_path, policy: int, expected: int, skipped: bool
) -> None:
    """Full-only skips nothing here; sound-level also skips the fx-only hit."""
    path = str(tmp_path / "capture.db")
    a_records = [
        _record("Wisp 02", "program", 2, fx=True)
        if i == 2
        else _record(f"Wisp {i:02d}", "program", i)
        for i in range(100)
    ]
    with syxdb.SyxLibrary(path) as library:
        library.insert_record(
            _record("Wisp 02", "program", 2),
            kind="program",
            source_kind="syx",
            source_path="seed.syx",
            source_slot=2,
            source_label="seed",
        )
    device = CaptureDevice(a=_bulk("A", a_records))
    app = _app(device, path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("c")
        await _settle(pilot)
        await _choose_policy(pilot, policy)
        await _settle(pilot, 80)
        assert ("skipped 1" in _status(app)) is skipped
    assert len(_rows(path)) == expected


async def test_busy_refusal_before_the_policy_screen(tmp_path) -> None:
    """A live device action refuses ``c`` before any dialog is opened."""
    path = str(tmp_path / "capture.db")
    device = CaptureDevice()
    app = _app(device, path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        app.screen._capture_busy = lambda: True
        await pilot.press("c")
        await _settle(pilot)
        assert type(app.screen).__name__ == "LibraryScreen"
        assert "busy" in _status(app).lower()
    assert device.reads == []
    assert _rows(path) == []


async def test_busy_rechecked_after_the_policy_screen(tmp_path) -> None:
    """An exchange claimed while the user chose still refuses the capture."""
    path = str(tmp_path / "capture.db")
    device = CaptureDevice()
    app = _app(device, path)
    async with app.run_test() as pilot:
        await _open_library(pilot, app)
        await pilot.press("c")
        await _settle(pilot)
        assert type(app.screen).__name__ == "ChoiceScreen"
        assert app._exchange.acquire(blocking=False)
        try:
            await _choose_policy(pilot, 0)
            assert type(app.screen).__name__ == "LibraryScreen"
            assert "busy" in _status(app).lower()
        finally:
            app._exchange.release()
    assert device.reads == []
    assert _rows(path) == []


async def test_close_refused_while_the_capture_chain_is_live(tmp_path) -> None:
    """The browser will not close while the read worker and inserts run."""
    path = str(tmp_path / "capture.db")
    hold = threading.Event()
    device = CaptureDevice(hold=hold)
    app = _app(device, path)
    try:
        async with app.run_test() as pilot:
            screen = await _open_library(pilot, app)
            await pilot.press("c")
            await _settle(pilot)
            await _choose_policy(pilot, 0)
            await _settle(pilot)
            assert type(screen).__name__ == "LibraryScreen"
            assert screen.chain_live is True
            screen.action_close()
            await _settle(pilot, 5)
            # The loading screen is on top; the browser itself must not go.
            assert any(
                type(item).__name__ == "LibraryScreen" for item in app.screen_stack
            )
            assert "busy — a chain is live" in _status(app, screen)
            hold.set()
            await _settle(pilot, 80)
            assert type(app.screen).__name__ == "LibraryScreen"
            assert "inserted 200" in _status(app)
            await pilot.press("escape")
            await _settle(pilot)
            assert type(app.screen).__name__ != "LibraryScreen"
    finally:
        hold.set()
    assert len(_rows(path)) == 200


def test_capture_worker_touches_no_store_favourites_or_busy_flag() -> None:
    """Structural: every @work worker here does MIDI and hands off by thread."""
    import ast

    source = Path(__file__).resolve().parents[1] / "x5ded" / "library.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    forbidden = {
        "library",
        "_library",
        "insert_record",
        "find_matches",
        "favorites",
        "_favorites",
        "_busy",
        "_set_status",
        "_say",
    }
    workers: dict[str, set[str]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        if not any(
            (isinstance(dec, ast.Call) and getattr(dec.func, "id", "") == "work")
            or getattr(dec, "id", "") == "work"
            for dec in node.decorator_list
        ):
            continue
        names = {
            inner.attr if isinstance(inner, ast.Attribute) else inner.id
            for inner in ast.walk(node)
            if isinstance(inner, (ast.Attribute, ast.Name))
        }
        assert not names & forbidden, (
            f"worker {node.name} touches {sorted(names & forbidden)}; the "
            f"main thread owns the store, favourites and busy state"
        )
        workers[node.name] = names
    assert "_capture_worker" in workers
    body = workers["_capture_worker"]
    assert {"read_bank_dump", "call_from_thread", "release"} <= body
    capture = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "_capture_worker"
    )
    assert any(
        isinstance(inner, ast.Try)
        and any(
            isinstance(call, ast.Call) and getattr(call.func, "attr", "") == "release"
            for last in inner.finalbody
            for call in ast.walk(last)
        )
        for inner in ast.walk(capture)
    ), "the worker must free the exchange even when a bank read fails"
