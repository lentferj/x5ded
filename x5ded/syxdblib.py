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
whole A+C sweep in the caller's thread and the caller waits for it. The
previewer is the same shape: :meth:`X5Previewer.preview` loads the edit buffer,
reads it back and classifies the result in the caller's thread, with no
:class:`textual.work` worker and no token. That is a mechanism delta from
x5ded's old local browser, which read and previewed in workers; the device
exchange, the busy fence and the re-entry/timer guards on the shared screen
cover the same debounce. The exchange is the one-session lock: it is claimed
before the first request and released after the last, on every path.

The caller may also pass the app's ``_lock``. The app's own workers guard
MIDI with that lock (not the exchange), so the adapters hold it around their
device-call regions when given; without one they take no extra lock.

A failed bank is named in :attr:`X5CaptureSource.failures` as a
``(slot, sentence)`` pair. A whole-bank dump has no per-slot locator, so a
bank-level failure uses slot ``0`` as its locator; the sentence names the
bank. The other bank is still returned.

Sending is a hand-off, not a second writer. :class:`X5Sender` converts the
library's frozen bank into the app's existing ``x5.sysex.SourceBank`` shape
and calls the injected send hand-off once; the gate, destination backup,
confirmation, import worker, read-back verify and undo entry remain the app's.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from typing import Any

from vinsynlib.ui.library import (
    PREVIEW_FAILED,
    PREVIEW_MISMATCH,
    PREVIEW_REFUSED,
    PREVIEW_VERIFIED,
    CaptureItem,
    PreviewResult,
)
from x5 import messages as m
from x5 import sysex

__all__ = ["X5CaptureSource", "X5Previewer", "X5Sender"]

#: The two dumpable banks, in device order. Bank G has no dump request and is
#: never read; its absence here is the fence.
_BANKS: tuple[tuple[str, str], ...] = (("A", "program"), ("C", "combination"))


def _busy(gate: Any) -> bool:
    """Whether one busy-gate seam says the device is in use, in either spelling.

    The family spells "busy" two ways -- ``check()`` returning a refusal
    sentence, and ``is_busy()`` returning a flag -- and a seam may carry
    either or both. Each present spelling is consulted; a seam with neither
    says nothing, and the injected ``is_busy`` callable is the caller's own
    view of the same rule.
    """
    if gate is None:
        return False
    check = getattr(gate, "check", None)
    if callable(check) and check() is not None:
        return True
    is_busy = getattr(gate, "is_busy", None)
    return callable(is_busy) and bool(is_busy())


def _gate_refusal(gate: Any, what: str) -> str | None:
    """The write gate's refusal sentence, or ``None`` when it is open.

    The same spellings the shared screen accepts: a ``check()`` that returns
    a sentence is authoritative, an ``armed`` flag is refused through the
    gate's own ``refuse(what)`` when it has one, and a gate with neither
    spelling is treated as open rather than guessed at. A *missing* gate is
    a wiring mistake, so it refuses -- the same fail-closed answer the
    library's screen gives.
    """
    if gate is None:
        return "write gate locked — press w to arm it"
    check = getattr(gate, "check", None)
    if callable(check):
        reason = check()
        return None if not reason else str(reason)
    armed = getattr(gate, "armed", None)
    if armed is not None and not armed:
        refuse = getattr(gate, "refuse", None)
        if callable(refuse):
            return str(refuse(what))
        return "write gate locked — press w to arm it"
    return None


def _held(lock: Any) -> Any:
    """The lock context, or a no-op when no lock was given.

    The app's MIDI workers guard the port with ``_lock``; the caller may hand
    that lock in so the adapter serialises with them. Existing callers that
    pass no lock keep the old behaviour.
    """
    return lock if lock is not None else contextlib.nullcontext()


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

    def __init__(  # noqa: PLR0913 -- one keyword per injected application seam
        self,
        device: Any,
        *,
        exchange: Any,
        busy_gate: Any = None,
        is_busy: Callable[[], bool] | None = None,
        favorites: Any = None,
        lock: Any = None,
    ) -> None:
        self._device = device
        self._exchange = exchange
        self._busy_gate = busy_gate
        self._is_busy = is_busy
        self._favorites = favorites
        self._lock = lock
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
        return _busy(self._busy_gate) or (
            self._is_busy is not None and bool(self._is_busy())
        )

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
            with _held(self._lock):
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


