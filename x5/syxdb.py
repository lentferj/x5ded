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

"""A persistent library of program and combination records.

The browser reads records from files and from the unit and then forgets
them; this store keeps them. Each row is one 164-byte program or 136-byte
combination record plus the provenance that says where it came from, and
the same annotations the family favourites store carries -- a favourite
flag, a rating, tags and a note.

The schema is versioned from the first release and keyed by ``kind``. A
later kind is a new value plus, at most, nullable columns -- not a schema
rewrite. The X5's two stored kinds are here from the start, and a program
and a combination never compare as duplicates: the grouping key is
``(kind, sound_digest)``.

Names are never rewritten. The name of an inserted record is derived once
with :func:`x5.messages.decode_name`, which strips trailing spaces only, so
a centred name keeps its leading spaces. Two imported records may honestly
share a name, so :meth:`SyxLibrary.display_names` adds a ``#n`` suffix at
render time only, and the real name is what reaches the unit.

The sound fingerprint clears two regions before hashing: the first
:data:`x5.messages.NAME_LEN` bytes, which hold the name in both kinds, and
the 29-byte common effect block at :func:`x5.effects.block_offset`.
:func:`sound_digest` hashes that masked record; :func:`full_digest` hashes
the raw one, so a rename changes the latter only. :func:`fx_bytes` returns
the effect block itself, which is what separates a full duplicate from an
FX-only one.

The duplicate layer sits on those fingerprints. :meth:`SyxLibrary.find_matches`
classifies an incoming record against the active stored rows as a full
duplicate or an FX-only one and says when the names differ;
:meth:`SyxLibrary.discard` can fold a discarded row's annotations into a
survivor before deleting it; and :meth:`SyxLibrary.duplicate_groups` scans
stored content with the same tiers and the plan's best-row order.

The file lives beside ``favorites.db`` in the per-platform data directory
and is safe to use from the app's main thread and its import worker: one
connection, one lock, and every result fetched inside it.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import sqlite3
import threading
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from x5 import dumps, effects
from x5 import favorites as favs
from x5 import messages as m

__all__ = [
    "COMBINATION",
    "DB_NAME",
    "NAME_MASK_BYTES",
    "NAME_MASK_START",
    "PROGRAM",
    "SCHEMA_VERSION",
    "DuplicateGroup",
    "SyxLibrary",
    "SyxMatch",
    "SyxRecord",
    "default_path",
    "full_digest",
    "fx_bytes",
    "masked_sound",
    "sound_digest",
]

#: The library's filename, beside ``favorites.db``.
DB_NAME = "sysex-library.db"

#: The two stored record kinds. The unit has no third writable kind.
PROGRAM = "program"
COMBINATION = "combination"

#: Bumped whenever the schema changes. A newer file is refused, not guessed
#: at, because a library is user work.
SCHEMA_VERSION = 1

#: The bytes each kind occupies in a bulk dump. The validation is by kind,
#: never by whichever size happens to arrive.
_SIZES = {
    PROGRAM: dumps.PROGRAM_RECORD,
    COMBINATION: dumps.COMBINATION_RECORD,
}

#: The columns every read shares, in the order :class:`SyxRecord` takes them.
_COLUMNS = (
    "id, kind, record, name, name_key, sound_digest, full_digest, "
    "source_kind, source_path, source_slot, source_label, imported_at, "
    "favourite, rating, tags, note, active"
)

#: The plan's schema. The indexes are the queries this store actually
#: makes -- duplicate lookup, name search, rating order and active rows.
_SCHEMA = """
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

#: Listing orders: id, name, rating and when the row was imported. Every
#: secondary key makes the order total, so two runs agree.
_ORDERS = {
    "id": "id",
    "name": "name_key, id",
    "rating": "rating DESC, name_key, id",
    "added": "imported_at DESC, id DESC",
}


