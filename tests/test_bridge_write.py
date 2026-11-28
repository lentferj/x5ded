# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""The real X5Bridge write methods, driven through a fake MIDI layer.

No real port is opened: ``request`` and ``read_bank_dump`` are replaced with
a small simulator that records frames and keeps a bank in memory.
"""

from __future__ import annotations

import pytest

from x5 import bridge as b
from x5 import dumps
from x5 import messages as m
from x5.dumps import BulkDump


class FakeIO:
    """Records outgoing frames and answers the write sequence."""

    def __init__(
        self,
        *,
        nak: bool = False,
        corrupt: bool = False,
        timeout_fail: bool = False,
        corrupt_multi: bool = False,
    ) -> None:
        self.channel = 0
        self.timeout = 0.01
        self.sent: list[bytes] = []
        self.nak = nak
        self.corrupt = corrupt
        self.timeout_fail = timeout_fail
        self.corrupt_multi = corrupt_multi
        self.pending_a: bytes | None = None
        self.pending_c: bytes | None = None
        self.pending_55: bytes | None = None
        self.pending_68: bytes | None = None
        self.bank_a = [bytes(dumps.PROGRAM_RECORD)] * 100
        self.bank_c = [bytes(dumps.COMBINATION_RECORD)] * 100
        self._request_count = 0

    def _reply(self, ack: int) -> m.Packet:
        if self.nak:
            raise b.DeviceRefused(m.Function.DATA_LOAD_ERROR)
        return m.Packet(channel=0, function=ack, payload=b"")

    def request(  # noqa: C901, PLR0911, PLR0912 - one branch per simulated message
        self, outgoing: bytes, wanted: int, *, timeout=None
    ) -> m.Packet:
        self._request_count += 1
        if self.timeout_fail and self._request_count > 1:
            raise TimeoutError("fake silence")
        self.sent.append(outgoing)
        packet = m.parse(outgoing)
        if packet is None:
            raise ValueError("fake cannot parse the outgoing frame")

        if packet.function == m.Function.MODE_CHANGE:
            return m.Packet(
                channel=0, function=m.Function.DATA_LOAD_COMPLETED, payload=b""
            )
        if packet.function == m.Function.PROGRAM_DUMP:
            self.pending_a = m.unpack7(packet.payload)
            return self._reply(m.Function.DATA_LOAD_COMPLETED)
        if packet.function == m.Function.PROGRAM_WRITE_REQUEST:
            destination = packet.payload[1]
            assert self.pending_a is not None
            self.bank_a[destination] = (
                bytes(dumps.PROGRAM_RECORD) if self.corrupt else self.pending_a
            )
            return self._reply(m.Function.WRITE_COMPLETED)
        if packet.function == m.Function.COMBINATION_PARAMETER_DUMP:
            self.pending_c = m.unpack7(packet.payload)
            return self._reply(m.Function.DATA_LOAD_COMPLETED)
        if packet.function == m.Function.COMBINATION_WRITE_REQUEST:
            destination = packet.payload[1]
            assert self.pending_c is not None
            self.bank_c[destination] = (
                bytes(dumps.COMBINATION_RECORD) if self.corrupt else self.pending_c
            )
            return self._reply(m.Function.WRITE_COMPLETED)
        if packet.function == m.Function.MULTI_SETUP_DUMP:
            self.pending_55 = packet.payload
            return self._reply(m.Function.DATA_LOAD_COMPLETED)
        if packet.function == m.Function.MULTI_DUMP:
            self.pending_68 = m.unpack7(packet.payload)
            return self._reply(m.Function.DATA_LOAD_COMPLETED)
        if packet.function == m.Function.MULTI_SETUP_DUMP_REQUEST:
            payload = self.pending_55 or bytes(35)
            if self.corrupt_multi:
                payload = bytes((b + 1) % 128 for b in payload)
            return m.Packet(
                channel=0,
                function=m.Function.MULTI_SETUP_DUMP,
                payload=payload,
            )
        if packet.function == m.Function.MULTI_SETUP_EXP_DUMP_REQUEST:
            body = self.pending_68 or bytes(208)
            if self.corrupt_multi:
                body = bytes((b + 1) % 128 for b in body)
            return m.Packet(
                channel=0,
                function=m.Function.MULTI_DUMP,
                payload=m.pack7(body),
            )
        raise AssertionError(f"unexpected function {packet.function:#04x}")

    def read_bank_dump(self, bank_id: str, *, timeout=None) -> BulkDump:
        if bank_id == "A":
            return BulkDump(
                function=m.Function.ALL_PROGRAM_DUMP,
                bank_id="A",
                leading=0,
                record_size=dumps.PROGRAM_RECORD,
                records=tuple(self.bank_a),
            )
        if bank_id == "C":
            return BulkDump(
                function=m.Function.ALL_COMBINATION_DUMP,
                bank_id="C",
                leading=0,
                record_size=dumps.COMBINATION_RECORD,
                records=tuple(self.bank_c),
            )
        raise LookupError(bank_id)


def make_bridge(io: FakeIO) -> b.X5Bridge:
    bridge = b.X5Bridge.__new__(b.X5Bridge)
    bridge.channel = 0
    bridge.timeout = 0.01
    bridge.request = io.request  # type: ignore[method-assign]
    bridge.read_bank_dump = io.read_bank_dump  # type: ignore[method-assign]
    return bridge


def program_record(name: str = "Book Name") -> bytes:
    record = bytearray((index * 3) % 128 for index in range(dumps.PROGRAM_RECORD))
    record[:10] = name.ljust(10)[:10].encode("ascii")
    return bytes(record)


def combination_record(name: str = "Amber Keys") -> bytes:
    record = bytearray((index * 5) % 128 for index in range(dumps.COMBINATION_RECORD))
    record[:10] = name.ljust(10)[:10].encode("ascii")
    return bytes(record)


class TestProgramWrite:
    def test_success_order_and_read_back(self) -> None:
        io = FakeIO()
        bridge = make_bridge(io)
        record = program_record()
        bridge.write_program_record(record, 7)
        assert [m.parse(frame).function for frame in io.sent] == [
            m.Function.MODE_CHANGE,
            m.Function.PROGRAM_DUMP,
            m.Function.PROGRAM_WRITE_REQUEST,
            m.Function.MODE_CHANGE,
        ]
        assert io.bank_a[7] == record

    def test_nak_stops_before_the_write_request(self) -> None:
        io = FakeIO(nak=True)
        bridge = make_bridge(io)
        with pytest.raises(b.DeviceRefused):
            bridge.write_program_record(program_record(), 7)
        functions = [m.parse(frame).function for frame in io.sent]
        assert functions[:2] == [
            m.Function.MODE_CHANGE,
            m.Function.PROGRAM_DUMP,
        ]
        assert m.Function.PROGRAM_WRITE_REQUEST not in functions

    def test_read_back_mismatch_is_reported(self) -> None:
        io = FakeIO(corrupt=True)
        bridge = make_bridge(io)
        with pytest.raises(b.WriteVerificationError):
            bridge.write_program_record(program_record(), 7)

    def test_bad_size_and_destination(self) -> None:
        bridge = make_bridge(FakeIO())
        with pytest.raises(ValueError):
            bridge.write_program_record(bytes(163), 0)
        with pytest.raises(ValueError):
            bridge.write_program_record(program_record(), 100)


class TestCombinationWrite:
    def test_success_order_and_read_back(self) -> None:
        io = FakeIO()
        bridge = make_bridge(io)
        record = combination_record()
        bridge.write_combination_record(record, 12)
        assert [m.parse(frame).function for frame in io.sent] == [
            m.Function.MODE_CHANGE,
            m.Function.COMBINATION_PARAMETER_DUMP,
            m.Function.COMBINATION_WRITE_REQUEST,
            m.Function.MODE_CHANGE,
        ]
        assert io.bank_c[12] == record

    def test_nak_stops_before_the_write_request(self) -> None:
        io = FakeIO(nak=True)
        bridge = make_bridge(io)
        with pytest.raises(b.DeviceRefused):
            bridge.write_combination_record(combination_record(), 12)
        functions = [m.parse(frame).function for frame in io.sent]
        assert functions[:2] == [
            m.Function.MODE_CHANGE,
            m.Function.COMBINATION_PARAMETER_DUMP,
        ]
        assert m.Function.COMBINATION_WRITE_REQUEST not in functions

    def test_read_back_mismatch_is_reported(self) -> None:
        io = FakeIO(corrupt=True)
        bridge = make_bridge(io)
        with pytest.raises(b.WriteVerificationError):
            bridge.write_combination_record(combination_record(), 12)

    def test_bad_size_and_destination(self) -> None:
        bridge = make_bridge(FakeIO())
        with pytest.raises(ValueError):
            bridge.write_combination_record(bytes(135), 0)
        with pytest.raises(ValueError):
            bridge.write_combination_record(combination_record(), 100)


class TestMultiWrite:
    def test_multi_setup_round_trip(self) -> None:
        io = FakeIO()
        bridge = make_bridge(io)
        payload = bytes(range(35))
        bridge.write_multi_setup(payload)
        assert io.pending_55 == payload
        assert [m.parse(frame).function for frame in io.sent] == [
            m.Function.MODE_CHANGE,
            m.Function.MULTI_SETUP_DUMP,
            m.Function.MULTI_SETUP_DUMP_REQUEST,
        ]

    def test_multi_exp_round_trip(self) -> None:
        io = FakeIO()
        bridge = make_bridge(io)
        body = bytes((index * 7) % 128 for index in range(208))
        bridge.write_multi_exp(body)
        assert io.pending_68 == body
        assert [m.parse(frame).function for frame in io.sent] == [
            m.Function.MODE_CHANGE,
            m.Function.MULTI_DUMP,
            m.Function.MULTI_SETUP_EXP_DUMP_REQUEST,
        ]

    def test_multi_sizes_are_checked(self) -> None:
        bridge = make_bridge(FakeIO())
        with pytest.raises(ValueError):
            bridge.write_multi_setup(bytes(34))
        with pytest.raises(ValueError):
            bridge.write_multi_exp(bytes(207))

    def test_write_program_record_timeout_sends_only_mode_change(self) -> None:
        io = FakeIO(timeout_fail=True)
        bridge = make_bridge(io)
        with pytest.raises(TimeoutError):
            bridge.write_program_record(program_record(), 7)
        functions = [m.parse(frame).function for frame in io.sent]
        assert functions == [m.Function.MODE_CHANGE]
        assert m.Function.WRITE_COMPLETED not in functions

    def test_write_multi_setup_corrupt_raises(self) -> None:
        io = FakeIO(corrupt_multi=True)
        bridge = make_bridge(io)
        with pytest.raises(b.WriteVerificationError):
            bridge.write_multi_setup(bytes(range(35)))

    def test_write_multi_exp_corrupt_raises(self) -> None:
        io = FakeIO(corrupt_multi=True)
        bridge = make_bridge(io)
        body = bytes((index * 7) % 128 for index in range(208))
        with pytest.raises(b.WriteVerificationError):
            bridge.write_multi_exp(body)


class TestSwitchMode:
    def test_switch_mode_accepts_allowed(self) -> None:
        io = FakeIO()
        bridge = make_bridge(io)
        bridge.switch_mode(m.Mode.COMBINATION)
        bridge.switch_mode(m.Mode.PROGRAM)
        bridge.switch_mode(m.Mode.MULTI)
        frames = [m.parse(f) for f in io.sent]
        assert all(f.function == m.Function.MODE_CHANGE for f in frames)
        assert frames[0].payload[0] == 0
        assert frames[1].payload[0] == 2
        assert frames[2].payload[0] == 4

    def test_switch_mode_rejects_others(self) -> None:
        io = FakeIO()
        bridge = make_bridge(io)
        for bad in (1, 3, 5, -1):
            with pytest.raises(ValueError):
                bridge.switch_mode(bad)


class FakeOut:
    def __init__(self) -> None:
        self.sent: list[list[int]] = []

    def send_message(self, data) -> None:
        self.sent.append(list(data))


class TestSelect:
    def _bridge(self):
        from x5 import messages as m

        bridge = b.X5Bridge.__new__(b.X5Bridge)
        bridge.channel = 0
        bridge.timeout = 0.01
        out = FakeOut()
        bridge._out = out
        modes: list[int] = []

        def fake_request(outgoing, wanted, *, timeout=None):
            packet = m.parse(outgoing)
            assert packet is not None
            assert packet.function == m.Function.MODE_CHANGE
            modes.append(packet.payload[0])
            return m.Packet(
                channel=0, function=m.Function.DATA_LOAD_COMPLETED, payload=b""
            )

        bridge.request = fake_request  # type: ignore[method-assign]
        return bridge, out, modes

    def test_a_program_switches_to_program_mode_then_selects(self) -> None:
        from x5 import banks
        from x5 import messages as m

        bridge, out, modes = self._bridge()
        slot = banks.slot("A", 7)
        bridge.select(slot)
        assert modes == [m.Mode.PROGRAM]
        assert out.sent == [[0xB0, 0x00, 0x00], [0xB0, 0x20, 0x00], [0xC0, 0x07]]

    def test_g_melodic_sends_bank_select_then_pc(self) -> None:
        from x5 import banks
        from x5 import messages as m

        bridge, out, modes = self._bridge()
        slot = banks.by_number("G", 1)
        bridge.select(slot)
        assert modes == [m.Mode.PROGRAM]
        assert out.sent == [
            [0xB0, 0x00, 0x38],
            [0xB0, 0x20, 0x00],
            [0xC0, slot.program_change],
        ]

    def test_g129_and_g135(self) -> None:
        from x5 import banks

        bridge, out, _modes = self._bridge()
        slot = banks.by_number("G", 129)
        bridge.select(slot)
        assert out.sent == [[0xB0, 0x00, 0x3E], [0xB0, 0x20, 0x00], [0xC0, 0x00]]

        out.sent.clear()
        slot = banks.by_number("G", 135)
        bridge.select(slot)
        assert out.sent == [[0xB0, 0x00, 0x3E], [0xB0, 0x20, 0x00], [0xC0, 0x18]]

    def test_combination_switches_to_combi_mode_then_bare_pc(self) -> None:
        from x5 import banks
        from x5 import messages as m

        bridge, out, modes = self._bridge()
        slot = banks.slot("C", 5)
        bridge.select(slot)
        assert modes == [m.Mode.COMBINATION]
        assert out.sent == [[0xC0, 0x05]]

    def test_refused_mode_switch_sends_nothing_audible(self) -> None:
        from x5 import banks

        bridge, out, _modes = self._bridge()

        def refuse(*args, **kwargs):
            raise TimeoutError("fake silence")

        bridge.request = refuse  # type: ignore[method-assign]
        with pytest.raises(TimeoutError):
            bridge.select(banks.slot("A", 7))
        assert out.sent == []


class TestAuditionNotes:
    """The one Channel Voice emitter this feature added, kept honest."""

    def _bridge(self) -> b.X5Bridge:
        bridge = b.X5Bridge.__new__(b.X5Bridge)
        bridge.channel = 3
        bridge._out = FakeOut()
        return bridge

    def test_the_phrase_is_note_ons_then_note_offs_and_all_notes_off(
        self, monkeypatch
    ) -> None:
        monkeypatch.setattr(b.time, "sleep", lambda _seconds: None)
        bridge = self._bridge()
        bridge.audition_notes(notes=(48, 60), hold=0.01, gap=0.01)
        assert bridge._out.sent == [
            [0x93, 48, 100],
            [0x83, 48, 0],
            [0x93, 60, 100],
            [0x83, 60, 0],
            [0x83, 48, 0],
            [0x83, 60, 0],
            [0xB3, 123, 0],
        ]

    def test_an_interrupted_phrase_still_ends_silent(self, monkeypatch) -> None:
        def raise_on_phrase_rests(seconds: float) -> None:
            # The phrase's own rests (hold, gap) raise; _send's SEND_GAP
            # gap does not, so the finally's clean-up still goes out.
            if seconds >= 0.02:
                raise KeyboardInterrupt

        monkeypatch.setattr(b.time, "sleep", raise_on_phrase_rests)
        bridge = self._bridge()
        with pytest.raises(KeyboardInterrupt):
            bridge.audition_notes(notes=(48, 60, 67), hold=0.02, gap=0.02)
        # The loop died in the first note's hold, so every note-off comes
        # from the finally -- which is the point of it.
        assert bridge._out.sent == [
            [0x93, 48, 100],
            [0x83, 48, 0],
            [0x83, 60, 0],
            [0x83, 67, 0],
            [0xB3, 123, 0],
        ]

    def test_the_only_channel_voice_sender_is_named(self) -> None:
        """Structural, the plan's safety section by name.

        Everything the bridge says goes through ``request()`` or a
        ``messages`` builder handed to it. ``audition_notes`` is the one
        deliberate exception: a raw ``_send(bytes([...]))`` anywhere else
        would be a second note-on emitter nobody approved.
        """
        import ast
        from pathlib import Path

        source = (Path(__file__).resolve().parents[1] / "x5" / "bridge.py").read_text(
            encoding="utf-8"
        )
        tree = ast.parse(source)
        offenders: set[str] = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name == "request":
                continue
            for inner in ast.walk(node):
                if not (
                    isinstance(inner, ast.Call)
                    and isinstance(inner.func, ast.Attribute)
                    and inner.func.attr == "_send"
                ):
                    continue
                argument = inner.args[0] if inner.args else None
                if isinstance(argument, ast.Call) and isinstance(
                    argument.func, ast.Attribute
                ):
                    continue  # a SysEx builder from x5.messages, not a raw voice
                offenders.add(node.name)
        assert sorted(offenders) == ["audition_notes"], (
            f"raw _send outside the funnel: {sorted(offenders)}; only "
            f"request() and audition_notes may send without a messages builder"
        )
        audition = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "audition_notes"
        )
        assert any(
            isinstance(inner, ast.Call)
            and isinstance(inner.func, ast.Attribute)
            and inner.func.attr == "_send"
            and inner.args
            and isinstance(inner.args[0], ast.Call)
            and getattr(inner.args[0].func, "id", "") == "bytes"
            for inner in ast.walk(audition)
        ), "audition_notes no longer sends Channel Voice bytes itself"
