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

"""The x5ded previewer adapter over the edit buffer and a read-back.

These tests exercise :class:`x5ded.syxdblib.X5Previewer` against small fakes
only: no MIDI port, no hardware, no Textual screen. The fake device records
calls in order so the load/read-back/restore/audition sequence is observable.
"""

from __future__ import annotations

import threading
from typing import Any

from vinsynlib.ui.library import (
    PREVIEW_FAILED,
    PREVIEW_MISMATCH,
    PREVIEW_REFUSED,
    PREVIEW_VERIFIED,
)
from x5 import messages as m
from x5ded.syxdblib import X5Previewer

_DEFAULT_WRITE_GATE = object()


class FakeGate:
    """A write-gate double with the armed/refuse surface the previewer reads."""

    def __init__(self, *, armed: bool = True, refusal: str = "locked") -> None:
        self.armed = armed
        self._refusal = refusal
        self.refused: list[str] = []

    def refuse(self, what: str) -> str:
        self.refused.append(what)
        return self._refusal


class FakeBusyGate:
    """A busy gate double with the check/is_busy surface."""

    def __init__(self, *, refuse: str | None = None, busy: bool = False) -> None:
        self._refuse = refuse
        self._busy = busy

    def check(self) -> str | None:
        return self._refuse

    def is_busy(self) -> bool:
        return self._busy


class FakeLock:
    """A lock double that records its acquisitions in the device call log."""

    def __init__(self, log: list[tuple[str, Any]]) -> None:
        self.log = log
        self.depth = 0

    def __enter__(self) -> FakeLock:
        self.depth += 1
        self.log.append(("lock_enter", self.depth))
        return self

    def __exit__(self, *exc: object) -> None:
        self.log.append(("lock_exit", self.depth))
        self.depth -= 1


class FakeDevice:
    """A device double that records edit-buffer and mode operations in order."""

    def __init__(  # noqa: PLR0913 -- test double with one seam per failure mode
        self,
        *,
        program_read_back: bytes | None = b"program-read",
        combination_read_back: bytes | None = b"comb-read",
        load_error: Exception | None = None,
        read_error: Exception | None = None,
        switch_error: Exception | None = None,
        audition_error: Exception | None = None,
    ) -> None:
        self.program_read_back = program_read_back
        self.combination_read_back = combination_read_back
        self.load_error = load_error
        self.read_error = read_error
        self.switch_error = switch_error
        self.audition_error = audition_error
        self.calls: list[tuple[str, Any]] = []

    def load_program_edit_buffer(self, record: bytes) -> None:
        self.calls.append(("load_program", bytes(record)))
        if self.load_error is not None:
            raise self.load_error

    def load_combination_edit_buffer(self, record: bytes) -> None:
        self.calls.append(("load_combination", bytes(record)))
        if self.load_error is not None:
            raise self.load_error

    def current_program(self) -> bytes | None:
        self.calls.append(("read_program", None))
        if self.read_error is not None:
            raise self.read_error
        return self.program_read_back

    def current_combination(self) -> bytes | None:
        self.calls.append(("read_combination", None))
        if self.read_error is not None:
            raise self.read_error
        return self.combination_read_back

    def switch_mode(self, mode: int) -> None:
        self.calls.append(("switch_mode", mode))
        if self.switch_error is not None:
            raise self.switch_error

    def audition_notes(self) -> None:
        self.calls.append(("audition", None))
        if self.audition_error is not None:
            raise self.audition_error


def _previewer(  # noqa: PLR0913 -- test helper mirrors the adapter seams
    device: Any,
    *,
    exchange: threading.Lock | None = None,
    busy_gate: Any = None,
    write_gate: Any = _DEFAULT_WRITE_GATE,
    is_busy: Any = None,
    autoplay: Any = None,
    lock: Any = None,
) -> X5Previewer:
    if write_gate is _DEFAULT_WRITE_GATE:
        write_gate = FakeGate(armed=True)
    return X5Previewer(
        device,
        exchange=threading.Lock() if exchange is None else exchange,
        busy_gate=busy_gate,
        write_gate=write_gate,
        is_busy=is_busy,
        autoplay=autoplay,
        lock=lock,
    )