# --- fingerprints ------------------------------------------------------------
#
# The sound fingerprint clears two regions of the record and hashes the rest.
#
# The **name** is the first :data:`x5.messages.NAME_LEN` bytes of either kind:
# :func:`x5.dumps.program_name` reads ``record[:m.NAME_LEN]``, and the record
# layout puts the name first for programs and combinations alike. Clearing it
# makes a rename the same sound.
#
# The **effect block** is the common 29-byte block from ``docs/EFFECTS.md``
# (the manual's page 181, "11 EFFECT PARAMETER"), placed by
# :func:`x5.effects.block_offset`: 135 in a program and 11 in a combination.
# Its width is :data:`x5.effects.EFFECT_BLOCK_SIZE`. Clearing it makes two
# records that sound alike but carry different FX an FX-only duplicate rather
# than a different sound.
#
# Both regions are derived from the modules that own them. Nothing here
# repeats an offset or a size as a literal, so a corrected layout moves the
# mask with it.

#: First byte of the name field. Both kinds carry the name first, which is
#: what :func:`x5.dumps.program_name` reads.
NAME_MASK_START = 0

#: Bytes the name occupies, from :data:`x5.messages.NAME_LEN`.
NAME_MASK_BYTES = m.NAME_LEN


def masked_sound(record: bytes | Sequence[int], kind: str) -> bytes:
    """The record with its name and effect block cleared to zero.

    The two regions come from the modules that own them: the name from
    :data:`x5.messages.NAME_LEN` and the effect block from
    :func:`x5.effects.block_offset` plus :data:`x5.effects.EFFECT_BLOCK_SIZE`
    (``docs/EFFECTS.md``). The record is validated against its kind first, so
    a wrong-sized one is refused exactly as the import path refuses it.
    """
    data = bytearray(_record_bytes(record, kind))
    for start, stop in _mask_ranges(kind):
        data[start:stop] = bytes(stop - start)
    return bytes(data)


def sound_digest(record: bytes | Sequence[int], kind: str) -> str:
    """SHA-256 hex over :func:`masked_sound` for one record of ``kind``.

    Two records differing only in their name or their effect block share this
    digest; together with ``kind`` it is the duplicate checker's grouping
    key. Nothing is truncated, and a wrong-sized record is refused.
    """
    return hashlib.sha256(masked_sound(record, kind)).hexdigest()


def full_digest(record: bytes | Sequence[int]) -> str:
    """The full-content fingerprint: SHA-256 hex over the raw record."""
    return hashlib.sha256(bytes(record)).hexdigest()


def fx_bytes(record: bytes | Sequence[int], kind: str) -> bytes:
    """The 29-byte common effect block of one record of ``kind``.

    The block starts at :func:`x5.effects.block_offset` (``docs/EFFECTS.md``:
    135 in a program, 11 in a combination) and is
    :data:`x5.effects.EFFECT_BLOCK_SIZE` bytes wide. Two records with equal
    :func:`sound_digest` are a full duplicate when these bytes match and an
    FX-only one when they differ.
    """
    data = _record_bytes(record, kind)
    start = effects.block_offset(kind)
    return data[start : start + effects.EFFECT_BLOCK_SIZE]


def _mask_ranges(kind: str) -> tuple[tuple[int, int], ...]:
    """The half-open byte ranges :func:`masked_sound` clears for ``kind``."""
    start = effects.block_offset(kind)
    return (
        (NAME_MASK_START, NAME_MASK_START + NAME_MASK_BYTES),
        (start, start + effects.EFFECT_BLOCK_SIZE),
    )


# --- rows --------------------------------------------------------------------


@dataclass(frozen=True)
class SyxRecord:
    """One stored record and everything known about it."""

    id: int
    kind: str
    record: bytes
    name: str
    name_key: str
    sound_digest: str
    full_digest: str
    source_kind: str
    source_path: str
    source_slot: int | None
    source_label: str
    imported_at: float
    favourite: bool
    rating: int
    tags: str
    note: str
    active: bool


