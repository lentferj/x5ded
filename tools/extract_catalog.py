#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# Reads, but does not redistribute, the user's own System Exclusive dumps.
# Its output is program and combination names, which are Korg's or a
# soundset author's, and is gitignored.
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

"""Build x5ded's name catalog from ``.syx`` dumps.

Give it any number of System Exclusive files. Each All Program or All
Combination dump found contributes its 100 names.

**Later files do not overwrite earlier ones**, and that is deliberate: a
directory of soundsets holds several dumps of the same bank, and silently
keeping whichever was read last would produce a catalog that matches no
actual instrument. The first file wins and the rest are reported as
skipped, so the user chooses by argument order rather than by accident.

Usage::

    python3 tools/extract_catalog.py ~/path/to/*.syx
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from typing import Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from x5 import banks  # noqa: E402
from x5 import dumps  # noqa: E402
from x5 import messages as m  # noqa: E402

DEFAULT_OUTPUT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "x5",
    "data",
    "catalog.json",
)


def build(paths: List[str]) -> tuple:
    out: Dict[str, List[dict]] = {}
    sources: Dict[str, str] = {}
    notes: List[str] = []

    for path in paths:
        base = os.path.basename(path)
        try:
            packets = dumps.read_syx_file(path)
        except OSError as exc:
            notes.append(f"{base}: cannot read ({exc})")
            continue
        if not packets:
            notes.append(f"{base}: no X5-family System Exclusive in it")
            continue
        for packet in packets:
            if packet.function not in (
                m.Function.ALL_PROGRAM_DUMP,
                m.Function.ALL_COMBINATION_DUMP,
            ):
                continue
            try:
                bank_id, names = dumps.names_from_dump(packet)
            except m.ProtocolError as exc:
                notes.append(f"{base}: {exc}")
                continue
            if bank_id in out:
                notes.append(
                    f"{base}: also holds bank {bank_id}; kept the one from "
                    f"{sources[bank_id]} and skipped this. Put the file you "
                    f"want first."
                )
                continue
            out[bank_id] = [
                {"pc": pc, "name": name} for pc, name in sorted(names.items())
            ]
            sources[bank_id] = base
    return out, sources, notes


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("syx", nargs="+", help="System Exclusive dump files")
    parser.add_argument("-o", "--output", default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    missing = [p for p in args.syx if not os.path.exists(p)]
    if missing:
        raise SystemExit(f"error: no such file: {', '.join(missing)}")

    banks_out, sources, notes = build(args.syx)
    for note in notes:
        print(f"note: {note}", file=sys.stderr)
    if not banks_out:
        raise SystemExit(
            "error: none of those files held an All Program or All "
            "Combination dump. x5ded works without a catalog, showing "
            "numbers only."
        )

    payload = {
        "source": "; ".join(f"{bank}={name}" for bank, name in sorted(sources.items())),
        "generated": datetime.date.today().isoformat(),
        "note": (
            "Generated locally by tools/extract_catalog.py from the "
            "user's own dumps. Not distributed with x5ded."
        ),
        "banks": banks_out,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=1, ensure_ascii=False)
        handle.write("\n")

    total = sum(len(rows) for rows in banks_out.values())
    print(f"wrote {args.output}: {total} names across {len(banks_out)} bank(s)")
    for bank_id in sorted(banks_out):
        entry = banks.bank(bank_id)
        print(
            f"  {bank_id} {entry.label:<16} {len(banks_out[bank_id]):>4}"
            f" / {entry.count}   from {sources[bank_id]}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
