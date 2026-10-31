# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Tests for the Multi edit-buffer probe."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tools import probe_multi
from x5 import bridge, dumps
from x5 import messages as m


class FakeMulti:
    channel = 0

    def __init__(self, buffer: bytes) -> None:
        self.buffer = bytearray(buffer)
        self.sent: list[int] = []

    def multi_setup(self, *, timeout=None):
        parts = tuple(
            bytes(self.buffer[index * 12 : (index + 1) * 12]) for index in range(16)
        )
        tail = bytes(self.buffer[192:])
        return dumps.MultiDump(parts=parts, tail=tail)

    def request(self, outgoing: bytes, wanted: int, *, timeout=None):
        packet = m.parse(outgoing)
        assert packet is not None
        self.sent.append(packet.function)
        if packet.function == m.Function.PARAMETER_CHANGE:
            self.buffer[1] = packet.payload[2]
            return m.Packet(0, m.Function.DATA_LOAD_COMPLETED, b"")
        if packet.function == m.Function.MULTI_DUMP:
            self.buffer = bytearray(m.unpack7(packet.payload))
            return m.Packet(0, m.Function.DATA_LOAD_COMPLETED, b"")
        raise AssertionError(f"unexpected function {packet.function:#04x}")


def body() -> bytes:
    return bytes((index * 3) % 128 for index in range(208))


def test_read_body_is_208_bytes() -> None:
    assert len(probe_multi.read_body(FakeMulti(body()))) == 208


def test_probe_reports_diff_and_restores() -> None:
    device = FakeMulti(body())
    result = probe_multi.probe_one(device, 0, 7)
    assert result["diff"] == [1]
    assert result["restored"] is True
    assert bytes(device.buffer) == body()
    assert m.Function.PARAMETER_CHANGE in device.sent
    assert m.Function.MULTI_DUMP in device.sent


def test_restore_failure_raises() -> None:
    class Bad(FakeMulti):
        def request(self, outgoing, wanted, *, timeout=None):
            packet = m.parse(outgoing)
            assert packet is not None
            if packet.function == m.Function.MULTI_DUMP:
                raise bridge.DeviceRefused(m.Function.DATA_LOAD_ERROR)
            return super().request(outgoing, wanted, timeout=timeout)

    with pytest.raises(RuntimeError, match="could not restore"):
        probe_multi.probe_one(Bad(body()), 0, 7)


def test_source_has_no_store_calls() -> None:
    source = Path(probe_multi.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden = {
        "program_write_request",
        "combination_write_request",
        "multi_setup_dump",
    }
    found = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in forbidden
    }
    assert not found, f"Multi probe calls a store/other dump: {found}"