@dataclass(frozen=True)
class SyxMatch:
    """One stored row that duplicates an incoming record, and how closely.

    ``tier`` is ``"full"`` when the sound and the effect block both match and
    ``"fx-only"`` when only the sound does. ``names_differ`` is the extra
    warning the plan attaches to a full hit whose name is not the incoming
    record's; a name is never a reason to call two sounds different.
    """

    row: SyxRecord
    tier: str
    names_differ: bool


@dataclass(frozen=True)
class DuplicateGroup:
    """Rows sharing one kind and sound fingerprint, and their survivor.

    ``others`` is ordered by id. Whether each row is a full or FX-only
    duplicate of ``best`` is the duplicate layer's classification, not the
    grouping key's: this dataclass only says which rows belong together and
    which one the plan's total order names as best.
    """

    kind: str
    digest: str
    best: SyxRecord
    others: tuple[SyxRecord, ...]

    def with_tiers(self) -> tuple[tuple[SyxRecord, str], ...]:
        """Every row with its tier against ``best``, the survivor first.

        The survivor is a full duplicate of itself by definition; every other
        row is classified against it exactly as
        :meth:`SyxLibrary.find_matches` classifies an incoming record. The
        pairs keep ``others``' id order, so the ``--report`` shape is the
        same on every scan.
        """
        pairs = [(self.best, "full")]
        pairs.extend(
            (row, _tier(self.best.record, row.record, self.kind)) for row in self.others
        )
        return tuple(pairs)