def test_preview_program_verified_byte_identical_and_call_order() -> None:
    record = b"\x01\x02\x03\x04"
    device = FakeDevice(program_read_back=record)
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange)

    result = previewer.preview(record, "program")

    assert result.outcome == PREVIEW_VERIFIED
    assert result.detail == ""
    assert result.played is False
    assert device.calls == [
        ("load_program", record),
        ("read_program", None),
        ("switch_mode", m.Mode.PROGRAM),
    ]
    assert not exchange.locked()


def test_preview_combination_verified_byte_identical_and_call_order() -> None:
    record = b"\x10\x20\x30"
    device = FakeDevice(combination_read_back=record)
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange)

    result = previewer.preview(record, "combination")

    assert result.outcome == PREVIEW_VERIFIED
    assert result.detail == ""
    assert result.played is False
    assert device.calls == [
        ("load_combination", record),
        ("read_combination", None),
        ("switch_mode", m.Mode.COMBINATION),
    ]
    assert not exchange.locked()


def test_preview_program_read_back_none_is_mismatch_naming_reason() -> None:
    device = FakeDevice(program_read_back=None)
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange)

    result = previewer.preview(b"\x01\x02", "program")

    assert result.outcome == PREVIEW_MISMATCH
    assert result.outcome != PREVIEW_VERIFIED
    assert "no read-back" in result.detail.lower()
    assert result.played is False
    assert not exchange.locked()


def test_preview_program_read_back_wrong_size_is_mismatch_naming_lengths() -> None:
    device = FakeDevice(program_read_back=b"\x01")
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange)

    result = previewer.preview(b"\x01\x02\x03", "program")

    assert result.outcome == PREVIEW_MISMATCH
    assert "sent 3" in result.detail
    assert "read 1" in result.detail
    assert result.played is False
    assert not exchange.locked()


def test_preview_differing_byte_names_offset() -> None:
    record = b"\x01\x02\x03\x04"
    read_back = b"\x01\x02\xff\x04"
    device = FakeDevice(program_read_back=read_back)
    previewer = _previewer(device)

    result = previewer.preview(record, "program")

    assert result.outcome == PREVIEW_MISMATCH
    assert "2" in result.detail
    assert "differing offset" in result.detail.lower()


def test_preview_several_differences_list_all_offsets() -> None:
    record = b"\x00\x01\x02\x03\x04"
    read_back = b"\xff\x01\xee\x03\xdd"
    device = FakeDevice(combination_read_back=read_back)
    previewer = _previewer(device)

    result = previewer.preview(record, "combination")

    assert result.outcome == PREVIEW_MISMATCH
    assert "0" in result.detail
    assert "2" in result.detail
    assert "4" in result.detail
    # All differing offsets named, comma-joined.
    assert "0, 2, 4" in result.detail


def test_preview_failing_load_is_failed_restores_mode_releases_exchange() -> None:
    device = FakeDevice(load_error=RuntimeError("wire timeout"))
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange)

    result = previewer.preview(b"\x01\x02", "program")

    assert result.outcome == PREVIEW_FAILED
    assert "wire timeout" in result.detail
    assert ("switch_mode", m.Mode.PROGRAM) in device.calls
    assert not exchange.locked()


def test_preview_failing_read_back_is_failed() -> None:
    device = FakeDevice(read_error=RuntimeError("read broke"))
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange)

    result = previewer.preview(b"\x01\x02", "combination")

    assert result.outcome == PREVIEW_FAILED
    assert "read broke" in result.detail
    assert ("switch_mode", m.Mode.COMBINATION) in device.calls
    assert not exchange.locked()


def test_preview_locked_gate_refused_with_sentence_nothing_sent() -> None:
    device = FakeDevice(program_read_back=b"\x01")
    exchange = threading.Lock()
    gate = FakeGate(armed=False, refusal="the preview not sent: write gate is locked")
    previewer = _previewer(device, exchange=exchange, write_gate=gate)

    result = previewer.preview(b"\x01", "program")

    assert result.outcome == PREVIEW_REFUSED
    assert result.detail == "the preview not sent: write gate is locked"
    assert gate.refused == ["the preview"]
    assert device.calls == []
    assert not exchange.locked()


