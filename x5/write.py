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

"""Pure frame builders for the X5D write path.

These build the bytes the bridge will send. No MIDI, no hardware.
"""

from __future__ import annotations

from x5 import dumps
from x5 import messages as m

__all__ = [
    "combination_parameter_dump",
    "combination_write_request",
    "multi_exp_dump",
    "multi_setup_dump",
    "multi_setup_dump_from_data",
    "parameter_change",
    "program_parameter_dump",
    "program_write_request",
]


def program_parameter_dump(record, channel: int = 0) -> bytes:
    """PROGRAM PARAMETER DUMP (0x40). Sends 164-byte program record packed to 188.

    Loads the edit buffer only; does not write internal memory.
    """
    if len(record) != dumps.PROGRAM_RECORD:
        raise ValueError(
            f"program record must be {dumps.PROGRAM_RECORD} bytes, got {len(record)}"
        )
    return m.frame(m.Function.PROGRAM_DUMP, m.pack7(record), channel=channel)


def program_write_request(destination: int, channel: int = 0) -> bytes:
    """PROGRAM WRITE REQUEST (0x11). Payload [0x00, pp].

    Stores the edit buffer to internal memory at program pp (0-99).
    """
    if not 0 <= destination <= 99:
        raise ValueError(f"program destination must be 0-99, got {destination}")
    return m.frame(
        m.Function.PROGRAM_WRITE_REQUEST, [0x00, destination], channel=channel
    )


def combination_parameter_dump(record, channel: int = 0) -> bytes:
    """COMBINATION PARAMETER DUMP (0x49).

    Sends 136-byte combination record packed to 156.
    Loads the edit buffer only; does not write internal memory.
    """
    if len(record) != dumps.COMBINATION_RECORD:
        raise ValueError(
            f"combination record must be {dumps.COMBINATION_RECORD} bytes, "
            f"got {len(record)}"
        )
    return m.frame(
        m.Function.COMBINATION_PARAMETER_DUMP, m.pack7(record), channel=channel
    )


def combination_write_request(destination: int, channel: int = 0) -> bytes:
    """COMBINATION WRITE REQUEST (0x1A). Payload [0x00, pp].

    Stores the edit buffer to internal memory at combination pp (0-99).
    """
    if not 0 <= destination <= 99:
        raise ValueError(f"combination destination must be 0-99, got {destination}")
    return m.frame(
        m.Function.COMBINATION_WRITE_REQUEST, [0x00, destination], channel=channel
    )


def multi_setup_dump(payload, channel: int = 0) -> bytes:
    """MULTI SETUP DATA DUMP (0x55). Payload is 35 bytes (34 packed + 1 leading)."""
    if len(payload) != 35:
        raise ValueError(f"multi setup payload must be 35 bytes, got {len(payload)}")
    return m.frame(m.Function.MULTI_SETUP_DUMP, payload, channel=channel)


def multi_setup_dump_from_data(leading: int, data, channel: int = 0) -> bytes:
    """MULTI SETUP DATA DUMP (0x55) from unpacked parts.

    Frame 0x55 with [leading, *pack7(data)]; require exactly 29 data bytes
    and 0 <= leading <= 0x7F.
    """
    if not 0 <= leading <= 0x7F:
        raise ValueError(f"multi setup leading must be 0-127, got {leading}")
    if len(data) != 29:
        raise ValueError(f"multi setup data must be 29 bytes, got {len(data)}")
    packed = m.pack7(data)
    if len(packed) != 34:
        raise ValueError(f"multi setup packed data must be 34 bytes, got {len(packed)}")
    payload = bytes([leading]) + bytes(packed)
    if len(payload) != 35:
        raise ValueError(f"multi setup payload must be 35 bytes, got {len(payload)}")
    return m.frame(m.Function.MULTI_SETUP_DUMP, payload, channel=channel)


def multi_exp_dump(body, channel: int = 0) -> bytes:
    """MULTI SETUP DATA(exp) DUMP (0x68). Sends 208-byte body packed.

    Loads the edit buffer only (not stored to internal memory).
    """
    if len(body) != 208:
        raise ValueError(f"multi exp body must be 208 bytes, got {len(body)}")
    return m.frame(m.Function.MULTI_DUMP, m.pack7(body), channel=channel)


def parameter_change(parameter: int, value: int, channel: int = 0) -> bytes:
    """PARAMETER CHANGE (0x41).

    Manual p. 179 (23), NOTE 12 (value format). Changes a single parameter
    in the edit buffer of the current mode (Program Edit, Combination Edit,
    or Multi). Values are 14-bit two's-complement in NOTE 12 layout.
    """
    if not 0 <= parameter <= 0x3FFF:
        raise ValueError(f"parameter must be 0-16383, got {parameter}")
    if not -8192 <= value <= 16383:
        raise ValueError(f"value must be -8192-16383, got {value}")
    v = value & 0x3FFF
    payload = [parameter & 0x7F, (parameter >> 7) & 0x7F, v & 0x7F, (v >> 7) & 0x7F]
    return m.frame(m.Function.PARAMETER_CHANGE, payload, channel=channel)