class _LockedConnection:
    """A SQLite connection that one process may use from several threads."""

    def __init__(self, path: str) -> None:
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row

    def execute(
        self, sql: str, parameters: tuple[object, ...] = ()
    ) -> sqlite3.Row | None:
        with self._lock:
            return self._db.execute(sql, parameters).fetchone()

    def rows(self, sql: str, parameters: tuple[object, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._db.execute(sql, parameters).fetchall())

    def script(self, sql: str) -> None:
        with self._lock:
            self._db.executescript(sql)

    def commit(self) -> None:
        with self._lock:
            self._db.commit()

    @contextlib.contextmanager
    def transaction(self) -> Iterator[None]:
        """Run a block under the connection lock and commit it once."""
        with self._lock:
            try:
                yield
            except BaseException:
                self._db.rollback()
                raise
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()


class SyxLibrary:
    """A SQLite library of program and combination records, in its own file.

    ``path`` is injectable so tests never touch the user's real data. A
    missing parent directory is created; a newer schema is refused.
    """

    def __init__(self, path: str | None = None) -> None:
        self.path = path or default_path()
        if self.path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        self._db = _LockedConnection(self.path)
        try:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._migrate()
        except BaseException:
            self._db.close()
            raise

    def _migrate(self) -> None:
        row = self._db.execute("PRAGMA user_version")
        current = int(row[0]) if row is not None else 0
        if current > SCHEMA_VERSION:
            raise RuntimeError(
                f"{self.path} was written by a newer sysex library "
                f"(schema {current}, this build understands {SCHEMA_VERSION}). "
                f"Refusing to touch it rather than risk dropping data."
            )
        if current < 1:
            self._db.script(_SCHEMA)
        self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        self._db.commit()

    def close(self) -> None:
        try:
            self._db.commit()
        finally:
            self._db.close()

    def __enter__(self) -> SyxLibrary:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    @contextlib.contextmanager
    def transaction(self) -> Iterator[None]:
        """Run a multi-row operation under the lock, committed once."""
        with self._db.transaction():
            yield

    # --- writing ----------------------------------------------------------

    def insert_record(  # noqa: PLR0913 -- the provenance is the signature
        self,
        record: bytes | Sequence[int],
        *,
        kind: str,
        source_kind: str,
        source_path: str,
        source_slot: int | None,
        source_label: str,
        name: str | None = None,
        favourite: bool = False,
        rating: int = 0,
        tags: str = "",
        note: str = "",
    ) -> int:
        """Store one record of ``kind`` and return its new row id.

        The record is validated against its kind's size first: a 164-byte
        program or a 136-byte combination, and nothing else. The name is
        the record's own unless ``name`` says otherwise. A derived name goes
        through :func:`x5.messages.decode_name`, which strips trailing
        spaces only, so the instrument's leading centring is kept; a
        supplied name is stored as given. ``name_key`` is its lower-case
        form, which is what display groups on.

        The annotation fields default to an unmarked row. A device capture
        passes the slot's current favourite entry, so the library keeps a
        copy of the annotations the main browser already had; this is a
        one-time copy, not a link between the two stores.
        """
        if not 0 <= rating <= 5:
            raise ValueError(f"rating {rating} for a new record is outside 0-5")
        data = _record_bytes(record, kind)
        label = m.decode_name(data[: m.NAME_LEN]) if name is None else name
        with self._db.transaction():
            self._db.execute(
                "INSERT INTO records "
                "(kind, record, name, name_key, sound_digest, full_digest, "
                " source_kind, source_path, source_slot, source_label, "
                " imported_at, favourite, rating, tags, note) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    kind,
                    data,
                    label,
                    label.lower(),
                    sound_digest(data, kind),
                    full_digest(data),
                    source_kind,
                    source_path,
                    source_slot,
                    source_label,
                    time.time(),
                    1 if favourite else 0,
                    rating,
                    tags,
                    note,
                ),
            )
            row = self._db.execute("SELECT last_insert_rowid() AS id")
        if row is None:  # pragma: no cover -- the insert just ran
            raise RuntimeError("sysex library lost the row it just wrote")
        return int(row["id"])

    def discard(self, record_id: int, *, merge_into: int | None = None) -> None:
        """Delete one row, optionally folding its annotations into a survivor.

        Without ``merge_into`` this is the hard delete: the row is gone, and a
        missing id is a :class:`KeyError` as before. With a survivor id the
        survivor keeps the higher rating, is a favourite if either row was,
        and takes the discarded row's tags, note and earlier ``imported_at``
        only where it has none of its own. Tags are never concatenated: the
        survivor's list, when it has one, is the list. Merging a row into
        itself, or naming a row that is not there, is a :class:`ValueError`
        that names the id, and nothing is deleted.
        """
        if merge_into is not None and merge_into == record_id:
            raise ValueError(
                f"cannot merge record {record_id} into itself; "
                f"that would discard the row it merges into"
            )
        with self._db.transaction():
            if merge_into is None:
                self._require(record_id)
                self._db.execute("DELETE FROM records WHERE id = ?", (record_id,))
                return
            doomed = self._row_or_refuse(record_id)
            survivor = self._row_or_refuse(merge_into)
            self._db.execute(
                "UPDATE records SET rating = ?, favourite = ?, tags = ?, "
                "note = ?, imported_at = ? WHERE id = ?",
                (
                    max(survivor.rating, doomed.rating),
                    1 if survivor.favourite or doomed.favourite else 0,
                    survivor.tags or doomed.tags,
                    survivor.note or doomed.note,
                    min(survivor.imported_at, doomed.imported_at),
                    survivor.id,
                ),
            )
            self._db.execute("DELETE FROM records WHERE id = ?", (record_id,))

    # --- reading ----------------------------------------------------------

    def get(self, record_id: int) -> SyxRecord | None:
        """One row by id, or ``None`` when the library has no such row."""
        row = self._db.execute(
            # The column list is a module constant; only the id is a value.
            f"SELECT {_COLUMNS} FROM records WHERE id = ?",  # noqa: S608
            (record_id,),
        )
        return None if row is None else _record(row)

    def find_matches(self, record: bytes | Sequence[int], kind: str) -> list[SyxMatch]:
        """Active rows of ``kind`` that are the same sound as ``record``.

        The tier is ``"full"`` when the effect block matches too and
        ``"fx-only"`` when only the sound does. The incoming name is derived
        from the record the way :meth:`insert_record` derives it -- trailing
        spaces only, so the instrument's leading centring is kept -- and
        compared as stored: a row whose name differs is still a full duplicate
        when the sound and FX match, and ``names_differ`` says so. Rows of
        another kind, and rows hidden with :meth:`set_active`, are never
        matches. Matches come back by id.
        """
        data = _record_bytes(record, kind)
        name = m.decode_name(data[: m.NAME_LEN])
        rows = self._db.rows(
            # The column list is a module constant; kind and digest are values.
            f"SELECT {_COLUMNS} FROM records "  # noqa: S608
            "WHERE kind = ? AND sound_digest = ? AND active = 1 ORDER BY id",
            (kind, sound_digest(data, kind)),
        )
        matches: list[SyxMatch] = []
        for row in rows:
            stored = _record(row)
            matches.append(
                SyxMatch(
                    row=stored,
                    tier=_tier(data, stored.record, kind),
                    names_differ=name != stored.name,
                )
            )
        return matches

    def list_records(  # noqa: PLR0913 -- one keyword per filter is the API
        self,
        *,
        kind: str | None = None,
        search: str | None = None,
        favourites: bool | None = None,
        rating_equal: int | None = None,
        rating_at_least: int | None = None,
        order: str = "id",
        inactive: bool = False,
    ) -> list[SyxRecord]:
        """Rows matching every given filter, in the requested order.

        ``kind`` selects one of the two kinds; ``None`` lists both.
        ``search`` is a Python regular expression read with
        :func:`re.search` against the stored real name, not the rendered
        one, and matched case-insensitively unless the pattern says
        otherwise with an inline ``(?-i:...)``. An invalid expression is
        refused rather than treated as no filter.

        ``favourites`` is the three-way filter: ``None`` for all rows,
        ``True`` for favourites only and ``False`` for non-favourites only.
        Soft-hidden rows are ignored unless ``inactive`` asks for them.
        """
        if order not in _ORDERS:
            raise ValueError(
                f"{order!r} is not an order; use one of {', '.join(sorted(_ORDERS))}"
            )
        pattern = None
        if search is not None:
            try:
                pattern = re.compile(search, re.IGNORECASE)
            except re.error as exc:
                raise ValueError(
                    f"{search!r} is not a valid regular expression: {exc}"
                ) from exc

        where_sql, parameters = _where_clause(
            kind, favourites, rating_equal, rating_at_least, inactive
        )
        order_sql = _ORDERS[order]
        # Fixed clause names and a fixed order table; values are placeholders.
        sql = (
            f"SELECT {_COLUMNS} FROM records WHERE {where_sql} "  # noqa: S608
            f"ORDER BY {order_sql}"
        )
        rows = [_record(row) for row in self._db.rows(sql, tuple(parameters))]
        if pattern is not None:
            rows = [row for row in rows if pattern.search(row.name)]
        return rows

    def search(  # noqa: PLR0913 -- the filters mirror list_records
        self,
        pattern: str,
        *,
        kind: str | None = None,
        favourites: bool | None = None,
        rating_equal: int | None = None,
        rating_at_least: int | None = None,
        order: str = "id",
        inactive: bool = False,
    ) -> list[SyxRecord]:
        """Rows whose real name matches ``pattern``, in the requested order."""
        return self.list_records(
            kind=kind,
            search=pattern,
            favourites=favourites,
            rating_equal=rating_equal,
            rating_at_least=rating_at_least,
            order=order,
            inactive=inactive,
        )

    def count(self, *, kind: str | None = None, inactive: bool = False) -> int:
        """How many rows exist, active ones by default."""
        clauses = []
        parameters: list[object] = []
        if kind is not None:
            clauses.append("kind = ?")
            parameters.append(kind)
        if not inactive:
            clauses.append("active = 1")
        where = " AND ".join(clauses) or "1 = 1"
        row = self._db.execute(
            # The clauses come from the fixed list above, never from input.
            f"SELECT COUNT(*) AS total FROM records WHERE {where}",  # noqa: S608
            tuple(parameters),
        )
        return 0 if row is None else int(row["total"])

    def duplicate_groups(
        self, *, kind: str | None = None, inactive: bool = False
    ) -> list[DuplicateGroup]:
        """Stored rows whose sound digest is shared, one group each.

        Groups are keyed by ``(kind, sound_digest)``: a program and a
        combination never group together even if their digests collide.
        ``best`` is the highest rating, then a favourite, then the earliest
        ``imported_at``, then the lowest id. The groups come back ordered by
        kind and digest, and ``others`` by id, so two scans report the same
        list. A digest held by one row is not a duplicate and is left out.

        Soft-hidden rows are ignored unless ``inactive`` asks for them, the
        way :meth:`list_records` treats them. Deleted rows are gone either
        way.
        """
        where_sql, parameters = _where_clause(kind, None, None, None, inactive)
        sql = (
            # The column list and clauses are module constants.
            f"SELECT {_COLUMNS} FROM records WHERE {where_sql} "  # noqa: S608
            "ORDER BY id"
        )
        rows = [_record(row) for row in self._db.rows(sql, tuple(parameters))]
        members: dict[tuple[str, str], list[SyxRecord]] = {}
        for row in rows:
            members.setdefault((row.kind, row.sound_digest), []).append(row)
        groups: list[DuplicateGroup] = []
        for (group_kind, digest), group in members.items():
            if len(group) < 2:
                continue
            best = min(group, key=_survivor_key)
            others = tuple(row for row in group if row.id != best.id)
            groups.append(
                DuplicateGroup(kind=group_kind, digest=digest, best=best, others=others)
            )
        groups.sort(key=lambda group: (group.kind, group.digest))
        return groups

    # --- annotations ------------------------------------------------------

    def set_favourite(self, record_id: int, favourite: bool = True) -> None:
        """Mark one row favourite or not, leaving its rating alone."""
        self._require(record_id)
        self._db.execute(
            "UPDATE records SET favourite = ? WHERE id = ?",
            (1 if favourite else 0, record_id),
        )
        self._db.commit()

    def toggle_favourite(self, record_id: int) -> bool:
        """Flip one row's favourite flag and say what it is now."""
        with self._db.transaction():
            row = self._require(record_id)
            favourite = not bool(row["favourite"])
            self._db.execute(
                "UPDATE records SET favourite = ? WHERE id = ?",
                (1 if favourite else 0, record_id),
            )
        return favourite

    def set_rating(self, record_id: int, stars: int) -> None:
        """Rate one row from zero to five stars, favourite or not."""
        if not 0 <= stars <= 5:
            raise ValueError(f"rating {stars} for record {record_id} is outside 0-5")
        self._require(record_id)
        self._db.execute(
            "UPDATE records SET rating = ? WHERE id = ?", (stars, record_id)
        )
        self._db.commit()

    def set_tags(self, record_id: int, tags: str) -> None:
        """Replace one row's tags."""
        self._require(record_id)
        self._db.execute("UPDATE records SET tags = ? WHERE id = ?", (tags, record_id))
        self._db.commit()

    def set_note(self, record_id: int, note: str) -> None:
        """Replace one row's note."""
        self._require(record_id)
        self._db.execute("UPDATE records SET note = ? WHERE id = ?", (note, record_id))
        self._db.commit()

    def set_active(self, record_id: int, active: bool) -> None:
        """Soft-hide or show one row without deleting it."""
        self._require(record_id)
        self._db.execute(
            "UPDATE records SET active = ? WHERE id = ?",
            (1 if active else 0, record_id),
        )
        self._db.commit()

    def _row_or_refuse(self, record_id: int) -> SyxRecord:
        """One row for a merge, refused by id when it is not there."""
        stored = self.get(record_id)
        if stored is None:
            raise ValueError(f"no library record with id {record_id}")
        return stored

    def _require(self, record_id: int) -> sqlite3.Row:
        row = self._db.execute(
            "SELECT id, favourite FROM records WHERE id = ?", (record_id,)
        )
        if row is None:
            raise KeyError(f"no library record with id {record_id}")
        return row

    # --- rendering --------------------------------------------------------

    def display_names(self, rows: Sequence[SyxRecord]) -> dict[int, str]:
        """Real names, with ``#n`` only where a name occurs more than once.

        The suffix is computed for the rows shown and never stored: ``n`` is
        the row's 1-based rank by id within its ``name_key`` group. A single
        row with a repeated name elsewhere in the library therefore shows
        plainly here, which is what "among the rows shown" means.
        """
        groups: dict[str, list[SyxRecord]] = {}
        for row in rows:
            groups.setdefault(row.name_key, []).append(row)
        names: dict[int, str] = {}
        for group in groups.values():
            ordered = sorted(group, key=lambda row: row.id)
            for rank, row in enumerate(ordered, start=1):
                if len(ordered) == 1:
                    names[row.id] = row.name
                else:
                    names[row.id] = f"{row.name} #{rank}"
        return names


