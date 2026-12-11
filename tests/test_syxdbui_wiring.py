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

"""The library screen factory wires the x5ded seams into the shared screen.

The factory is tested directly: no Textual app is mounted, and the import
picker is driven through a fake ``push_screen`` that records the callback. The
shared screen itself is replaced by a small capture double where the test cares
about construction rather than Textual behaviour.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Any

import pytest

from x5 import config as cfg
from x5 import dumps, syxdb
from x5 import messages as m
from x5ded import syxdbui
from x5ded.syxdblib import X5CaptureSource, X5Previewer, X5Sender


class FakeBusyGate:
    """A busy gate double with the check/is_busy surface the adapters read."""

    def __init__(self, *, refuse: str | None = None, busy: bool = False) -> None:
        self._refuse = refuse
        self._busy = busy

    def check(self) -> str | None:
        return self._refuse

    def is_busy(self) -> bool:
        return self._busy


class FakeWriteGate:
    """A write gate double with the armed/refuse/describe/toggle surface."""

    def __init__(self, *, armed: bool = True) -> None:
        self.armed = armed

    def refuse(self, what: str) -> str:
        return f"{what} blocked"

    def describe(self) -> str:
        return "armed" if self.armed else "locked"

    def toggle(self) -> bool:
        self.armed = not self.armed
        return self.armed


_MISSING = object()


class FakeApp:
    """The smallest app surface the factory reads.

    The import tests replace ``screen`` with a stage recorder; ``push_screen``
    records the picker and callback so the test can drive the dismissal.
    """

    def __init__(
        self, *, library: Any = _MISSING, config_path: str | None = None
    ) -> None:
        self.library = (
            SimpleNamespace(list_records=lambda: []) if library is _MISSING else library
        )
        self.device = SimpleNamespace(name="fake-device")
        self.favorites = SimpleNamespace(name="fake-favorites")
        self._exchange = threading.Lock()
        self._busy_gate = FakeBusyGate()
        self._write_gate = FakeWriteGate()
        self._config_path = config_path
        self._busy = False
        self.screen = SimpleNamespace()
        self.pushed: list[tuple[Any, Any]] = []
        self.sent: list[Any] = []

    def library_send(self, bank: Any, screen: Any = None) -> None:
        self.sent.append((bank, screen))

    def push_screen(self, screen: Any, callback: Any = None) -> Any:
        self.pushed.append((screen, callback))
        return screen


class StageRecorder:
    """A screen double that records ``stage_import`` calls."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def stage_import(self, rows: Any = None, *, error: str | None = None) -> None:
        self.calls.append({"rows": rows, "error": error})


