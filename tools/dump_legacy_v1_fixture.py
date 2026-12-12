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

``x5/syxdb.py`` is now a thin binding of ``vinsynlib.syxdb``, so this tool
can no longer build the fixture through the project's store: opening a
store today writes the shared schema, not the v1 shape the adopter-v1
migration has to be proven against. The tool therefore *pins* the legacy
v1 DDL and the legacy ``insert_record`` SQL verbatim (both copied from the
``sysex-db`` branch the local implementation lived on), builds the file
with plain :mod:`sqlite3`, and derives the digests with the same
name-plus-effect-block mask the legacy store used -- derived from
:mod:`x5.messages` and :mod:`x5.effects`, never re-typed. The golden tests
prove that derivation equals the codec's, so the fixture's digests are the
ones a real v1 library carries.

The pin is what keeps this tool honest after the cutover: it imports no
store at all, so the file it writes cannot silently become the shared
schema. A post-write assertion still checks the produced file really is
the legacy shape (no ``extra_digest`` column, ``user_version`` 1) and
fails loudly rather than handing back a modern file under a legacy name.

Two runs must agree byte for byte, which is why every input is fixed here:

* the records are deterministic byte patterns, not random ones;
* the names are invented (never a Korg program, combination or drum name),
  and both spellings the legacy store treated differently are present -- a
  centred name whose leading spaces :func:`x5.messages.decode_name` keeps,
  and a supplied name whose trailing spaces the legacy ``insert_record``
  stored verbatim, as the shared library's own insert path does not;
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
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from x5 import dumps, effects, messages  # noqa: E402

__all__ = [
    "FIXTURE_PATH",
    "build",
    "fixture_sha256",
    "main",
]

#: Where the committed fixture lives. ``--out`` can point anywhere else, which
#: is how the determinism check runs the generator twice without touching it.
FIXTURE_PATH = REPO_ROOT / "tests" / "fixtures" / "legacy_v1_library.db"

#: The legacy v1 schema, pinned verbatim from ``x5/syxdb.py`` on the
#: ``sysex-db`` branch (the local implementation this fixture must look like).
#: Pinning it here is the point of the tool after the cutover: importing the
#: project's store would write the shared schema instead, and the migration
#: test would lose the very shape it exists to prove.
_LEGACY_SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    id           INTEGER PRIMARY KEY,
    kind         TEXT    NOT NULL DEFAULT 'program',   -- program | combination
    record       BLOB    NOT NULL,
    name         TEXT    NOT NULL DEFAULT '',
    name_key     TEXT    NOT NULL DEFAULT '',   -- lower(name)
    sound_digest TEXT    NOT NULL DEFAULT '',
    full_digest  TEXT    NOT NULL DEFAULT '',
    source_kind  TEXT    NOT NULL DEFAULT '',   -- syx | sqs | device
    source_path  TEXT    NOT NULL DEFAULT '',
    source_slot  INTEGER,                       -- slot in the source, if any
    source_label TEXT    NOT NULL DEFAULT '',   -- bank label / 'device A'
    imported_at  REAL    NOT NULL DEFAULT 0,
    favourite    INTEGER NOT NULL DEFAULT 0,
    rating       INTEGER NOT NULL DEFAULT 0,    -- 0..5
    tags         TEXT    NOT NULL DEFAULT '',
    note         TEXT    NOT NULL DEFAULT '',
    active       INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS records_kind_sound ON records (kind, sound_digest);