def _where_clause(
    kind: str | None,
    favourites: bool | None,
    rating_equal: int | None,
    rating_at_least: int | None,
    inactive: bool,
) -> tuple[str, list[object]]:
    """The shared WHERE clause and its placeholders, in a fixed order."""
    clauses: list[str] = []
    parameters: list[object] = []
    if kind is not None:
        clauses.append("kind = ?")
        parameters.append(kind)
    if not inactive:
        clauses.append("active = 1")
    if favourites is True:
        clauses.append("favourite = 1")
    elif favourites is False:
        clauses.append("favourite = 0")
    if rating_equal is not None:
        clauses.append("rating = ?")
        parameters.append(rating_equal)
    if rating_at_least is not None:
        clauses.append("rating >= ?")
        parameters.append(rating_at_least)
    return " AND ".join(clauses) or "1 = 1", parameters


def _record_bytes(record: bytes | Sequence[int], kind: str) -> bytes:
    """One record of ``kind``, exactly the kind's size, or a refusal."""
    try:
        expected = _SIZES[kind]
    except KeyError as exc:
        raise ValueError(
            f"{kind!r} is not a record kind; use one of {', '.join(sorted(_SIZES))}"
        ) from exc
    data = bytes(record)
    if len(data) != expected:
        raise ValueError(f"a {kind} record is {expected} bytes, not {len(data)}")
    return data


