# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Tests for the 0x41 edit-buffer probe harness."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tools import probe_params
from x5 import bridge, dumps
from x5 import messages as m


class FakeDevice:
    """A fake bridge with a 164-byte edit buffer."""

    channel = 0

    def __init__(
        self,
        buffer: bytes,
        *,
        offsets_for: dict[int, list[int]] | None = None,
        refused: set[int] | None = None,
        fail_restore: bool = False,
    ) -> None:
        self.buffer = bytearray(buffer)
        self.offsets_for = offsets_for or {}
        self.refused = refused or set()
        self.fail_restore = fail_restore
        self.sent: list[int] = []

    def request(self, outgoing: bytes, wanted: int, *, timeout=None):
        packet = m.parse(outgoing)
        assert packet is not None
        self.sent.append(packet.function)
        if packet.function == m.Function.MODE_CHANGE:
            return m.Packet(0, m.Function.DATA_LOAD_COMPLETED, b"")
        if packet.function == m.Function.CURRENT_PROGRAM_DUMP_REQUEST:
            return m.Packet(0, m.Function.PROGRAM_DUMP, m.pack7(bytes(self.buffer)))
        if packet.function == m.Function.PARAMETER_CHANGE:
            parameter = packet.payload[0] | (packet.payload[1] << 7)
            value = packet.payload[2] | (packet.payload[3] << 7)
            if parameter in self.refused:
                raise bridge.DeviceRefused(m.Function.DATA_LOAD_ERROR)
            for offset in self.offsets_for.get(parameter, [0]):
                self.buffer[offset] = value & 0x7F
            return m.Packet(0, m.Function.DATA_LOAD_COMPLETED, b"")
        if packet.function == m.Function.PROGRAM_DUMP:
            if self.fail_restore:
                raise bridge.DeviceRefused(m.Function.DATA_LOAD_ERROR)
            self.buffer = bytearray(m.unpack7(packet.payload))
            return m.Packet(0, m.Function.DATA_LOAD_COMPLETED, b"")
        raise AssertionError(f"unexpected function {packet.function:#04x}")


def buffer() -> bytes:
    return bytes((index * 3) % 128 for index in range(dumps.PROGRAM_RECORD))


def test_read_edit_returns_164_bytes() -> None:
    device = FakeDevice(buffer())
    assert probe_params.read_edit(device) == buffer()


def test_probe_one_reports_one_offset_and_restores() -> None:
    device = FakeDevice(buffer(), offsets_for={7: [42]})
    result = probe_params.probe_one(device, 7, 5)
    assert result["diff"] == [42]
    assert result["restored"] is True
    assert bytes(device.buffer) == buffer()
    assert m.Function.PARAMETER_CHANGE in device.sent
    assert m.Function.PROGRAM_DUMP in device.sent


def test_probe_one_reports_two_offsets() -> None:
    device = FakeDevice(buffer(), offsets_for={7: [10, 11]})
    result = probe_params.probe_one(device, 7, 5)
    assert result["diff"] == [10, 11]


def test_refused_parameter_is_recorded_and_restored() -> None:
    device = FakeDevice(buffer(), refused={9})
    result = probe_params.probe_one(device, 9, 1)
    assert "error" in result
    assert result["restored"] is True
    assert bytes(device.buffer) == buffer()


def test_restore_failure_raises() -> None:
    device = FakeDevice(buffer(), fail_restore=True)
    with pytest.raises(RuntimeError, match="could not restore"):
        probe_params.probe_one(device, 1, 1)


def test_scan_returns_one_result_per_parameter() -> None:
    device = FakeDevice(buffer(), offsets_for={0: [0], 1: [1]})
    results = probe_params.scan(device, start=0, end=3)
    assert [item["parameter"] for item in results] == [0, 1, 2, 3]


def test_source_has_no_store_calls() -> None:
    source = Path(probe_params.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden = {
        "program_write_request",
        "combination_write_request",
        "multi_setup_dump",
        "multi_exp_dump",
    }
    found = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in forbidden
    }
    assert not found, f"probe harness calls a store function: {found}"


class ComboFake:
    channel = 0

    def __init__(self, buffer: bytes) -> None:
        self.buffer = bytearray(buffer)
        self.sent: list[int] = []

    def current_combination(self, *, timeout=None):
        return bytes(self.buffer)

    def request(self, outgoing: bytes, wanted: int, *, timeout=None):
        packet = m.parse(outgoing)
        assert packet is not None
        self.sent.append(packet.function)
        if packet.function == m.Function.PARAMETER_CHANGE:
            self.buffer[1] = packet.payload[2]
            return m.Packet(0, m.Function.DATA_LOAD_COMPLETED, b"")
        if packet.function == m.Function.COMBINATION_PARAMETER_DUMP:
            self.buffer = bytearray(m.unpack7(packet.payload))
            return m.Packet(0, m.Function.DATA_LOAD_COMPLETED, b"")
        raise AssertionError(f"unexpected function {packet.function:#04x}")


def test_combination_probe_reports_diff_and_restores() -> None:
    original = bytes([0] * dumps.COMBINATION_RECORD)
    device = ComboFake(original)
    result = probe_params.probe_combination_one(device, 0, 7)
    assert result["diff"] == [1]
    assert result["restored"] is True
    assert bytes(device.buffer) == original
    assert m.Function.PARAMETER_CHANGE in device.sent
    assert m.Function.COMBINATION_PARAMETER_DUMP in device.sent