def test_preview_no_gate_refused_with_locked_sentence_nothing_sent() -> None:
    device = FakeDevice(program_read_back=b"\x01")
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange, write_gate=None)

    result = previewer.preview(b"\x01", "program")

    assert result.outcome == PREVIEW_REFUSED
    assert "write gate locked" in result.detail
    assert "press w" in result.detail
    assert device.calls == []
    assert not exchange.locked()


def test_preview_unknown_kind_refused() -> None:
    device = FakeDevice()
    previewer = _previewer(device)

    result = previewer.preview(b"\x01", "drum")

    assert result.outcome == PREVIEW_REFUSED
    assert "drum" in result.detail
    assert device.calls == []


def test_preview_no_device_refused() -> None:
    previewer = _previewer(None)

    result = previewer.preview(b"\x01", "program")

    assert result.outcome == PREVIEW_REFUSED
    assert result.detail == "no device"


def test_preview_busy_gate_check_refused_nothing_sent() -> None:
    device = FakeDevice(program_read_back=b"\x01")
    exchange = threading.Lock()
    busy_gate = FakeBusyGate(refuse="the browser is reading")
    previewer = _previewer(device, exchange=exchange, busy_gate=busy_gate)

    result = previewer.preview(b"\x01", "program")

    assert result.outcome == PREVIEW_REFUSED
    assert result.detail == "busy"
    assert device.calls == []
    assert not exchange.locked()


def test_preview_busy_gate_is_busy_refused_nothing_sent() -> None:
    device = FakeDevice(program_read_back=b"\x01")
    exchange = threading.Lock()
    busy_gate = FakeBusyGate(busy=True)
    previewer = _previewer(device, exchange=exchange, busy_gate=busy_gate)

    result = previewer.preview(b"\x01", "program")

    assert result.outcome == PREVIEW_REFUSED
    assert result.detail == "busy"
    assert device.calls == []
    assert not exchange.locked()


def test_preview_is_busy_callable_refused_nothing_sent() -> None:
    device = FakeDevice(program_read_back=b"\x01")
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange, is_busy=lambda: True)

    result = previewer.preview(b"\x01", "program")

    assert result.outcome == PREVIEW_REFUSED
    assert result.detail == "busy"
    assert device.calls == []
    assert not exchange.locked()


def test_preview_exchange_acquire_failure_refused_not_double_released() -> None:
    device = FakeDevice(program_read_back=b"\x01")
    exchange = threading.Lock()
    exchange.acquire()
    try:
        previewer = _previewer(device, exchange=exchange)
        result = previewer.preview(b"\x01", "program")
        # The exchange is still held by us; the previewer must not have released it.
        assert exchange.locked()
    finally:
        exchange.release()

    assert result.outcome == PREVIEW_REFUSED
    assert result.detail == "busy"
    assert device.calls == []


def test_preview_exchange_released_on_success_mismatch_and_failure() -> None:
    record = b"\x01\x02"
    cases = [
        FakeDevice(program_read_back=record),
        FakeDevice(program_read_back=b"\xff\xff"),
        FakeDevice(load_error=RuntimeError("boom")),
    ]
    for device in cases:
        exchange = threading.Lock()
        previewer = _previewer(device, exchange=exchange)
        previewer.preview(record, "program")
        assert not exchange.locked(), device.calls


def test_preview_mode_restored_on_success_mismatch_and_failure() -> None:
    record = b"\x01\x02"
    cases = [
        ("success", FakeDevice(program_read_back=record), PREVIEW_VERIFIED),
        ("mismatch", FakeDevice(program_read_back=b"\xff\xff"), PREVIEW_MISMATCH),
        ("failure", FakeDevice(load_error=RuntimeError("boom")), PREVIEW_FAILED),
    ]
    for label, device, expected in cases:
        exchange = threading.Lock()
        previewer = _previewer(device, exchange=exchange)
        result = previewer.preview(record, "program")
        assert result.outcome == expected, label
        assert device.calls[-1] == ("switch_mode", m.Mode.PROGRAM), label
        assert not exchange.locked(), label


def test_preview_combination_mode_restored_on_failure() -> None:
    device = FakeDevice(load_error=RuntimeError("nope"))
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange)

    result = previewer.preview(b"\x01", "combination")

    assert result.outcome == PREVIEW_FAILED
    assert device.calls[-1] == ("switch_mode", m.Mode.COMBINATION)
    assert not exchange.locked()