def _record(row: sqlite3.Row) -> SyxRecord:
    """Turn one stored row into its frozen record."""
    return SyxRecord(
        id=int(row["id"]),
        kind=str(row["kind"]),
        record=bytes(row["record"]),
        name=str(row["name"]),
        name_key=str(row["name_key"]),
        sound_digest=str(row["sound_digest"]),
        full_digest=str(row["full_digest"]),
        source_kind=str(row["source_kind"]),
        source_path=str(row["source_path"]),
        source_slot=None if row["source_slot"] is None else int(row["source_slot"]),
        source_label=str(row["source_label"]),
        imported_at=float(row["imported_at"]),
        favourite=bool(row["favourite"]),
        rating=int(row["rating"]),
        tags=str(row["tags"]),
        note=str(row["note"]),
        active=bool(row["active"]),
    )


def _survivor_key(row: SyxRecord) -> tuple[int, bool, float, int]:
    """Sort key naming a group's survivor: rating, favourite, age, id.

    Negating the rating makes the plain ``min`` pick the highest, and
    inverting the favourite flag makes it prefer the marked row. The last
    two fields are the plan's deterministic tiebreaks.
    """
    return (-row.rating, not row.favourite, row.imported_at, row.id)


def _tier(record: bytes, stored: bytes, kind: str) -> str:
    """``"full"`` when the effect blocks match, ``"fx-only"`` when not.

    Callers have already established that the two records share a sound
    digest; this compares only the effect block that digest masks.
    """
    if fx_bytes(record, kind) == fx_bytes(stored, kind):
        return "full"
    return "fx-only"


def default_path() -> str:
    """Where the library lives unless ``--db`` says otherwise."""
    return os.path.join(favs.data_dir(), DB_NAME)
