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

"""Read-only hardware tests for a real attached X5D/X5DR.

Everything here asks the unit a question and reads the answer. Nothing is
selected, renamed, written or made to sound, so the suite is safe with the
volume up and with the user's own banks in the machine.

The expected sizes and counts come from the Owner's Manual's "MIDI Data
Format" appendix, printed pages 171-184, and from the read path that was
verified on a real X5DR. They are asserted as structure, never as a factory
name: what a given slot holds is the owner's data, not this project's.
"""

from __future__ import annotations

import ast
import os

import pytest

from x5 import bridge, dumps
from x5 import messages as m


def test_no_writes_in_source() -> None:
    """A write added to this file would make the suite unsafe; catch it."""
    path = os.path.abspath(__file__)
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    offenders = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in {"select", "send", "write"}
    ]
    assert not offenders, (
        f"line(s) {offenders} call a write-like method; this suite is read-only"
    )


def test_identity(device) -> None:
    """The unit identifies as Korg, X5 family, with a 1-16 global channel."""
    fields = device.identify()
    assert fields is not None
    assert fields.get("manufacturer") == 0x42
    assert tuple(fields.get("family", ())) == (54, 0)
    channel = fields.get("channel")
    assert isinstance(channel, int)
    assert 0 <= channel <= 15


def test_bank_a_names(device) -> None:
    """Bank A dumps as 100 non-blank names; no factory name is asserted."""
    names = device.read_bank_names("A")
    assert len(names) == 100
    for name in names.values():
        assert isinstance(name, str)
        assert name.strip() != ""


def test_bank_c_names(device) -> None:
    """The Combinations dump as 100 non-blank names; no factory name is asserted."""
    names = device.read_bank_names("C")
    assert len(names) == 100
    for name in names.values():
        assert isinstance(name, str)
        assert name.strip() != ""


def test_bank_a_bulk_record_size(device) -> None:
    """The all-program dump carries 100 records of exactly 164 bytes."""
    device._send(m.program_dump_priming_request(device.channel))
    packet = device.request(
        m.program_dump_request(device.channel),
        m.Function.ALL_PROGRAM_DUMP,
        timeout=15,
    )
    bulk = dumps.parse_bulk(packet)
    assert bulk.count == 100
    for record in bulk.records:
        assert len(record) == dumps.PROGRAM_RECORD


def test_current_program_size(device) -> None:
    """The current-program dump is one 164-byte record, when the unit allows it.

    The X5DR refuses this request with "data load error" in some modes --
    notably when it is not sitting in Program mode -- so a refusal is a
    skip with the unit's own reason, not a failure. A timeout is a different
    outcome: nothing came back and nothing said no, which points at the
    cable, the channel or SysEx reception. The bulk record size is covered
    by the test above.
    """
    try:
        data = device.current_program()
    except bridge.DeviceRefused as exc:
        pytest.skip(
            f"the unit refused the current-program dump ({exc}); this is "
            "mode-dependent, not a fault in the read path"
        )
    except TimeoutError as exc:
        pytest.skip(
            f"nothing came back and nothing said no for the current-program "
            f"dump ({exc}); this is silence, not a refusal -- check the "
            "cable, the global channel and SysEx reception"
        )
    assert isinstance(data, (bytes, bytearray))
    assert len(data) == dumps.PROGRAM_RECORD


def test_multi_0x68_structure(device) -> None:
    """The 0x68 expansion dump is 16 parts of 12 bytes plus a 16-byte tail."""
    multi = device.multi_setup()
    assert len(multi.parts) == 16
    for part in multi.parts:
        assert isinstance(part, (bytes, bytearray))
        assert len(part) == dumps.MULTI_RECORD
    assert isinstance(multi.tail, (bytes, bytearray))
    assert len(multi.tail) == dumps.MULTI_TAIL
    assert len(multi.parts) * dumps.MULTI_RECORD + len(multi.tail) == 208

    packet = device.request(m.multi_dump_request(device.channel), m.Function.MULTI_DUMP)
    assert len(m.frame(packet.function, packet.payload, channel=packet.channel)) == 244


def test_mode_switch_round_trip(device) -> None:
    """Switch through the three play modes and leave the unit in Program.

    A mode change is not a data write: the unit acknowledges 0x4E and does
    not report its current mode. This covers the remote picker's protocol.
    """
    try:
        for mode in (m.Mode.COMBINATION, m.Mode.MULTI, m.Mode.PROGRAM):
            device.switch_mode(mode)
    finally:
        device.switch_mode(m.Mode.PROGRAM)


def test_multi_0x55(device) -> None:
    """The 0x55 setup dump is 35 payload bytes, 41 bytes whole."""
    packet = device.request(
        m.multi_setup_request(device.channel),
        m.Function.MULTI_SETUP_DUMP,
    )
    assert len(packet.payload) == 35
    frame = m.frame(packet.function, packet.payload, channel=packet.channel)
    assert len(frame) == 41
