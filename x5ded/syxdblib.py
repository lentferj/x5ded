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

"""The device adapters the shared library screen hands its work to.

The library's browser (:mod:`vinsynlib.ui.library`) owns the flow and knows
nothing about MIDI; this module is the x5ded half of that bargain. Each
adapter implements one of the library's protocols over machinery that
already exists -- the bridge's dump requests, the app's exchange lock and
write gate -- so the hardware facts stay in :mod:`x5` and the library sees
only the protocol shapes.

The adapters are synchronous by design. The shared screen reads a capture on
the main thread and has no worker, so :meth:`X5CaptureSource.items` runs the
whole A+C sweep in the caller's thread and the caller waits for it. That is a
mechanism delta from x5ded's old local browser, which read in a
:class:`textual.work` worker behind a :class:`~x5ded.loading.LoadingScreen`;
the device exchange and the busy fence are unchanged. The exchange is the
one-session lock: it is claimed before the first dump request and released
after the last, on every path.

A failed bank is named in :attr:`X5CaptureSource.failures` as a
``(slot, sentence)`` pair. A whole-bank dump has no per-slot locator, so a
bank-level failure uses slot ``0`` as its locator; the sentence names the
bank. The other bank is still returned.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from vinsynlib.ui.library import CaptureItem
from x5 import messages as m

__all__ = ["X5CaptureSource"]

#: The two dumpable banks, in device order. Bank G has no dump request and is
#: never read; its absence here is the fence.
_BANKS: tuple[tuple[str, str], ...] = (("A", "program"), ("C", "combination"))


class X5CaptureSource:
    """The library's ``CaptureSource`` over the A+C whole-bank dump sweep.

    ``items()`` is the whole sweep, synchronous in the caller's thread: the
    exchange is claimed before the first request and released after the last.
    A bank whose dump raises is named in :attr:`failures` and the other bank is
    still returned, so a partial capture still reaches the library's insert
    chain. Bank G is never requested.

    Each item carries its slot's favourite annotations, copied at capture time
    from the injected favourites store. The copy is a snapshot: changing either
    store later does not follow the other. A slot with no entry, or a store
    whose lookup raises, carries the no-annotation defaults.
    """

    def __init__(
        self,
        device: Any,
        *,
        exchange: Any,
        busy_gate: Any = None,
        is_busy: Callable[[], bool] | None = None,
        favorites: Any = None,
    ) -> None:
        self._device = device
        self._exchange = exchange
        self._busy_gate = busy_gate
        self._is_busy = is_busy
        self._favorites = favorites
        #: Why each failed bank is missing, as ``(slot, sentence)`` pairs from
        #: the most recent sweep. A whole-bank dump has no per-slot locator, so
        #: a bank-level failure uses slot ``0``; the sentence names the bank.
        #: Reset at the start of every ``items()`` call, including refusals.
        self.failures: list[tuple[int, str]] = []

    def label(self) -> str:
        """Where a captured row came from, as the store records it."""
        return "device"

    def _device_busy(self) -> bool:
        """The app's one-session state, from the seams the app handed in.

        A present busy gate is asked both whether it refuses now
        (``check()``) and whether it is in progress (``is_busy()``); the
        injected ``is_busy`` callable is the app's own view of the same
        rule. Either says busy, so a capture does not start over a live
        exchange.
        """
        gate = self._busy_gate
        gate_busy = gate is not None and (gate.check() is not None or gate.is_busy())
        return gate_busy or (self._is_busy is not None and bool(self._is_busy()))

    def _favourite_entry(self, bank_id: str, slot: int) -> Any:
        """The slot's current favourites entry, or ``None``.

        The favourites key is the 0-based slot, the same key
        :meth:`x5.favorites.Favorites.get` takes and the local capture path
        read. A missing store, a missing entry, or a lookup that raises all
        mean "no annotations": a favourites failure is not a device error.
        """
        store = self._favorites
        if store is None:
            return None
        try:
            return store.get(bank_id, slot)
        except Exception:
            return None

    def items(self) -> list[CaptureItem]:
        """Sweep Banks A and C and return one :class:`CaptureItem` per record.

        The failures channel is reset before any refusal can return, so a
        stale failure from a previous sweep is never reported again. A busy
        refusal or a missing device returns no items and names the reason in
        :attr:`failures` with slot ``0``; the exchange is not claimed. An
        exchange that cannot be acquired is the same kind of refusal.

        The exchange is claimed before the first request and released after
        the last, on success and on failure alike. Each bank is read in
        device order; a bank whose dump raises is named in ``failures`` and
        the other bank still lands.
        """
        self.failures = []
        if self._device is None:
            self.failures.append((0, "no device"))
            return []
        if self._device_busy():
            self.failures.append((0, "busy — capture refused: the device is busy"))
            return []
        exchange = self._exchange
        if exchange is None or not exchange.acquire(blocking=False):
            self.failures.append((0, "busy — capture refused: the exchange is held"))
            return []

        collected: list[CaptureItem] = []
        try:
            for bank_id, kind in _BANKS:
                try:
                    dump = self._device.read_bank_dump(bank_id)
                    records = dump.records
                except Exception as exc:
                    # A refused dump leaves no invented bytes behind. The
                    # bank-level locator is 0: a whole-bank dump has no
                    # per-slot position to name.
                    self.failures.append((0, f"device {bank_id}: {exc}"))
                    continue
                for slot, record in enumerate(records):
                    data = bytes(record)
                    entry = self._favourite_entry(bank_id, slot)
                    collected.append(
                        CaptureItem(
                            slot=slot,
                            name=m.decode_name(data[: m.NAME_LEN]),
                            record=data,
                            kind=kind,
                            favourite=entry is not None,
                            rating=0 if entry is None else int(entry.rating),
                            tags="" if entry is None else str(entry.tags),
                            note="" if entry is None else str(entry.note),
                            source_label=f"device {bank_id}",
                        )
                    )
        finally:
            exchange.release()
        return collected
