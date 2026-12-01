#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# This generator reads and writes only invented data. The records are byte
# patterns and the names are made up, so the fixture redistributes nothing
# that came off an instrument, a soundset or Korg's factory banks.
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

"""Write the pre-cutover v1 library fixture.

``x5/syxdb.py`` is about to become a thin binding of ``vinsynlib.syxdb``.
The migration test needs a store that the *retiring* local implementation
wrote, with its own schema and its own digests -- a hand-written SQLite file
would prove only that the test can copy a schema, not that a real v1 library
survives the move. So this tool builds one through the legacy insert path and
nothing else, and is run once, before the cutover. After it, ``x5.syxdb`` is
the library's and the tool would no longer be producing the legacy shape.

Two runs must agree byte for byte, which is why every input is fixed here:

* the records are deterministic byte patterns, not random ones;
* the names are invented (never a Korg program, combination or drum name),
  and both spellings the legacy store treats differently are present -- a
  centred name whose leading spaces :func:`x5.messages.decode_name` keeps, and
  a supplied name whose trailing spaces the legacy ``insert_record`` stores
  verbatim, as the shared library's own insert path does not;
* ``imported_at`` reads a frozen clock, so no timestamp drifts between runs.

The fixture is deliberately small but not degenerate: one program is renamed
to give the fingerprint layer a full duplicate, and one combination changes a
single effect-block byte to give it an FX-only duplicate. Both are what the
pre-cutover digests and tiers are compared against after the move.

Usage::

    python3 tools/dump_legacy_v1_fixture.py
    python3 tools/dump_legacy_v1_fixture.py --out /tmp/opencode/legacy.db
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import x5  # noqa: E402
from x5 import dumps, effects, messages, syxdb  # noqa: E402

__all__ = [
    "FIXTURE_PATH",
    "build",
    "fixture_sha256",
    "main",
]

#: Where the committed fixture lives. ``--out`` can point anywhere else, which
#: is how the determinism check runs the generator twice without touching it.
FIXTURE_PATH = REPO_ROOT / "tests" / "fixtures" / "legacy_v1_library.db"

#: The frozen ``imported_at`` origin and the step between rows. A fixed step
#: rather than one value keeps the "added" order -- and the survivor order it
#: feeds -- real, while staying identical on every run.
FIRST_IMPORTED_AT = 1_750_000_000.0
IMPORT_STEP_SECONDS = 60.0

#: The byte pattern's multiplier. Any odd, size-independent step gives the
#: records distinct content; 31 is used so consecutive bytes differ visibly.
_PATTERN_STEP = 31


@dataclass(frozen=True)
class _Row:
    """One fixture row: its bytes, its provenance and its annotations.

    ``name`` is ``None`` when the row takes the name the record itself
    carries, which is the path a real import uses. A supplied name is the
    legacy store's other spelling, and is how the trailing-space case exists.
    """

    kind: str
    record: bytes
    source_kind: str
    source_path: str
    source_slot: int | None
    source_label: str
    name: str | None = None
    favourite: bool = False
    rating: int = 0
    tags: str = ""
    note: str = ""


def _record(kind: str, seed: int, field: str) -> bytes:
    """One deterministic record of ``kind`` with ``field`` in its name bytes.

    The body is a repeating byte pattern, so no fixture byte comes from an
    instrument or a random source. Only the length is meaningful to the store;
    the layout that the digest code reads -- name first, effect block at
    :func:`x5.effects.block_offset` -- is what the pattern is laid over.
    """
    size = dumps.PROGRAM_RECORD if kind == syxdb.PROGRAM else dumps.COMBINATION_RECORD
    data = bytearray((seed + index * _PATTERN_STEP) % 256 for index in range(size))
    data[: messages.NAME_LEN] = bytes(messages.encode_name(field))
    return bytes(data)


def _relabel(record: bytes, field: str) -> bytes:
    """The same record with only its name bytes replaced.

    The sound digest masks the name, so this is a full duplicate of
    ``record`` under a different name -- the ``names_differ`` case.
    """
    data = bytearray(record)
    data[: messages.NAME_LEN] = bytes(messages.encode_name(field))
    return bytes(data)


def _refx(record: bytes, kind: str) -> bytes:
    """The same record with one effect-block byte flipped.

    The sound digest masks the effect block too, so this stays the same sound
    and becomes the ``"fx-only"`` tier against ``record``. The byte is found
    through :func:`x5.effects.block_offset` rather than as a literal, the way
    the store's own mask does.
    """
    data = bytearray(record)
    start = effects.block_offset(kind)
    data[start] ^= 0xFF
    return bytes(data)


#: The records, built once at import time from fixed bytes. The names are
#: invented and the spellings are the two the store distinguishes.
_CENTRED_PROGRAM = _record(syxdb.PROGRAM, 0x11, "  CINDER  ")
_TRAILING_PROGRAM = _record(syxdb.PROGRAM, 0x2B, "TIDEWARD")
_DUSK_COMBINATION = _record(syxdb.COMBINATION, 0x51, "DUSK ARCH")
_PALE_COMBINATION = _record(syxdb.COMBINATION, 0x63, "PALE HUSH")

_ROWS: tuple[_Row, ...] = (
    _Row(
        kind=syxdb.PROGRAM,
        record=_CENTRED_PROGRAM,
        source_kind="syx",
        source_path="invented/legacy-programs.syx",
        source_slot=0,
        source_label="bank A",
        favourite=True,
        rating=5,
        tags="fixture, warm",
        note="invented row, fully annotated",
    ),
    _Row(
        kind=syxdb.PROGRAM,
        record=_TRAILING_PROGRAM,
        source_kind="sqs",
        source_path="invented/legacy-set.sqs",
        source_slot=17,
        source_label="bank A",
        name="TIDEWARD  ",
    ),
    _Row(
        kind=syxdb.PROGRAM,
        record=_relabel(_CENTRED_PROGRAM, "CINDER"),
        source_kind="syx",
        source_path="invented/legacy-programs.syx",
        source_slot=3,
        source_label="bank A",
    ),
    _Row(
        kind=syxdb.COMBINATION,
        record=_DUSK_COMBINATION,
        source_kind="device",
        source_path="",
        source_slot=42,
        source_label="device C",
        favourite=True,
        rating=4,
    ),
    _Row(
        kind=syxdb.COMBINATION,
        record=_PALE_COMBINATION,
        source_kind="syx",
        source_path="invented/legacy-combinations.syx",
        source_slot=99,
        source_label="bank C",
    ),
    _Row(
        kind=syxdb.COMBINATION,
        record=_refx(_DUSK_COMBINATION, syxdb.COMBINATION),
        source_kind="device",
        source_path="",
        source_slot=43,
        source_label="device C",
        rating=2,
    ),
)


class _FrozenClock:
    """The callable the legacy store reads instead of the wall clock.

    The legacy ``insert_record`` writes ``time.time()`` into ``imported_at``.
    Replacing it for the life of this one-shot process is what makes two runs
    produce the same bytes; there is no need to restore it afterwards, and a
    step between rows keeps the ordering fields from collapsing to one value.
    """

    def __init__(self) -> None:
        self._calls = 0

    def __call__(self) -> float:
        """The next fixed timestamp, one import step after the last."""
        stamp = FIRST_IMPORTED_AT + self._calls * IMPORT_STEP_SECONDS
        self._calls += 1
        return stamp


def build(path: Path) -> int:
    """Write the fixture at ``path`` and return its row count.

    A fresh store is always built: the file and any WAL companions a previous
    run left beside it are removed first, because inserting into an existing
    library would double the rows and stop the output from being a function of
    this script alone.
    """
    for suffix in ("", "-wal", "-shm"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
    # The legacy store reads the clock through the module it imported, so this
    # is the switch it actually uses. The annotation is for mypy: replacing a
    # module function is the point here, not a type confusion.
    x5.syxdb.time.time = _FrozenClock()  # type: ignore[method-assign]
    library = syxdb.SyxLibrary(str(path))
    try:
        for row in _ROWS:
            library.insert_record(
                row.record,
                kind=row.kind,
                source_kind=row.source_kind,
                source_path=row.source_path,
                source_slot=row.source_slot,
                source_label=row.source_label,
                name=row.name,
                favourite=row.favourite,
                rating=row.rating,
                tags=row.tags,
                note=row.note,
            )
        return library.count(inactive=True)
    finally:
        library.close()


def fixture_sha256(path: Path) -> str:
    """The SHA-256 hex digest of the file at ``path``, read in blocks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    """Write the fixture and report the two facts that pin it."""
    parser = argparse.ArgumentParser(
        description="write the pre-cutover v1 sysex-library fixture"
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=FIXTURE_PATH,
        help="write here instead of tests/fixtures/legacy_v1_library.db",
    )
    args = parser.parse_args(argv)
    rows = build(args.out)
    print(f"{args.out}: {rows} rows, sha256 {fixture_sha256(args.out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
