#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# Records System Exclusive that a unit sends on its own, and writes them to a
# .syx file. It reads the user's own instrument data and does not redistribute
# it: the output is like the catalog, gitignored and theirs.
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

"""Capture what a unit dumps from its own front panel, into a ``.syx`` file.

This exists for the one thing x5ded cannot ask the X5D for. There is no
System Exclusive request for a Multi dump that we know of -- TODO.md item 5
records that the request code is unknown and must not be guessed -- but the
instrument's own dump page will send one on request from the panel:

    MIDI DUMP, Dump Data = MULTI, cursor to OK?, press the up button

That dump leaves the MIDI OUT like any other. So capturing it needs no
protocol knowledge at all: plug the unit's OUT into an interface's IN, start
this, press the buttons, stop.

**It sends nothing.** No output port is opened and no request is made, so
there is nothing here that could write to the instrument or make a sound. That
is deliberate and it is the only mode this tool has; every request in x5ded
that changes the unit is reachable some other way.

The manual also warns that a Multi dump is **two** messages -- the multi data
and then "Multi Setup Data (exp)" -- and that both are needed. Everything that
arrives is written, in order, so neither is lost.

Usage::

    python3 tools/capture_syx.py --port "U2MIDI Pro:..." --seconds 120
"""

from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from x5 import messages as m

DEFAULT_SECONDS = 120.0


def describe(data: bytes) -> str:
    """One line per message: what it is, as far as we can tell.

    A message x5ded does not recognise is still described -- its length, and
    the fact that it is not one of ours. "An X5 message we cannot parse" is a
    real answer, and a blank line would not be.
    """
    packet = m.parse(data)
    if packet is None:
        if len(data) >= 2 and data[0] == m.SYSEX_START:
            maker = data[1] if len(data) > 1 else 0
            return f"foreign SysEx, {len(data)} bytes, manufacturer {maker:#04x}"
        return f"not X5 System Exclusive ({len(data)} bytes)"
    leading = f", leading byte {packet.payload[0]:#04x}" if packet.payload else ""
    return (
        f"{packet.function_name} ({packet.function:#04x}), "
        f"{len(packet.payload)} payload bytes, channel {packet.channel}"
        f"{leading}"
    )


def _open_input(port: str):
    """Open ``port`` for reading and return the client. No output port."""
    from x5.bridge import MidiUnavailable, _client, list_ports

    try:
        ins, _outs = list_ports()
    except MidiUnavailable as exc:
        raise SystemExit(f"error: {exc}") from exc
    if port not in ins:
        raise SystemExit(
            f"error: no input port named {port!r}.\nhave:\n  " + "\n  ".join(ins)
        )

    midi_in = _client("in")
    # Nothing is filtered out here. A dump this tool has never seen is the
    # entire point of running it, and an input port with its filters left at
    # the defaults discards exactly the odd traffic worth looking at.
    midi_in.ignore_types(sysex=False, timing=True, active_sense=True)
    try:
        midi_in.open_port(ins.index(port))
    except Exception as exc:
        raise SystemExit(f"error: cannot open {port!r}: {exc}") from exc
    return midi_in


def _listen(midi_in, port: str, seconds: float, output: str) -> list[bytes]:
    """Collect every message that arrives, describing each as it lands.

    Each one is written to ``output`` and flushed as it arrives, not at the
    end. That is not a nicety: this tool exists for a fiddly front-panel
    procedure where the session may be interrupted, the unit switched off, or
    the operator lose confidence partway through -- and a dump that only
    reaches disk on a clean exit is a dump that gets lost. The first version
    buffered everything and wrote it on the way out, and the only reason the
    first real capture survived was a deliberate interrupt to save it.
    """
    written: list[bytes] = []
    deadline = time.time() + seconds
    try:
        with open(output, "wb") as handle:
            print(
                f"listening on {port}, writing {output} as it arrives, {seconds:g}s",
                file=sys.stderr,
            )
            print(
                "press the dump buttons now; nothing is being sent to the unit",
                file=sys.stderr,
            )
            while time.time() < deadline:
                message = midi_in.get_message()
                if message is None:
                    time.sleep(0.002)
                    continue
                data = bytes(message[0])
                written.append(data)
                handle.write(data)
                handle.flush()
                print(f"  [{len(written):>3}] {describe(data)}", file=sys.stderr)
    except KeyboardInterrupt:
        print("\ninterrupted; everything received is already on disk", file=sys.stderr)
    return written


def capture(port: str, seconds: float, output: str) -> int:
    """Listen on ``port`` for ``seconds``, writing everything to ``output``."""
    midi_in = _open_input(port)
    try:
        written = _listen(midi_in, port, seconds, output)
    finally:
        try:
            midi_in.close_port()
            midi_in.delete()
        except Exception:  # pragma: no cover - teardown
            pass

    if not written:
        print(
            "error: nothing arrived. Check the unit's MIDI OUT goes to this "
            "interface's IN, and that nothing else is holding the port.",
            file=sys.stderr,
        )
        return 1

    print(
        f"wrote {output}: {len(written)} message(s), "
        f"{sum(len(d) for d in written)} bytes",
        file=sys.stderr,
    )

    # Report what a later reader would make of it, using the project's own
    # parser, so a dump that does not decode is visible here and not only when
    # somebody tries to use it.
    unknown = [i for i, d in enumerate(written, 1) if m.parse(d) is None]
    if unknown:
        print(
            f"note: {len(unknown)} message(s) are not X5 frames "
            f"(index {unknown}); they are written anyway",
            file=sys.stderr,
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="capture_syx",
        description="Record SysEx a unit sends from its own front panel.",
    )
    parser.add_argument(
        "--port", required=True, help="input port to listen on (see `x5cli ports`)"
    )
    parser.add_argument(
        "--seconds",
        type=float,
        default=DEFAULT_SECONDS,
        help=f"how long to listen (default {DEFAULT_SECONDS:g})",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="capture.syx",
        help="file to write (default capture.syx)",
    )
    args = parser.parse_args(argv)
    return capture(args.port, args.seconds, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