class X5Sender:
    """The library's ``Sender`` as a hand-off into the app's import path.

    The adapter converts the library's frozen :class:`~vinsynlib.ui.library.SourceBank`
    into the project's :class:`x5.sysex.SourceBank` shape and calls the injected
    hand-off exactly once. It writes nothing itself: the gate, destination backup,
    confirmation, import worker, read-back verify and undo entry remain the
    receiver's, and this object only refuses early when it can name the reason
    honestly before the hand-off is reached.
    """

    def __init__(self, send: Callable[[Any], None], *, write_gate: Any = None) -> None:
        self._send = send
        self._write_gate = write_gate

    def send(self, bank: Any) -> None:
        """Convert ``bank`` and hand it to the existing import flow.

        The gate is checked before anything is built, so a locked write path
        refuses without touching the hand-off. A bank that cannot be expressed as
        a single x5 kind, or an empty one, is refused the same way. Exceptions
        raised by the hand-off propagate unchanged: the receiver owns the write
        verdict.
        """
        refusal = _gate_refusal(self._write_gate, "the send")
        if refusal is not None:
            raise ValueError(refusal)

        rows = tuple(getattr(bank, "rows", ()))
        if not rows:
            raise ValueError("nothing to send")

        kinds = {row.kind for row in rows}
        if kinds not in ({"program"}, {"combination"}):
            raise ValueError("send needs a single record kind")
        kind = next(iter(kinds))
        function = (
            m.Function.PROGRAM_DUMP
            if kind == "program"
            else m.Function.COMBINATION_PARAMETER_DUMP
        )

        records: list[sysex.LibraryRecord] = []
        for ordinal, row in enumerate(rows):
            slot = row.slot
            if (
                isinstance(slot, bool)
                or not isinstance(slot, int)
                or not (0 <= slot <= 99)
            ):
                slot = ordinal
            records.append(
                sysex.LibraryRecord(
                    function=function,
                    kind=kind,
                    slot=slot,
                    record=bytes(row.record),
                    source=row.source_label or row.name,
                )
            )

        handoff = sysex.SourceBank(
            index=0,
            kind=kind,
            label="library selection",
            records=tuple(records),
        )
        self._send(handoff)


