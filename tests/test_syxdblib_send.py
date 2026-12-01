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

"""The x5ded sender adapter hands a library selection to the app's import path.

These tests exercise :class:`x5ded.syxdblib.X5Sender` against small fakes: a
recording hand-off stands in for ``app.library_send`` and a tiny gate double
stands in for the write gate. No MIDI port, no Textual screen, no real store.
"""

from __future__ import annotations

import pytest

from vinsynlib.ui.library import SourceBank, SourceRow
from x5 import messages as m
from x5ded.syxdblib import X5Sender


class FakeGate:
    """A write-gate double with the armed/refuse surface the sender reads."""

    def __init__(self, *, armed: bool = True, refusal: str = "locked") -> None:
        self.armed = armed
        self._refusal = refusal
        self.refused: list[str] = []

    def refuse(self, what: str) -> str:
        self.refused.append(what)
        return self._refusal


class RecordingSend:
    """A hand-off double that records every bank it receives."""

    def __init__(self) -> None:
        self.calls: list[object] = []

    def __call__(self, bank: object) -> None:
        self.calls.append(bank)


def _row(
    name: str = "row",
    *,
    kind: str = "program",
    slot: int | None = 0,
    record: bytes = b"\x00\x01",
    source_label: str = "",
) -> SourceRow:
    return SourceRow(
        name=name,
        record=record,
        kind=kind,
        slot=slot,
        source_label=source_label,
    )


def test_send_builds_one_record_per_row_in_order() -> None:
    send = RecordingSend()
    sender = X5Sender(send, write_gate=FakeGate(armed=True))
    bank = SourceBank(
        label="ignored",
        rows=(
            _row("first", slot=3, record=b"\x01\x02", source_label="a.syx"),
            _row("second", slot=4, record=b"\x03\x04", source_label="b.syx"),
        ),
        library_selection=True,
    )

    sender.send(bank)

    assert len(send.calls) == 1
    handoff = send.calls[0]
    assert handoff.index == 0
    assert handoff.kind == "program"
    assert handoff.label == "library selection"
    assert len(handoff.records) == 2
    assert [r.slot for r in handoff.records] == [3, 4]
    assert [bytes(r.record) for r in handoff.records] == [b"\x01\x02", b"\x03\x04"]
    assert [r.source for r in handoff.records] == ["a.syx", "b.syx"]
    assert [r.kind for r in handoff.records] == ["program", "program"]
    assert not hasattr(handoff, "library_selection")


def test_send_slots_from_provenance_and_ordinal_fallback() -> None:
    send = RecordingSend()
    sender = X5Sender(send, write_gate=FakeGate(armed=True))
    bank = SourceBank(
        label="x",
        rows=(
            _row("zero", slot=0),
            _row("top", slot=99),
            _row("none", slot=None),
            _row("bool", slot=True),  # type: ignore[arg-type]
            _row("neg", slot=-1),
            _row("high", slot=100),
        ),
    )

    sender.send(bank)

    handoff = send.calls[0]
    # Valid provenance slots keep their value; invalid ones fall back to the
    # row's ordinal in the sent bank, exactly as the local builder did.
    assert [r.slot for r in handoff.records] == [0, 99, 2, 3, 4, 5]


def test_send_program_and_combination_use_their_dump_functions() -> None:
    program_send = RecordingSend()
    X5Sender(program_send, write_gate=FakeGate(armed=True)).send(
        SourceBank(label="p", rows=(_row(kind="program"),))
    )
    combination_send = RecordingSend()
    X5Sender(combination_send, write_gate=FakeGate(armed=True)).send(
        SourceBank(label="c", rows=(_row(kind="combination"),))
    )

    assert program_send.calls[0].records[0].function == m.Function.PROGRAM_DUMP
    assert (
        combination_send.calls[0].records[0].function
        == m.Function.COMBINATION_PARAMETER_DUMP
    )
    assert program_send.calls[0].kind == "program"
    assert combination_send.calls[0].kind == "combination"


def test_send_source_uses_label_then_name() -> None:
    send = RecordingSend()
    sender = X5Sender(send, write_gate=FakeGate(armed=True))
    bank = SourceBank(
        label="x",
        rows=(
            _row("named", source_label="device A"),
            _row("fallback", source_label=""),
        ),
    )

    sender.send(bank)

    assert [r.source for r in send.calls[0].records] == ["device A", "fallback"]


def test_send_locked_gate_raises_refusal_and_calls_nothing() -> None:
    send = RecordingSend()
    gate = FakeGate(armed=False, refusal="the send not sent: the write gate is locked")
    sender = X5Sender(send, write_gate=gate)
    bank = SourceBank(label="x", rows=(_row(),))

    with pytest.raises(ValueError, match="the send not sent: the write gate is locked"):
        sender.send(bank)

    assert send.calls == []
    assert gate.refused == ["the send"]


def test_send_no_gate_raises_locked_sentence() -> None:
    send = RecordingSend()
    sender = X5Sender(send)
    bank = SourceBank(label="x", rows=(_row(),))

    with pytest.raises(ValueError, match=r"write gate locked — press w to arm it"):
        sender.send(bank)

    assert send.calls == []


def test_send_empty_bank_raises() -> None:
    send = RecordingSend()
    sender = X5Sender(send, write_gate=FakeGate(armed=True))

    with pytest.raises(ValueError, match="nothing to send"):
        sender.send(SourceBank(label="empty", rows=()))

    assert send.calls == []


def test_send_two_kinds_refused() -> None:
    send = RecordingSend()
    sender = X5Sender(send, write_gate=FakeGate(armed=True))
    bank = SourceBank(
        label="mixed",
        rows=(_row(kind="program"), _row(kind="combination")),
    )

    with pytest.raises(ValueError, match="send needs a single record kind"):
        sender.send(bank)

    assert send.calls == []


def test_send_unknown_kind_refused() -> None:
    send = RecordingSend()
    sender = X5Sender(send, write_gate=FakeGate(armed=True))
    bank = SourceBank(label="x", rows=(_row(kind="drum"),))

    with pytest.raises(ValueError, match="send needs a single record kind"):
        sender.send(bank)

    assert send.calls == []


def test_send_handoff_exception_propagates_unchanged() -> None:
    class Boom(RuntimeError):
        pass

    def boom(_bank: object) -> None:
        raise Boom("hand-off failed")

    sender = X5Sender(boom, write_gate=FakeGate(armed=True))

    with pytest.raises(Boom, match="hand-off failed"):
        sender.send(SourceBank(label="x", rows=(_row(),)))