CREATE INDEX IF NOT EXISTS records_name_key   ON records (kind, name_key);
CREATE INDEX IF NOT EXISTS records_rating     ON records (rating DESC);
CREATE INDEX IF NOT EXISTS records_active     ON records (active);
"""

#: The legacy ``insert_record`` statement, pinned verbatim with it. The
#: column list is the legacy one -- no ``extra_digest``, which the shared
#: schema adds and the migration then supplies empty.
_LEGACY_INSERT = (
    "INSERT INTO records "
    "(kind, record, name, name_key, sound_digest, full_digest, "
    " source_kind, source_path, source_slot, source_label, "
    " imported_at, favourite, rating, tags, note) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)

#: The frozen ``imported_at`` origin and the step between rows. A fixed step
#: rather than one value keeps the "added" order -- and the survivor order it
#: feeds -- real, while staying identical on every run.
FIRST_IMPORTED_AT = 1_750_000_000.0
IMPORT_STEP_SECONDS = 60.0

#: The byte pattern's multiplier. Any odd, size-independent step gives the
#: records distinct content; 31 is used so consecutive bytes differ visibly.
_PATTERN_STEP = 31

#: The two record kinds, spelled as the legacy store spelled them. Kept as
#: literals-with-provenance rather than imported from the store binding,
#: which this tool must not open.
PROGRAM = "program"
COMBINATION = "combination"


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
    size = dumps.PROGRAM_RECORD if kind == PROGRAM else dumps.COMBINATION_RECORD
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
_CENTRED_PROGRAM = _record(PROGRAM, 0x11, "  CINDER  ")
_TRAILING_PROGRAM = _record(PROGRAM, 0x2B, "TIDEWARD")
_DUSK_COMBINATION = _record(COMBINATION, 0x51, "DUSK ARCH")
_PALE_COMBINATION = _record(COMBINATION, 0x63, "PALE HUSH")

_ROWS: tuple[_Row, ...] = (
    _Row(
        kind=PROGRAM,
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
        kind=PROGRAM,
        record=_TRAILING_PROGRAM,
        source_kind="sqs",
        source_path="invented/legacy-set.sqs",
        source_slot=17,
        source_label="bank A",
        name="TIDEWARD  ",
    ),
    _Row(
        kind=PROGRAM,
        record=_relabel(_CENTRED_PROGRAM, "CINDER"),
        source_kind="syx",
        source_path="invented/legacy-programs.syx",
        source_slot=3,
        source_label="bank A",
    ),
    _Row(
        kind=COMBINATION,
        record=_DUSK_COMBINATION,
        source_kind="device",
        source_path="",
        source_slot=42,
        source_label="device C",
        favourite=True,
        rating=4,
    ),
    _Row(
        kind=COMBINATION,
        record=_PALE_COMBINATION,
        source_kind="syx",
        source_path="invented/legacy-combinations.syx",
        source_slot=99,
        source_label="bank C",
    ),
    _Row(
        kind=COMBINATION,
        record=_refx(_DUSK_COMBINATION, COMBINATION),
        source_kind="device",
        source_path="",
        source_slot=43,
        source_label="device C",
        rating=2,
    ),
)


class _FrozenClock:
    """The frozen ``imported_at`` source the legacy store's clock stood in for.

    The legacy ``insert_record`` wrote ``time.time()`` into ``imported_at``;
    the tool patched the store's clock to keep two runs byte-identical. With
    the store gone the tool calls this directly, one step per row, so the
    stamped values are exactly the ones the legacy run wrote.
    """

    def __init__(self) -> None:
        self._calls = 0

    def __call__(self) -> float:
        """The next fixed timestamp, one import step after the last."""
        stamp = FIRST_IMPORTED_AT + self._calls * IMPORT_STEP_SECONDS
        self._calls += 1
        return stamp


def _masked_sound(record: bytes, kind: str) -> bytes:
    """The record with its name and effect block cleared, the legacy way.

    The two regions come from the modules that own them -- the name from
    :data:`x5.messages.NAME_LEN` and the effect block from
    :func:`x5.effects.block_offset` plus :data:`x5.effects.EFFECT_BLOCK_SIZE`
    -- the same runs :class:`x5.codec.X5Codec.sound_mask` clears. The
    golden-digest tests prove the two derivations agree, so the fixture's
    stored digests are the ones any reader of this store computes.
    """
    data = bytearray(record)
    data[: messages.NAME_LEN] = bytes(messages.NAME_LEN)
    start = effects.block_offset(kind)
    stop = start + effects.EFFECT_BLOCK_SIZE
    data[start:stop] = bytes(stop - start)
    return bytes(data)


def _sound_digest(record: bytes, kind: str) -> str:
    """SHA-256 hex over :func:`_masked_sound`, the duplicate checker's key."""
    return hashlib.sha256(_masked_sound(record, kind)).hexdigest()


