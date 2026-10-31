#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Map 0x41 parameter numbers to Multi edit-buffer offsets, without storing.

The Multi setup is an edit buffer only: the X5DR does not store it. This
probe reads the 208-byte 0x68 body, sends one 0x41, diffs the body, and
reloads the original body with 0x68. It never sends 0x11 or 0x1A.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from x5 import bridge, dumps, write
from x5 import messages as m

__all__ = ["main", "probe_one", "read_body", "scan"]

PROBE_TIMEOUT = 2.0


def read_body(device: Any, *, timeout: float = PROBE_TIMEOUT) -> bytes:
    """The 208-byte Multi body: 16 part records plus the 16-byte tail."""
    multi = device.multi_setup(timeout=timeout)
    body = b"".join(multi.parts) + multi.tail
    expected = dumps.MULTI_RECORD * 16 + dumps.MULTI_TAIL
    if len(body) != expected:
        raise ValueError(f"multi body is {len(body)} bytes, not {expected}")
    return body


def _restore(device: Any, original: bytes, *, timeout: float) -> None:
    try:
        device.request(
            write.multi_exp_dump(original, device.channel),
            m.Function.DATA_LOAD_COMPLETED,
            timeout=timeout,
        )
    except Exception as exc:
        raise RuntimeError("probe could not restore the multi body") from exc
    if read_body(device, timeout=timeout) != original:
        raise RuntimeError("probe could not restore the multi body")


def probe_one(
    device: Any,
    parameter: int,
    value: int = 1,
    *,
    timeout: float = PROBE_TIMEOUT,
) -> dict[str, Any]:
    """Probe one 0x41 parameter in Multi mode."""
    before = read_body(device, timeout=timeout)
    result: dict[str, Any] = {"parameter": parameter, "value": value}
    try:
        device.request(
            write.parameter_change(parameter, value, device.channel),
            m.Function.DATA_LOAD_COMPLETED,
            timeout=timeout,
        )
        after = read_body(device, timeout=timeout)
        result["diff"] = [
            offset for offset in range(len(before)) if before[offset] != after[offset]
        ]
        result["before"] = before.hex()
        result["after"] = after.hex()
    except (bridge.DeviceRefused, TimeoutError) as exc:
        result["error"] = str(exc)
    finally:
        _restore(device, before, timeout=timeout)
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
    """Probe every Multi parameter in ``start..end``."""
    results: list[dict[str, Any]] = []
    for parameter in range(start, end + 1):
        if parameter % 16 == 0:
            print(f"Probing parameter {parameter}/{end}...")
        results.append(probe_one(device, parameter, value, timeout=timeout))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--end", type=int, default=163)
    parser.add_argument("--value", type=int, default=1)
    parser.add_argument("--out", default=None, help="write JSON here")
    args = parser.parse_args(argv)

    device = bridge.X5Bridge.connect()
    try:
        device.request(
            m.mode_change(m.Mode.MULTI, device.channel),
            m.Function.DATA_LOAD_COMPLETED,
            timeout=5,
        )
        results = scan(device, args.start, args.end, args.value)
    finally:
        try:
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