def _capture_screen(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Replace the shared screen with a constructor that captures its args."""
    captured: dict[str, Any] = {}

    class DummyScreen:
        def __init__(self, library: Any, **kwargs: Any) -> None:
            captured["library"] = library
            captured["kwargs"] = kwargs

    monkeypatch.setattr(syxdbui, "_SharedLibraryScreen", DummyScreen)
    return captured


def _record(name: str, width: int, fill: int = 0) -> bytes:
    data = bytearray(width)
    data[: m.NAME_LEN] = m.encode_name(name)
    if width > m.NAME_LEN:
        data[m.NAME_LEN] = fill & 0x7F
    return bytes(data)


def test_build_library_screen_uses_injected_store(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _capture_screen(monkeypatch)
    store = SimpleNamespace(list_records=lambda: [])
    app = FakeApp(library=store)

    screen = syxdbui.build_library_screen(app)

    assert isinstance(screen, object)
    assert captured["library"] is store


def test_build_library_screen_none_opens_bound_store(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _capture_screen(monkeypatch)
    opened: list[tuple[Any, ...]] = []
    sentinel = object()

    def fake_open(*args: Any, **kwargs: Any) -> Any:
        opened.append((args, kwargs))
        return sentinel

    monkeypatch.setattr(syxdbui.syxdb, "SyxLibrary", fake_open)
    app = FakeApp(library=None)

    syxdbui.build_library_screen(app)

    assert opened == [((), {})]
    assert captured["library"] is sentinel


def test_build_library_screen_opens_path_through_bound_store(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured = _capture_screen(monkeypatch)
    path = tmp_path / "library.db"
    app = FakeApp(library=str(path))

    syxdbui.build_library_screen(app)

    library = captured["library"]
    assert isinstance(library, syxdb.SyxLibrary)
    from x5.codec import X5Codec

    assert isinstance(library.codec, X5Codec)
    row_id = library.insert_record(bytes(dumps.PROGRAM_RECORD), kind=syxdb.PROGRAM)
    assert row_id > 0
    assert library.get(row_id) is not None
    library.close()


def test_build_library_screen_refuses_non_path_non_store() -> None:
    app = FakeApp(library=object())

    with pytest.raises(ValueError, match="library must be a store or a path"):
        syxdbui.build_library_screen(app)


def test_build_library_screen_wires_adapters_and_seams(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _capture_screen(monkeypatch)
    app = FakeApp(config_path="/tmp/x5ded-config.toml")  # noqa: S108

    syxdbui.build_library_screen(app)

    kwargs = captured["kwargs"]
    capture = kwargs["capture_source"]
    previewer = kwargs["previewer"]
    sender_send = kwargs["send_handler"]

    assert isinstance(capture, X5CaptureSource)
    assert capture._device is app.device
    assert capture._exchange is app._exchange
    assert capture._busy_gate is app._busy_gate
    assert capture._favorites is app.favorites
    assert capture._is_busy() is False
    app._busy = True
    assert capture._is_busy() is True

    assert isinstance(previewer, X5Previewer)
    assert previewer._device is app.device
    assert previewer._exchange is app._exchange
    assert previewer._busy_gate is app._busy_gate
    assert previewer._write_gate is app._write_gate
    assert previewer._is_busy() is True
    assert callable(previewer._autoplay)

    assert isinstance(sender_send, type(app.library_send)) or callable(sender_send)
    # The send handler is the bound method of an X5Sender wired to the app.
    sender = sender_send.__self__
    assert isinstance(sender, X5Sender)
    assert sender._send == app.library_send
    assert sender._write_gate is app._write_gate

    assert kwargs["favorites"] is app.favorites
    assert kwargs["write_gate"] is app._write_gate
    assert kwargs["ui_state_path"] == "/tmp/x5ded-config.toml"  # noqa: S108
    assert kwargs["ui_state_settings"] is cfg.settings()
    assert kwargs["row_note"] is syxdbui._row_note
    assert "extra_column" not in kwargs or kwargs["extra_column"] is None
    assert callable(kwargs["import_source"])


def test_build_library_screen_passes_app_lock_to_both_adapters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _capture_screen(monkeypatch)
    app = FakeApp()
    app._lock = threading.RLock()

    syxdbui.build_library_screen(app)

    kwargs = captured["kwargs"]
    assert kwargs["capture_source"]._lock is app._lock
    assert kwargs["previewer"]._lock is app._lock


def test_row_note_shows_digests_for_store_row() -> None:
    record = SimpleNamespace(sound_digest="a" * 32, full_digest="b" * 32)

    note = syxdbui._row_note(record)

    assert note == f"sound {'a' * 16} · full {'b' * 16}"


def test_row_note_empty_for_bytes() -> None:
    assert syxdbui._row_note(b"\x00\x01\x02") == ""


def test_row_note_infers_program_kind_from_width() -> None:
    raw = _record("Init", dumps.PROGRAM_RECORD, 7)

    note = syxdbui._row_note(raw)

    assert note == (
        f"sound {syxdb.sound_digest(raw, 'program')[:16]} · "
        f"full {syxdb.full_digest(raw)[:16]}"
    )


def test_row_note_infers_combination_kind_from_width() -> None:
    raw = _record("Init", dumps.COMBINATION_RECORD, 5)

    note = syxdbui._row_note(raw, None)

    assert note == (
        f"sound {syxdb.sound_digest(raw, 'combination')[:16]} · "
        f"full {syxdb.full_digest(raw)[:16]}"
    )


def test_row_note_computes_for_bytes_with_match_kind() -> None:
    raw = _record("Init", dumps.PROGRAM_RECORD, 7)
    match = SimpleNamespace(row=SimpleNamespace(kind="program"))

    note = syxdbui._row_note(raw, match)

    assert note == (
        f"sound {syxdb.sound_digest(raw, 'program')[:16]} · "
        f"full {syxdb.full_digest(raw)[:16]}"
    )


def test_autoplay_reader_reads_toggle(tmp_path: Any) -> None:
    config_path = str(tmp_path / "config.toml")
    reader = syxdbui._autoplay_reader(config_path)

    assert reader() is False
    cfg.save_ui_state("library.autoplay", True, config_path)
    assert reader() is True
    cfg.save_ui_state("library.autoplay", False, config_path)
    assert reader() is False


def test_autoplay_reader_false_without_path() -> None:
    assert syxdbui._autoplay_reader(None)() is False


def test_import_source_opens_picker_and_stages_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _capture_screen(monkeypatch)
    app = FakeApp()
    stage = StageRecorder()
    app.screen = stage
    syxdbui.build_library_screen(app)
    import_source = captured["kwargs"]["import_source"]

    program = _record("Prog One", dumps.PROGRAM_RECORD, 1)
    combination = _record("Comb One", dumps.COMBINATION_RECORD, 2)
    library = SimpleNamespace(
        banks=[
            SimpleNamespace(
                kind="program",
                label="Bank A",
                records=[
                    SimpleNamespace(record=program, slot=3, kind="program", source="A")
                ],
            ),
            SimpleNamespace(
                kind="combination",
                label="Bank C",
                records=[
                    SimpleNamespace(
                        record=combination,
                        slot=7,
                        kind="combination",
                        source="C",
                    )
                ],
            ),
        ]
    )
    monkeypatch.setattr(syxdbui.sysex, "read_library", lambda path: library)

    import_source()

    assert len(app.pushed) == 1
    picker, callback = app.pushed[0]
    from x5ded.transferui import FilePickerScreen

    assert isinstance(picker, FilePickerScreen)
    assert callable(callback)

    callback("/tmp/sounds.sqs")  # noqa: S108

    assert len(stage.calls) == 1
    assert stage.calls[0]["error"] is None
    rows = stage.calls[0]["rows"]
    assert len(rows) == 2
    assert rows[0].name == m.decode_name(program[: m.NAME_LEN])
    assert rows[0].record == program
    assert rows[0].kind == "program"
    assert rows[0].slot == 3
    assert rows[0].source_kind == "sqs"
    assert rows[0].source_path == "/tmp/sounds.sqs"  # noqa: S108
    assert rows[0].source_label == "Bank A"
    assert rows[1].name == m.decode_name(combination[: m.NAME_LEN])
    assert rows[1].record == combination
    assert rows[1].kind == "combination"
    assert rows[1].slot == 7
    assert rows[1].source_kind == "sqs"
    assert rows[1].source_path == "/tmp/sounds.sqs"  # noqa: S108
    assert rows[1].source_label == "Bank C"


def test_import_source_stages_syx_source_kind(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _capture_screen(monkeypatch)
    app = FakeApp()
    stage = StageRecorder()
    app.screen = stage
    syxdbui.build_library_screen(app)
    import_source = captured["kwargs"]["import_source"]
    record = _record("Prog", dumps.PROGRAM_RECORD, 1)
    monkeypatch.setattr(
        syxdbui.sysex,
        "read_library",
        lambda path: SimpleNamespace(
            banks=[
                SimpleNamespace(
                    label="bank",
                    records=[SimpleNamespace(record=record, slot=0, kind="program")],
                )
            ]
        ),
    )

    import_source()
    app.pushed[0][1]("/tmp/sounds.SYX")  # noqa: S108

    assert stage.calls[0]["rows"][0].source_kind == "syx"


def test_import_source_dismissal_stages_cancel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _capture_screen(monkeypatch)
    app = FakeApp()
    stage = StageRecorder()
    app.screen = stage
    syxdbui.build_library_screen(app)

    captured["kwargs"]["import_source"]()
    _picker, callback = app.pushed[0]
    callback(None)

    assert stage.calls == [{"rows": None, "error": None}]


def test_import_source_read_error_stages_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _capture_screen(monkeypatch)
    app = FakeApp()
    stage = StageRecorder()
    app.screen = stage
    syxdbui.build_library_screen(app)

    def boom(path: str) -> Any:
        raise ValueError("bad file")

    monkeypatch.setattr(syxdbui.sysex, "read_library", boom)
    captured["kwargs"]["import_source"]()
    _picker, callback = app.pushed[0]
    callback("/tmp/bad.syx")  # noqa: S108

    assert stage.calls == [{"rows": None, "error": "/tmp/bad.syx: bad file"}]  # noqa: S108


def test_import_source_missing_stage_import_is_noop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _capture_screen(monkeypatch)
    app = FakeApp()
    app.screen = SimpleNamespace()  # no stage_import
    syxdbui.build_library_screen(app)
    monkeypatch.setattr(
        syxdbui.sysex,
        "read_library",
        lambda path: (_ for _ in ()).throw(AssertionError("should not read")),
    )

    captured["kwargs"]["import_source"]()
    _picker, callback = app.pushed[0]

    callback(None)  # dismissal
    callback("/tmp/anything.syx")  # noqa: S108  # no stage_import => no-op