def _full_digest(record: bytes) -> str:
    """SHA-256 hex over the raw record, the exact-bytes key."""
    return hashlib.sha256(record).hexdigest()


def _assert_legacy_shape(path: Path) -> None:
    """Refuse to hand back a file that is not the legacy v1 shape.

    The whole point of the pin is that this tool cannot drift into writing
    the shared schema; this assertion makes the failure loud rather than
    trusting the pin forever. A file with an ``extra_digest`` column, a
    missing one the legacy DDL writes, or a ``user_version`` other than 1
    is not what the migration test needs.
    """
    connection = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
    try:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(records)")}
        version = connection.execute("PRAGMA user_version").fetchone()[0]
    finally:
        connection.close()
    expected = {
        "id",
        "kind",
        "record",
        "name",
        "name_key",
        "sound_digest",
        "full_digest",
        "source_kind",
        "source_path",
        "source_slot",
        "source_label",
        "imported_at",
        "favourite",
        "rating",
        "tags",
        "note",
        "active",
    }
    if version != 1 or "extra_digest" in columns or not expected <= columns:
        raise RuntimeError(
            f"{path} is not a legacy v1 store (user_version {version}, "
            f"extra_digest present: {'extra_digest' in columns}); the pinned "
            "DDL and the fixture have drifted"
        )


def build(path: Path) -> int:
    """Write the fixture at ``path`` and return its row count.

    A fresh file is always built: the file and any WAL companions a previous
    run left beside it are removed first, because inserting into an existing
    library would double the rows and stop the output from being a function
    of this script alone.

    The write sequence is the legacy store's own, statement for statement:
    the WAL pragma, the pinned DDL, the version stamp, then one insert per
    row in its own committed transaction -- the legacy ``insert_record``
    committed per row, and page layout follows statement order, which is
    what makes two runs agree byte for byte.
    """
    for suffix in ("", "-wal", "-shm"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
    connection = sqlite3.connect(str(path), check_same_thread=False)
    try:
        connection.execute("PRAGMA journal_mode=WAL").fetchone()
        connection.executescript(_LEGACY_SCHEMA)
        connection.execute("PRAGMA user_version = 1")
        connection.commit()
        clock = _FrozenClock()
        for row in _ROWS:
            data = row.record
            label = (
                messages.decode_name(data[: messages.NAME_LEN])
                if row.name is None
                else row.name
            )
            connection.execute(
                _LEGACY_INSERT,
                (
                    row.kind,
                    data,
                    label,
                    label.lower(),
                    _sound_digest(data, row.kind),
                    _full_digest(data),
                    row.source_kind,
                    row.source_path,
                    row.source_slot,
                    row.source_label,
                    clock(),
                    1 if row.favourite else 0,
                    row.rating,
                    row.tags,
                    row.note,
                ),
            )
            connection.execute("SELECT last_insert_rowid() AS id").fetchone()
            # One commit per row: the legacy store's transaction() wrapped a
            # single insert, and the committed sequence is what pins the page
            # layout that makes the file reproducible.
            connection.commit()
        connection.commit()
    finally:
        connection.close()
    count = len(_ROWS)
    _assert_legacy_shape(path)
    return count


def fixture_sha256(path: Path) -> str:
    """The SHA-256 hex digest of the fixture, ignoring SQLite's writer stamp.

    SQLite writes the library version that created the file into bytes
    96-99 of every database header. Everything else is byte-identical
    between the committed fixture and a regenerated one, but that field
    moves whenever the interpreter's SQLite is upgraded -- as it does
    between a developer machine and the CI runners. Zero it before
    hashing so the comparison is about the fixture's contents, not the
    SQLite release that happened to write it.
    """
    data = path.read_bytes()
    if data[:16] != b"SQLite format 3\x00":
        raise ValueError(f"{path} is not a SQLite database")
    digest = hashlib.sha256()
    digest.update(data[:96])
    digest.update(b"\x00\x00\x00\x00")
    digest.update(data[100:])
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
