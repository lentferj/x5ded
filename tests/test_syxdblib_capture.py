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

"""The x5ded capture adapter over the A+C whole-bank dump sweep.

These tests exercise :class:`x5ded.syxdblib.X5CaptureSource` against small
fakes only: no MIDI port, no hardware, no real data directory. The fake
device returns invented records of the right widths; the exchange is a real
:class:`threading.Lock` so the acquire/release contract is the one the app
uses.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Any

from x5 import dumps
from x5 import messages as m
from x5ded.syxdblib import X5CaptureSource


def _record(name: str, width: int, fill: int = 0) -> bytes:
    """An invented record with a name and a distinctive fill byte."""
    data = bytearray(width)
    data[: m.NAME_LEN] = bytes(m.encode_name(name))
    if width > m.NAME_LEN:
        data[m.NAME_LEN] = fill & 0xFF
    return bytes(data)


def _bulk(bank_id: str, records: list[bytes]) -> dumps.BulkDump:
    if bank_id == "A":
        function = m.Function.ALL_PROGRAM_DUMP
        record_size = dumps.PROGRAM_RECORD
    elif bank_id == "C":
        function = m.Function.ALL_COMBINATION_DUMP
        record_size = dumps.COMBINATION_RECORD
    else:
        raise ValueError(bank_id)
    return dumps.BulkDump(
        function=function,
        bank_id=bank_id,
        leading=0,
        record_size=record_size,
        records=tuple(records),
    )


class FakeDevice:
    """A device double that serves fixed A/C dumps and records requests."""

    def __init__(
        self,
        a_records: list[bytes] | None = None,
        c_records: list[bytes] | None = None,
        fail: dict[str, Exception] | None = None,
    ) -> None:
        self.a_records = a_records or [
            _record(f"Prog {i}", dumps.PROGRAM_RECORD, i) for i in range(3)
        ]
        self.c_records = c_records or [
            _record(f"Comb {i}", dumps.COMBINATION_RECORD, i) for i in range(2)
        ]
        self.fail = fail or {}
        self.reads: list[str] = []

    def read_bank_dump(self, bank_id: str, *, timeout: Any = None) -> dumps.BulkDump:
        self.reads.append(bank_id)
        if bank_id in self.fail:
            raise self.fail[bank_id]
        if bank_id == "A":
            return _bulk("A", self.a_records)
        if bank_id == "C":
            return _bulk("C", self.c_records)
        raise LookupError(f"unexpected bank {bank_id!r}")


class FakeFavorites:
    """A favourites store double keyed by (bank_id, 0-based slot)."""

    def __init__(self, entries: dict[tuple[str, int], Any] | None = None) -> None:
        self.entries = entries or {}
        self.lookups: list[tuple[str, int]] = []

    def get(self, bank_id: str, number: int) -> Any:
        self.lookups.append((bank_id, number))
        return self.entries.get((bank_id, number))


class RaisingFavorites:
    """A favourites store whose every lookup raises."""

    def __init__(self) -> None:
        self.lookups: list[tuple[str, int]] = []

    def get(self, bank_id: str, number: int) -> Any:
        self.lookups.append((bank_id, number))
        raise RuntimeError("favourites unavailable")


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
    """A lock double that logs each acquisition around its body."""

    def __init__(self, events: list[str] | None = None) -> None:
        self.events = events if events is not None else []
        self.depth = 0

    def __enter__(self) -> FakeLock:
        self.depth += 1
        self.events.append("lock-enter")
        return self

    def __exit__(self, *exc: object) -> None:
        self.events.append("lock-exit")
        self.depth -= 1


class RecordingDevice(FakeDevice):
    """A device double that logs each bank request beside the lock events."""

    def __init__(self, events: list[str], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.events = events

    def read_bank_dump(self, bank_id: str, *, timeout: Any = None) -> dumps.BulkDump:
        self.events.append(f"read {bank_id}")
        return super().read_bank_dump(bank_id, timeout=timeout)


def test_capture_items_in_order_with_kinds_names_and_labels() -> None:
    device = FakeDevice()
    exchange = threading.Lock()
    source = X5CaptureSource(device, exchange=exchange)

    items = source.items()

    assert [(item.kind, item.slot, item.name) for item in items] == [
        ("program", 0, "Prog 0"),
        ("program", 1, "Prog 1"),
        ("program", 2, "Prog 2"),
        ("combination", 0, "Comb 0"),
        ("combination", 1, "Comb 1"),
    ]
    assert [item.source_label for item in items] == [
        "device A",
        "device A",
        "device A",
        "device C",
        "device C",
    ]
    assert items[0].record == device.a_records[0]
    assert items[3].record == device.c_records[0]
    assert source.failures == []
    assert source.label() == "device"


def test_capture_copies_favourite_annotations_once_with_defaults() -> None:
    device = FakeDevice(
        a_records=[
            _record("A0", dumps.PROGRAM_RECORD),
            _record("A1", dumps.PROGRAM_RECORD),
        ],
        c_records=[_record("C0", dumps.COMBINATION_RECORD)],
    )
    fav = SimpleNamespace(rating=4, tags="warm pad", note="for later")
    favorites = FakeFavorites(entries={("A", 1): fav})
    source = X5CaptureSource(device, exchange=threading.Lock(), favorites=favorites)

    items = source.items()

    by_key = {(item.kind, item.slot): item for item in items}
    plain = by_key[("program", 0)]
    assert (plain.favourite, plain.rating, plain.tags, plain.note) == (
        False,
        0,
        "",
        "",
    )
    annotated = by_key[("program", 1)]
    assert (annotated.favourite, annotated.rating, annotated.tags, annotated.note) == (
        True,
        4,
        "warm pad",
        "for later",
    )
    combo = by_key[("combination", 0)]
    assert (combo.favourite, combo.rating, combo.tags, combo.note) == (
        False,
        0,
        "",
        "",
    )
    # The lookup key is the 0-based slot, as the favourites store expects.
    assert ("A", 0) in favorites.lookups
    assert ("A", 1) in favorites.lookups
    assert ("C", 0) in favorites.lookups


def test_capture_favourites_lookup_raising_still_yields_item() -> None:
    device = FakeDevice(
        a_records=[_record("A0", dumps.PROGRAM_RECORD)],
        c_records=[_record("C0", dumps.COMBINATION_RECORD)],
    )
    source = X5CaptureSource(
        device, exchange=threading.Lock(), favorites=RaisingFavorites()
    )

    items = source.items()

    assert len(items) == 2
    assert all(
        (item.favourite, item.rating, item.tags, item.note) == (False, 0, "", "")
        for item in items
    )
    assert source.failures == []


def test_capture_failed_bank_named_while_other_lands() -> None:
    device = FakeDevice(fail={"A": RuntimeError("wire timeout")})
    exchange = threading.Lock()
    source = X5CaptureSource(device, exchange=exchange)

    items = source.items()

    assert [item.kind for item in items] == ["combination", "combination"]
    assert source.failures == [(0, "device A: wire timeout")]
    assert not exchange.locked()


def test_capture_never_requests_bank_g() -> None:
    device = FakeDevice()
    source = X5CaptureSource(device, exchange=threading.Lock())

    source.items()

    assert device.reads == ["A", "C"]


def test_capture_busy_refusal_names_it_and_claims_nothing() -> None:
    device = FakeDevice()
    exchange = threading.Lock()
    busy_gate = FakeBusyGate(busy=True)
    source = X5CaptureSource(device, exchange=exchange, busy_gate=busy_gate)

    items = source.items()

    assert items == []
    assert len(source.failures) == 1
    slot, sentence = source.failures[0]
    assert slot == 0
    assert "busy" in sentence.lower()
    assert device.reads == []
    assert not exchange.locked()


def test_capture_busy_gate_check_refusal_names_it_and_claims_nothing() -> None:
    device = FakeDevice()
    exchange = threading.Lock()
    busy_gate = FakeBusyGate(refuse="the browser is reading")
    source = X5CaptureSource(device, exchange=exchange, busy_gate=busy_gate)

    items = source.items()

    assert items == []
    assert source.failures and source.failures[0][0] == 0
    assert "busy" in source.failures[0][1].lower()
    assert device.reads == []
    assert not exchange.locked()


def test_capture_is_busy_callable_refusal_names_it_and_claims_nothing() -> None:
    device = FakeDevice()
    exchange = threading.Lock()
    source = X5CaptureSource(device, exchange=exchange, is_busy=lambda: True)

    items = source.items()

    assert items == []
    assert source.failures and source.failures[0][0] == 0
    assert "busy" in source.failures[0][1].lower()
    assert device.reads == []
    assert not exchange.locked()


def test_capture_exchange_acquire_failure() -> None:
    device = FakeDevice()
    exchange = threading.Lock()
    exchange.acquire()
    try:
        source = X5CaptureSource(device, exchange=exchange)
        items = source.items()
    finally:
        exchange.release()

    assert items == []
    assert len(source.failures) == 1
    assert source.failures[0][0] == 0
    sentence = source.failures[0][1].lower()
    assert "exchange" in sentence or "busy" in sentence
    assert device.reads == []


def test_capture_releases_exchange_on_success() -> None:
    device = FakeDevice()
    exchange = threading.Lock()
    source = X5CaptureSource(device, exchange=exchange)

    source.items()

    assert not exchange.locked()


def test_capture_releases_exchange_on_failed_bank() -> None:
    device = FakeDevice(fail={"C": RuntimeError("no answer")})
    exchange = threading.Lock()
    source = X5CaptureSource(device, exchange=exchange)

    source.items()

    assert not exchange.locked()


def test_capture_failures_reset_between_calls() -> None:
    device = FakeDevice(fail={"A": RuntimeError("first failure")})
    exchange = threading.Lock()
    source = X5CaptureSource(device, exchange=exchange)

    first = source.items()
    assert first  # C landed
    assert source.failures == [(0, "device A: first failure")]

    device.fail = {}
    device.reads.clear()
    second = source.items()

    assert len(second) == len(device.a_records) + len(device.c_records)
    assert source.failures == []


def test_capture_no_device_reports_failure_not_exception() -> None:
    source = X5CaptureSource(None, exchange=threading.Lock())

    items = source.items()

    assert items == []
    assert source.failures == [(0, "no device")]


def test_capture_holds_lock_across_sweep_and_releases_it() -> None:
    events: list[str] = []
    lock = FakeLock(events)
    device = RecordingDevice(events)
    source = X5CaptureSource(device, exchange=threading.Lock(), lock=lock)

    items = source.items()

    assert items
    assert events == ["lock-enter", "read A", "read C", "lock-exit"]
    assert lock.depth == 0


def test_capture_releases_lock_after_failed_bank() -> None:
    events: list[str] = []
    lock = FakeLock(events)
    device = RecordingDevice(events, fail={"A": RuntimeError("wire timeout")})
    source = X5CaptureSource(device, exchange=threading.Lock(), lock=lock)

    items = source.items()

    assert [item.kind for item in items] == ["combination", "combination"]
    assert events == ["lock-enter", "read A", "read C", "lock-exit"]
    assert lock.depth == 0


def test_capture_busy_refusal_never_takes_lock() -> None:
    events: list[str] = []
    lock = FakeLock(events)
    device = RecordingDevice(events)
    source = X5CaptureSource(
        device,
        exchange=threading.Lock(),
        busy_gate=FakeBusyGate(busy=True),
        lock=lock,
    )

    items = source.items()

    assert items == []
    assert events == []
    assert lock.depth == 0


def test_capture_without_lock_still_sweeps() -> None:
    device = FakeDevice()
    source = X5CaptureSource(device, exchange=threading.Lock())

    items = source.items()

    assert [item.kind for item in items] == ["program"] * 3 + ["combination"] * 2
    assert source.failures == []