class X5Previewer:
    """The library's ``Previewer`` over the edit buffer and a read-back.

    A preview loads the record into the edit buffer -- never a store -- reads
    it back and classifies the result: byte-identical is
    :data:`PREVIEW_VERIFIED`; a read-back that is absent, the wrong size, or
    differs is :data:`PREVIEW_MISMATCH` with the reason or the differing
    offsets named; an exchange that fails before a verdict is
    :data:`PREVIEW_FAILED`. The write gate is checked before anything is sent,
    and a locked gate is :data:`PREVIEW_REFUSED`.

    The play mode is restored in a ``finally`` on every path, with the restore
    exception suppressed, and the exchange is released there too. Audition
    needs both the caller's ``play`` flag and the saved auto-play seam: it runs
    only when ``play`` is ``True``, the injected ``autoplay`` returns ``True``
    at call time, and the load succeeded (``PREVIEW_VERIFIED`` or
    ``PREVIEW_MISMATCH``). The adapter never plays when ``play`` is false. It
    never runs on ``PREVIEW_FAILED`` or ``PREVIEW_REFUSED`` because nothing was
    loaded. A failed audition keeps the verdict, appends the failure to
    ``detail``, and reports ``played=False``.

    When the caller passes the app's ``_lock``, the whole device sequence --
    load, read-back, classify, audition and the mode restore -- is held under
    it in one region rather than one region per call. The lock is what
    serialises with the app's other MIDI workers, and a gap between the
    read-back and the restore would let one of them drive the unit while the
    edit buffer is loaded. The exchange is claimed before the lock and
    released after it, the same order the app's workers use.
    """

    def __init__(  # noqa: PLR0913 -- one keyword per injected application seam
        self,
        device: Any,
        *,
        exchange: Any,
        busy_gate: Any = None,
        write_gate: Any = None,
        is_busy: Callable[[], bool] | None = None,
        autoplay: Callable[[], bool] | None = None,
        lock: Any = None,
    ) -> None:
        self._device = device
        self._exchange = exchange
        self._busy_gate = busy_gate
        self._write_gate = write_gate
        self._is_busy = is_busy
        self._autoplay = autoplay
        self._lock = lock

    def _device_busy(self) -> bool:
        """The app's one-session rule, from the seams the app handed in."""
        return _busy(self._busy_gate) or (
            self._is_busy is not None and bool(self._is_busy())
        )

    def _gate_refusal(self) -> str | None:
        """The gate's refusal sentence, or ``None`` when the gate is armed."""
        return _gate_refusal(self._write_gate, "the preview")

    def preview(  # noqa: C901, PLR0912 -- linear gate/load/classify/audition flow
        self, record: bytes, kind: str, *, play: bool = False
    ) -> PreviewResult:
        """Load, read back, classify, and audition when allowed.

        Audition runs only when ``play`` is true and the saved auto-play seam
        also returns true; the adapter never plays when ``play`` is false.
        """
        record = bytes(record)
        refusal = self._gate_refusal()
        if refusal is not None:
            return PreviewResult(PREVIEW_REFUSED, refusal)
        if kind not in {"program", "combination"}:
            return PreviewResult(
                PREVIEW_REFUSED,
                f"preview loads program or combination, not {kind}",
            )
        if self._device is None:
            return PreviewResult(PREVIEW_REFUSED, "no device")
        if (
            self._device_busy()
            or self._exchange is None
            or not self._exchange.acquire(blocking=False)
        ):
            return PreviewResult(PREVIEW_REFUSED, "busy")

        if kind == "program":
            load = self._device.load_program_edit_buffer
            read_back_fn = self._device.current_program
            restore_mode = m.Mode.PROGRAM
        else:
            load = self._device.load_combination_edit_buffer
            read_back_fn = self._device.current_combination
            restore_mode = m.Mode.COMBINATION

        verdict = PreviewResult(PREVIEW_FAILED, "preview did not complete")
        try:
            with _held(self._lock):
                try:
                    load(record)
                    read_back = read_back_fn()
                except Exception as exc:
                    verdict = PreviewResult(PREVIEW_FAILED, str(exc))
                else:
                    verdict = self._classify(record, read_back)
                    if (
                        play
                        and verdict.outcome in (PREVIEW_VERIFIED, PREVIEW_MISMATCH)
                        and self._autoplay is not None
                        and self._autoplay()
                    ):
                        try:
                            self._device.audition_notes()
                        except Exception as exc:
                            note = f"audition failed: {exc}"
                            detail = (
                                f"{verdict.detail}; {note}" if verdict.detail else note
                            )
                            verdict = PreviewResult(verdict.outcome, detail, False)
                        else:
                            verdict = PreviewResult(
                                verdict.outcome, verdict.detail, True
                            )
                finally:
                    try:
                        self._device.switch_mode(restore_mode)
                    except Exception:
                        pass
        finally:
            self._exchange.release()
        return verdict

    @staticmethod
    def _classify(record: bytes, read_back: Any) -> PreviewResult:
        """Classify a read-back against the record that was loaded."""
        if read_back is None:
            return PreviewResult(PREVIEW_MISMATCH, "no read-back was available")
        read_back = bytes(read_back)
        if len(read_back) != len(record):
            return PreviewResult(
                PREVIEW_MISMATCH,
                f"length differs (sent {len(record)}, read {len(read_back)})",
            )
        if read_back == record:
            return PreviewResult(PREVIEW_VERIFIED)
        offsets = [
            str(i)
            for i, (sent, got) in enumerate(zip(record, read_back, strict=True))
            if sent != got
        ]
        return PreviewResult(
            PREVIEW_MISMATCH, f"differing offset(s) {', '.join(offsets)}"
        )