def test_preview_audition_off_when_autoplay_absent() -> None:
    record = b"\x01\x02"
    device = FakeDevice(program_read_back=record)
    previewer = _previewer(device, autoplay=None)

    result = previewer.preview(record, "program")

    assert result.outcome == PREVIEW_VERIFIED
    assert result.played is False
    assert all(name != "audition" for name, _ in device.calls)


def test_preview_audition_off_when_autoplay_false() -> None:
    record = b"\x01\x02"
    device = FakeDevice(program_read_back=record)
    previewer = _previewer(device, autoplay=lambda: False)

    result = previewer.preview(record, "program")

    assert result.outcome == PREVIEW_VERIFIED
    assert result.played is False
    assert all(name != "audition" for name, _ in device.calls)


def test_preview_no_audition_when_play_true_but_autoplay_absent_or_false() -> None:
    """The saved auto-play seam must also allow it; play alone is not enough."""
    record = b"\x01\x02"
    for autoplay in (None, lambda: False):
        device = FakeDevice(program_read_back=record)
        previewer = _previewer(device, autoplay=autoplay)

        result = previewer.preview(record, "program", play=True)

        assert result.outcome == PREVIEW_VERIFIED
        assert result.played is False
        assert all(name != "audition" for name, _ in device.calls)


def test_preview_no_audition_when_play_false_even_if_autoplay_on() -> None:
    """The adapter never plays when the caller passes play=False."""
    record = b"\x01\x02"
    device = FakeDevice(program_read_back=record)
    previewer = _previewer(device, autoplay=lambda: True)

    result = previewer.preview(record, "program", play=False)

    assert result.outcome == PREVIEW_VERIFIED
    assert result.detail == ""
    assert result.played is False
    assert all(name != "audition" for name, _ in device.calls)


def test_preview_audition_on_when_autoplay_true() -> None:
    record = b"\x01\x02"
    device = FakeDevice(program_read_back=record)
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange, autoplay=lambda: True)

    result = previewer.preview(record, "program", play=True)

    assert result.outcome == PREVIEW_VERIFIED
    assert result.detail == ""
    assert result.played is True
    assert device.calls == [
        ("load_program", record),
        ("read_program", None),
        ("audition", None),
        ("switch_mode", m.Mode.PROGRAM),
    ]
    assert not exchange.locked()


def test_preview_audition_raises_keeps_verified_and_reports_not_played() -> None:
    record = b"\x01\x02"
    device = FakeDevice(
        program_read_back=record, audition_error=RuntimeError("speaker fault")
    )
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange, autoplay=lambda: True)

    result = previewer.preview(record, "program", play=True)

    assert result.outcome == PREVIEW_VERIFIED
    assert result.played is False
    assert "speaker fault" in result.detail
    assert "audition failed" in result.detail.lower()
    assert ("switch_mode", m.Mode.PROGRAM) in device.calls
    assert not exchange.locked()


def test_preview_audition_on_mismatch_when_autoplay_on() -> None:
    """A mismatching read-back is still a successful load, so it auditions.

    The mismatch verdict and its named offsets are preserved; audition is an
    opt-in side effect after the read-back, not gated on verification.
    """
    record = b"\x01\x02\x03\x04"
    read_back = b"\x01\x02\xff\x04"
    device = FakeDevice(program_read_back=read_back)
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange, autoplay=lambda: True)

    result = previewer.preview(record, "program", play=True)

    assert result.outcome == PREVIEW_MISMATCH
    assert result.played is True
    assert "differing offset" in result.detail.lower()
    assert "2" in result.detail
    assert device.calls == [
        ("load_program", record),
        ("read_program", None),
        ("audition", None),
        ("switch_mode", m.Mode.PROGRAM),
    ]
    assert not exchange.locked()


def test_preview_no_audition_on_failed_load() -> None:
    """Nothing was loaded, so a failed load never auditions."""
    device = FakeDevice(load_error=RuntimeError("wire timeout"))
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange, autoplay=lambda: True)

    result = previewer.preview(b"\x01\x02", "program")

    assert result.outcome == PREVIEW_FAILED
    assert "wire timeout" in result.detail
    assert result.played is False
    assert all(name != "audition" for name, _ in device.calls)
    assert ("switch_mode", m.Mode.PROGRAM) in device.calls
    assert not exchange.locked()


