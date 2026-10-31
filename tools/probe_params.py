#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Map 0x41 parameter numbers to edit-buffer offsets, without storing.

The probe reads the edit buffer, sends one 0x41 PARAMETER CHANGE, reads the
buffer again, records which bytes moved, and reloads the original record with
0x40. It never sends 0x11, so internal memory is untouched.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from x5 import bridge, dumps, write
from x5 import messages as m

__all__ = [
    "main",
    "probe_combination_one",
    "probe_one",
    "read_combination_edit",
    "read_edit",
    "scan",
    "scan_combination",
]

PROBE_TIMEOUT = 2.0


def read_edit(device: Any, *, timeout: float = PROBE_TIMEOUT) -> bytes:
    """Read the 164-byte program edit buffer (0x10 request, 0x40 reply)."""
    packet = device.request(
        m.current_program_dump_request(device.channel),
        m.Function.PROGRAM_DUMP,
        timeout=timeout,
    )
    record = m.unpack7(packet.payload)
    if len(record) != dumps.PROGRAM_RECORD:
        raise ValueError(
            f"edit buffer is {len(record)} bytes, not {dumps.PROGRAM_RECORD}"
        )
    return record


def read_combination_edit(device: Any, *, timeout: float = PROBE_TIMEOUT) -> bytes:
    """Read the 136-byte combination edit buffer."""
    return device.current_combination(timeout=timeout)


def _restore_combination(device: Any, original: bytes, *, timeout: float) -> None:
    """Reload the original combination edit buffer and prove it came back."""
    try:
        device.request(
            write.combination_parameter_dump(original, device.channel),
            m.Function.DATA_LOAD_COMPLETED,
            timeout=timeout,
        )
    except Exception as exc:
        raise RuntimeError("probe could not restore the edit buffer") from exc
    if read_combination_edit(device, timeout=timeout) != original:
        raise RuntimeError("probe could not restore the edit buffer")


def _restore(device: Any, original: bytes, *, timeout: float) -> None:
    """Reload the original edit buffer and prove it came back."""
    try:
        device.request(
            write.program_parameter_dump(original, device.channel),
            m.Function.DATA_LOAD_COMPLETED,
            timeout=timeout,
        )
    except Exception as exc:
        raise RuntimeError("probe could not restore the edit buffer") from exc
    if read_edit(device, timeout=timeout) != original:
        raise RuntimeError("probe could not restore the edit buffer")


def probe_one(
    device: Any,
    parameter: int,
    value: int = 1,
    *,
    timeout: float = PROBE_TIMEOUT,
) -> dict[str, Any]:
    """Probe one 0x41 parameter and return the offsets that changed.

    A refusal or timeout is recorded as ``error``; the edit buffer is restored
    either way. A restore failure raises :class:`RuntimeError` and the caller
    must stop.
    """
    before = read_edit(device, timeout=timeout)
    result: dict[str, Any] = {"parameter": parameter, "value": value}
    try:
        device.request(
            write.parameter_change(parameter, value, device.channel),
            m.Function.DATA_LOAD_COMPLETED,
            timeout=timeout,
        )
        after = read_edit(device, timeout=timeout)
        result["diff"] = [
            offset
            for offset in range(dumps.PROGRAM_RECORD)
            if before[offset] != after[offset]
        ]
        result["before"] = before.hex()
        result["after"] = after.hex()
    except (bridge.DeviceRefused, TimeoutError) as exc:
        result["error"] = str(exc)
    finally:
        _restore(device, before, timeout=timeout)
    result["restored"] = True
    return result


def probe_combination_one(
    device: Any,
    parameter: int,
    value: int = 1,
    *,
    timeout: float = PROBE_TIMEOUT,
) -> dict[str, Any]:
    """Probe one 0x41 parameter in Combination Edit mode."""
    before = read_combination_edit(device, timeout=timeout)
    result: dict[str, Any] = {"parameter": parameter, "value": value}
    try:
        device.request(
            write.parameter_change(parameter, value, device.channel),
            m.Function.DATA_LOAD_COMPLETED,
            timeout=timeout,
        )
        after = read_combination_edit(device, timeout=timeout)
        result["diff"] = [
            offset
            for offset in range(dumps.COMBINATION_RECORD)
            if before[offset] != after[offset]
        ]
        result["before"] = before.hex()
        result["after"] = after.hex()
    except (bridge.DeviceRefused, TimeoutError) as exc:
        result["error"] = str(exc)
    finally:
        _restore_combination(device, before, timeout=timeout)
    result["restored"] = True
    return result


def scan(
    device: Any,
    start: int = 0,
    end: int = 163,
    value: int = 1,
    *,
    timeout: float = PROBE_TIMEOUT,
) -> list[dict[str, Any]]:
    """Probe every parameter in ``start..end`` and return the results."""
    results: list[dict[str, Any]] = []
    for parameter in range(start, end + 1):
        if parameter % 16 == 0:
            print(f"Probing parameter {parameter}/{end}...")
        results.append(probe_one(device, parameter, value, timeout=timeout))
    return results


def scan_combination(
    device: Any,
    start: int = 0,
    end: int = 163,
    value: int = 1,
    *,
    timeout: float = PROBE_TIMEOUT,
) -> list[dict[str, Any]]:
    """Probe every combination parameter in ``start..end``."""
    results: list[dict[str, Any]] = []
    for parameter in range(start, end + 1):
        if parameter % 16 == 0:
            print(f"Probing parameter {parameter}/{end}...")
        results.append(probe_combination_one(device, parameter, value, timeout=timeout))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--end", type=int, default=163)
    parser.add_argument("--value", type=int, default=1)
    parser.add_argument("--out", default=None, help="write JSON here")
    parser.add_argument("--mode", choices=["program", "combination"], default="program")
    args = parser.parse_args(argv)

    device = bridge.X5Bridge.connect()
    try:
        if args.mode == "combination":
            device.request(
                m.mode_change(m.Mode.COMBINATION_EDIT, device.channel),
                m.Function.DATA_LOAD_COMPLETED,
                timeout=5,
            )
            results = scan_combination(device, args.start, args.end, args.value)
        else:
            device.request(
                m.mode_change(m.Mode.PROGRAM_EDIT, device.channel),
                m.Function.DATA_LOAD_COMPLETED,
                timeout=5,
            )
            results = scan(device, args.start, args.end, args.value)
    finally:
        try:
            if args.mode == "combination":
                device.request(
                    m.mode_change(m.Mode.COMBINATION, device.channel),
                    m.Function.DATA_LOAD_COMPLETED,
                    timeout=5,
                )
            else:
                device.request(
                    m.mode_change(m.Mode.PROGRAM, device.channel),
                    m.Function.DATA_LOAD_COMPLETED,
                    timeout=5,
                )
        finally:
            device.close()

    payload = json.dumps(results, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.write("\n")
        print(f"wrote {args.out}")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
