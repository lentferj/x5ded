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

"""Golden digests frozen in the pre-cutover fixture store.

``tests/fixtures/legacy_v1_library.db`` was written by the legacy
:mod:`x5.syxdb` store on the ``sysex-db`` branch, before the cutover. The
``sound_digest`` and ``full_digest`` values it carries are therefore the
legacy implementation's actual output, and they are the contract the new
:class:`x5.codec.X5Codec` has to keep honouring: a rename or an FX-only
change never moves the sound digest, and the full digest still sees every
byte.

The golden lives in the store rather than as hex literals transcribed into
this module for two reasons. It is the legacy implementation's output, not a
copy of it, so a transcription slip cannot hide a mask change; and a binary
SQLite file is not a source file, so the repository's secret scanner does
not read a SHA-256 hex string as a credential. The fixture stays after the
legacy module is deleted; it is the only pre-cutover artifact the codec
tests read.

No real data directory, hardware or MIDI is touched.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from vinsynlib.syxdb import extra_digest, full_digest, sound_digest
from x5 import effects
from x5.codec import X5Codec

#: The legacy store written before the cutover. Read-only here: a test that
#: mutated it would destroy the goldens the next run compares against.
_FIXTURE = Path(__file__).parent / "fixtures" / "legacy_v1_library.db"

#: The columns the golden check reads. The store's own schema, not a copy.
_COLUMNS = "id, kind, record, name, sound_digest, full_digest"


def _rows() -> list[tuple[int, str, bytes, str, str, str]]:
    """Every row of the fixture, in id order, with its stored digests."""
    connection = sqlite3.connect(f"file:{_FIXTURE}?mode=ro&immutable=1", uri=True)
    try:
        return [
            (row[0], row[1], bytes(row[2]), row[3], row[4], row[5])
            for row in connection.execute(
                f"SELECT {_COLUMNS} FROM records ORDER BY id"  # noqa: S608
            )
        ]
    finally:
        connection.close()


_ROWS = _rows()


def test_the_fixture_still_holds_both_kinds() -> None:
    """A fixture that lost a kind would make half the parity vacuous."""
    assert _ROWS, "the pre-cutover fixture is missing or empty"
    assert {row[1] for row in _ROWS} == {"program", "combination"}
    assert all(len(row[2]) in (164, 136) for row in _ROWS)


@pytest.mark.parametrize("record_id, kind, record, _name, sound, full", _ROWS)
def test_sound_digest_reproduces_the_legacy_store(
    record_id: int, kind: str, record: bytes, _name: str, sound: str, full: str
) -> None:
    """The codec's sound key is the one the legacy store wrote."""
    assert sound_digest(record, kind, X5Codec()) == sound, (
        f"row {record_id} ({kind}) no longer reproduces the legacy sound digest"
    )


@pytest.mark.parametrize("record_id, kind, record, _name, sound, full", _ROWS)
def test_full_digest_reproduces_the_legacy_store(
    record_id: int, kind: str, record: bytes, _name: str, sound: str, full: str
) -> None:
    """The raw key still sees every byte the legacy store hashed."""
    assert full_digest(record) == full, (
        f"row {record_id} ({kind}) no longer reproduces the legacy full digest"
    )


@pytest.mark.parametrize("record_id, kind, record, _name, sound, full", _ROWS)
def test_fx_bytes_is_the_block_the_mask_clears(
    record_id: int, kind: str, record: bytes, _name: str, sound: str, full: str
) -> None:
    """The FX payload is the block at the documented offset, not a guess."""
    offset = effects.block_offset(kind)
    expected = record[offset : offset + effects.EFFECT_BLOCK_SIZE]
    assert X5Codec().fx_bytes(record, kind) == expected
    assert len(expected) == effects.EFFECT_BLOCK_SIZE


@pytest.mark.parametrize("record_id, kind, record, _name, sound, full", _ROWS)
def test_a_remap_key_is_honestly_empty(
    record_id: int, kind: str, record: bytes, _name: str, sound: str, full: str
) -> None:
    """x5ded has no remap tier, so the looser key is empty, not a copy."""
    assert extra_digest(record, kind, X5Codec()) == ""


def test_the_fixture_names_keep_their_centring() -> None:
    """The mask is the name's first ten bytes; a centred name is still real."""
    assert any(row[3].startswith(" ") for row in _ROWS)