def test_preview_audition_raises_on_mismatch_keeps_verdict_and_offsets() -> None:
    """A failed audition on a mismatch preserves the mismatch and its offsets."""
    record = b"\x01\x02\x03\x04"
    read_back = b"\x01\x02\xff\x04"
    device = FakeDevice(
        program_read_back=read_back, audition_error=RuntimeError("speaker fault")
    )
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange, autoplay=lambda: True)

    result = previewer.preview(record, "program", play=True)

    assert result.outcome == PREVIEW_MISMATCH
    assert result.played is False
    assert "differing offset" in result.detail.lower()
    assert "2" in result.detail
    assert "audition failed" in result.detail.lower()
    assert "speaker fault" in result.detail
    assert not exchange.locked()


def test_preview_mode_restore_exception_suppressed() -> None:
    record = b"\x01\x02"
    device = FakeDevice(
        program_read_back=record, switch_error=RuntimeError("mode switch broke")
    )
    exchange = threading.Lock()
    previewer = _previewer(device, exchange=exchange)

    result = previewer.preview(record, "program")

    # The restore failure is suppressed; the verdict is still verified.
    assert result.outcome == PREVIEW_VERIFIED
    assert not exchange.locked()


def test_preview_device_calls_run_under_one_lock_region() -> None:
    record = b"\x01\x02"
    device = FakeDevice(program_read_back=record)
    lock = FakeLock(device.calls)
    previewer = _previewer(device, lock=lock)

    result = previewer.preview(record, "program")

    assert result.outcome == PREVIEW_VERIFIED
    assert device.calls == [
        ("lock_enter", 1),
        ("load_program", record),
        ("read_program", None),
        ("switch_mode", m.Mode.PROGRAM),
        ("lock_exit", 1),
    ]
    assert lock.depth == 0


def test_preview_audition_runs_inside_the_same_lock_region() -> None:
    record = b"\x01\x02"
    device = FakeDevice(program_read_back=record)
    lock = FakeLock(device.calls)
    previewer = _previewer(device, autoplay=lambda: True, lock=lock)

    result = previewer.preview(record, "program", play=True)

    assert result.outcome == PREVIEW_VERIFIED
    assert result.played is True
    assert [name for name, _ in device.calls] == [
        "lock_enter",
        "load_program",
        "read_program",
        "audition",
        "switch_mode",
        "lock_exit",
    ]
    assert lock.depth == 0


def test_preview_audition_off_takes_no_extra_lock_region() -> None:
    record = b"\x01\x02"
    device = FakeDevice(program_read_back=record)
    lock = FakeLock(device.calls)
    previewer = _previewer(device, autoplay=lambda: False, lock=lock)

    previewer.preview(record, "program")

    assert [name for name, _ in device.calls].count("lock_enter") == 1
    assert all(name != "audition" for name, _ in device.calls)
    assert lock.depth == 0


def test_preview_lock_released_on_verified_mismatch_failed_and_refused() -> None:
    record = b"\x01\x02"
    cases = [
        (
            "verified",
            FakeDevice(program_read_back=record),
            {},
            PREVIEW_VERIFIED,
        ),
        (
            "mismatch",
            FakeDevice(program_read_back=b"\xff\xff"),
            {},
            PREVIEW_MISMATCH,
        ),
        (
            "failed",
            FakeDevice(load_error=RuntimeError("boom")),
            {},
            PREVIEW_FAILED,
        ),
        (
            "gate refused",
            FakeDevice(program_read_back=record),
            {"write_gate": FakeGate(armed=False)},
            PREVIEW_REFUSED,
        ),
        (
            "busy refused",
            FakeDevice(program_read_back=record),
            {"busy_gate": FakeBusyGate(busy=True)},
            PREVIEW_REFUSED,
        ),
    ]
    for label, device, kwargs, expected in cases:
        lock = FakeLock(device.calls)
        previewer = _previewer(device, lock=lock, **kwargs)
        result = previewer.preview(record, "program")
        assert result.outcome == expected, label
        assert lock.depth == 0, label
        if expected == PREVIEW_REFUSED:
            assert device.calls == [], label
