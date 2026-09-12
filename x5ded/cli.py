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

"""``x5cli`` -- the same information as the TUI, in a pipe.

The bank table, the numbering and the catalog are x5ded's own data, so most
of this needs no unit and no MIDI stack. ``select`` is the only command that
makes a sound.
"""

from __future__ import annotations

import argparse
import sys
from typing import Callable, Dict, List, Optional

from x5 import banks
from x5 import catalog as cat

__all__ = ["main", "build_parser"]


def _table(rows: List[List[str]], headers: List[str]) -> str:
    if not rows:
        return ""
    widths = [len(h) for h in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    out = ["  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)).rstrip(),
           "  ".join("-" * widths[i] for i in range(len(headers)))]
    for row in rows:
        out.append("  ".join(cell.ljust(widths[i])
                             for i, cell in enumerate(row)).rstrip())
    return "\n".join(out)


def _catalog(args) -> cat.Catalog:
    return cat.load(getattr(args, "catalog", None))


# --- offline -----------------------------------------------------------------


def _cmd_banks(_device, args) -> None:
    catalog = _catalog(args)
    rows = []
    for entry in banks.BANKS:
        named = sum(1 for s in banks.slots(entry.id)
                    if catalog.name(entry.id, s.program_change))
        rows.append([
            entry.id, entry.label, entry.kind, str(entry.count),
            f"{entry.first_number}-{entry.last_number}",
            f"{named}", "writable" if entry.writable else "read-only",
        ])
    print(_table(rows, ["id", "label", "kind", "slots", "displayed as",
                        "named", ""]))


def _cmd_list(_device, args) -> None:
    catalog = _catalog(args)
    rows = []
    for entry in banks.slots(args.bank):
        rows.append([
            entry.display,
            catalog.display_name(args.bank, entry.program_change),
            str(entry.program_change),
        ])
    print(_table(rows, ["#", "name", "PC"]))


def _cmd_find(_device, args) -> None:
    catalog = _catalog(args)
    hits = catalog.search(args.name)
    if not hits:
        print(f"nothing matching {args.name!r}", file=sys.stderr)
        return
    rows = []
    for bank_id, program_change, name in hits:
        try:
            entry = banks.slot(bank_id, program_change)
        except LookupError:
            continue
        rows.append([bank_id, entry.display, name, str(entry.program_change)])
    print(_table(rows, ["bank", "#", "name", "PC"]))


def _cmd_ports(_device, _args) -> None:
    from x5.bridge import MidiUnavailable, likely_korg_ports, list_ports

    try:
        ins, outs = list_ports()
        likely = set(likely_korg_ports())
    except MidiUnavailable as exc:
        raise SystemExit(f"error: {exc}") from exc
    both = set(ins) & set(outs)
    for label, names in (("inputs", ins), ("outputs", outs)):
        print(f"{label}:")
        for name in names:
            marks = []
            if name in both:
                marks.append("bidirectional")
            if name in likely:
                marks.append("name mentions Korg")
            print(f"  {name}" + (f"   [{', '.join(marks)}]" if marks else ""))
        if not names:
            print("  (none)")
    print("\nA name hint only orders the search. An X5DR on a DIN cable is")
    print("behind an interface whose name says nothing about it; `x5cli")
    print("status` asks every bidirectional port who is there.")


# --- device ------------------------------------------------------------------


def _cmd_status(device, _args) -> None:
    fields = device.identify()
    if fields is None:
        raise SystemExit("error: nothing answered an Identity Request.")
    print(f"port            {device.description}")
    print(f"manufacturer    {fields['manufacturer']:#04x}"
          f"{'  (Korg)' if fields['is_korg'] else ''}")
    print(f"family          {fields['family']}"
          f"{'  (X5 family)' if fields['is_x5_family'] else ''}")
    print(f"global channel  {fields['channel'] + 1}")
    print("\nThe global channel comes from the unit itself. Every other")
    print("request is answered only on it, so this is the one number worth")
    print("reading before anything else.")


def _cmd_current(device, _args) -> None:
    """The program the unit is on. Read-only, makes no sound."""
    from x5 import dumps

    record = device.current_program()
    print(f"current program: {dumps.program_name(record)!r} "
          f"({len(record)} bytes)")


def _cmd_names(device, args) -> None:
    """Read a bank's names off the unit. Read-only, **makes no sound**."""
    names = device.read_bank_names(args.bank)
    catalog = _catalog(args)
    rows = []
    for program_change in sorted(names):
        entry = banks.slot(args.bank, program_change)
        printed = catalog.name(args.bank, program_change) or ""
        live = names[program_change]
        rows.append([entry.display, live, printed,
                     "*" if printed and printed != live else ""])
    print(_table(rows, ["#", "on the unit", "in the catalog", ""]))


def _cmd_select(device, args) -> None:
    """Select a program. **This changes what the unit is playing.**"""
    entry = banks.slot(args.bank, args.pc)
    device.select(entry, channel=None if args.channel is None
                  else args.channel - 1)
    print(f"sent program change {entry.program_change} on channel "
          f"{(args.channel or device.channel + 1)}")
    print(f"which selects {entry} IF the unit is already on bank "
          f"{entry.bank.label}.")
    print("The X5D's banks are not reached by Bank Select: the bank is")
    print("chosen on the unit, and a freshly powered X5D sits in Bank G")
    print("whatever a sequencer sends. x5ded does not pretend otherwise.")


_COMMANDS: Dict[str, Callable] = {
    "banks": _cmd_banks,
    "list": _cmd_list,
    "find": _cmd_find,
    "ports": _cmd_ports,
    "status": _cmd_status,
    "current": _cmd_current,
    "names": _cmd_names,
    "select": _cmd_select,
}

_OFFLINE = {"banks", "list", "find", "ports"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="x5cli", description="Browse a Korg X5D/X5DR's sounds.")
    parser.add_argument("--port")
    parser.add_argument("--recv-port")
    parser.add_argument("--demo", action="store_true",
                        help="built-in demo device; opens no MIDI ports")
    parser.add_argument("--midi-channel", type=int, default=None,
                        help="the unit's global channel, 1-16. Autodetect "
                             "reads it from the unit, so this is rarely "
                             "needed.")
    parser.add_argument("--channel", type=int, default=None,
                        help="channel to send a program change on, 1-16")
    parser.add_argument("--catalog", default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("banks", help="the bank table (no unit needed)")
    sp = sub.add_parser("list", help="one bank's slots (no unit needed)")
    sp.add_argument("bank", choices=banks.bank_ids())
    sp = sub.add_parser("find", help="search names (no unit needed)")
    sp.add_argument("name")
    sub.add_parser("ports", help="MIDI ports on this host")
    sub.add_parser("status", help="ask the unit who it is")
    sub.add_parser("current", help="the program the unit is on (silent)")
    sp = sub.add_parser("names",
                        help="read a bank's names off the unit (silent)")
    sp.add_argument("bank", choices=["A", "C"])
    sp = sub.add_parser("select", help="select a program ON THE UNIT")
    sp.add_argument("bank", choices=banks.bank_ids())
    sp.add_argument("pc", type=int)
    return parser


def _build_device(args):
    if args.demo:
        from x5ded.demo import DemoDevice

        return DemoDevice()
    from x5 import bridge as b

    b.install_clean_exit()
    if args.port:
        return b.X5Bridge.open(
            args.port, recv_port=args.recv_port,
            channel=(args.midi_channel - 1) if args.midi_channel else 0)
    return b.X5Bridge.autodetect(
        on_try=lambda name: print(f"  probing {name}...", file=sys.stderr))


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    handler = _COMMANDS[args.command]
    for name in ("channel", "midi_channel"):
        value = getattr(args, name, None)
        if value is not None and not 1 <= value <= 16:
            sys.exit(f"error: --{name.replace('_', '-')} is 1-16")

    if args.command in _OFFLINE:
        try:
            handler(None, args)
        except (LookupError, ValueError) as exc:
            sys.exit(f"error: {exc}")
        return 0

    try:
        device = _build_device(args)
    except Exception as exc:
        sys.exit(f"error: {exc}")
    try:
        handler(device, args)
    except (LookupError, TimeoutError, ValueError, RuntimeError) as exc:
        sys.exit(f"error: {exc}")
    finally:
        device.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
