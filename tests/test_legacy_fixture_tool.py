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

"""The legacy-fixture tool keeps producing the committed v1 file.

``tools/dump_legacy_v1_fixture.py`` pins the legacy v1 DDL and insert path
because ``x5/syxdb.py`` is the shared store now and can no longer write the
shape the adopter-v1 migration is proven against. These tests hold that pin
in place: the tool's output is byte-identical to the committed fixture, it
really is the legacy shape, and two runs agree with each other.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from tools.dump_legacy_v1_fixture import FIXTURE_PATH, build, fixture_sha256


def test_the_tool_reproduces_the_committed_fixture(tmp_path: Path) -> None:
    """A regenerated fixture is byte-identical to the committed one.

    The committed file was written by the retiring local implementation; the
    pinned DDL and insert SQL must keep producing exactly those bytes, or the
    "pre-cutover v1" fixture quietly stops being what the migration test
    reads.
    """
    output = tmp_path / "legacy_v1_library.db"
    build(output)
    assert fixture_sha256(output) == fixture_sha256(FIXTURE_PATH)


def test_two_runs_agree_byte_for_byte(tmp_path: Path) -> None:
    """Determinism is the tool's contract: same inputs, same file."""
    first = tmp_path / "first.db"
    second = tmp_path / "second.db"
    build(first)
    build(second)
    assert fixture_sha256(first) == fixture_sha256(second)


def test_the_output_is_the_legacy_v1_shape(tmp_path: Path) -> None:
    """The fixture carries the legacy columns and no ``extra_digest``.

    The adopter-v1 migration adds ``extra_digest`` empty and stamps the
    shared version; the fixture it is proven against must not have the
    column already, or the proof is vacuous.
    """
    output = tmp_path / "legacy_v1_library.db"
    build(output)
    connection = sqlite3.connect(f"file:{output}?mode=ro&immutable=1", uri=True)
    try:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(records)")}
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        kinds = {
            row[0] for row in connection.execute("SELECT DISTINCT kind FROM records")
        }
        rows = connection.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    finally:
        connection.close()
    assert version == 1
    assert "extra_digest" not in columns
    assert kinds == {"program", "combination"}
    assert rows == 6
