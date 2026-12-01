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

"""The codec's name decoding, against the instrument's own rule.

The X5D centres a short name with leading spaces and pads it with trailing
spaces, and :func:`x5.messages.decode_name` is the only place that rule
lives: it strips trailing spaces only, so a centred name keeps its leading
ones. The codec delegates to it byte for byte, so a correction to the
packed layout is automatically the library's truth too. These tests pin
that delegation for both kinds -- program and combination -- and check the
cases the legacy store derived names from: a plain name, a centred one, a
trailing-space one, a non-printable byte, and a table of invented names.

No real data directory, hardware or MIDI is touched.
"""

from __future__ import annotations

import pytest

from x5 import dumps
from x5 import messages as m
from x5.codec import X5Codec


def _record(width: int, name_bytes: bytes) -> bytes:
    """A record of ``width`` bytes whose first ``len(name_bytes)`` are the
    name, the rest zero -- a shape the store would accept."""
    return name_bytes.ljust(width, b"\x00")


@pytest.fixture
def codec() -> X5Codec:
    return X5Codec()


class TestPlainName:
    """A plain invented name decodes unchanged for both kinds."""

    @pytest.mark.parametrize("kind", ["program", "combination"])
    def test_plain_name(self, codec, kind):
        width = dumps.PROGRAM_RECORD if kind == "program" else dumps.COMBINATION_RECORD
        name = b"ZEBRA     "  # trailing spaces, as the unit pads
        record = _record(width, name)
        assert codec.name(record, kind) == "ZEBRA"


class TestCentredName:
    """Leading spaces survive: the instrument centres short names."""

    @pytest.mark.parametrize("kind", ["program", "combination"])
    def test_leading_spaces_survive(self, codec, kind):
        width = dumps.PROGRAM_RECORD if kind == "program" else dumps.COMBINATION_RECORD
        name = b"  OX      "  # centred: leading spaces stay, trailing go
        record = _record(width, name)
        assert codec.name(record, kind) == "  OX"


class TestTrailingSpaces:
    """Trailing spaces are removed."""

    @pytest.mark.parametrize("kind", ["program", "combination"])
    def test_trailing_spaces_removed(self, codec, kind):
        width = dumps.PROGRAM_RECORD if kind == "program" else dumps.COMBINATION_RECORD
        name = b"FOX       "  # trailing spaces only
        record = _record(width, name)
        assert codec.name(record, kind) == "FOX"


class TestNonPrintable:
    """A non-printable byte inside the name maps to a space."""

    @pytest.mark.parametrize("kind", ["program", "combination"])
    def test_non_printable_maps_to_space(self, codec, kind):
        width = dumps.PROGRAM_RECORD if kind == "program" else dumps.COMBINATION_RECORD
        name = b"AB\x01CD    "  # \x01 is not printable -> space
        record = _record(width, name)
        assert codec.name(record, kind) == "AB CD"


class TestDelegation:
    """The codec's name equals decode_name on the same bytes, for a table
    of invented names, for both kinds."""

    @pytest.mark.parametrize(
        "name_bytes",
        [
            b"ALPHA     ",
            b"  BETA    ",
            b"GAMMA\x02  ",
            b"DELTA     ",
            b"  EPSILON ",
            b"ZETA      ",
        ],
    )
    @pytest.mark.parametrize("kind", ["program", "combination"])
    def test_equals_decode_name(self, codec, kind, name_bytes):
        width = dumps.PROGRAM_RECORD if kind == "program" else dumps.COMBINATION_RECORD
        record = _record(width, name_bytes.ljust(m.NAME_LEN, b" "))
        expected = m.decode_name(record[: m.NAME_LEN])
        assert codec.name(record, kind) == expected
        # And the leading centring survives when present.
        expected2 = m.decode_name(name_bytes.ljust(m.NAME_LEN, b" "))
        assert codec.name(record, kind) == expected2


class TestSoundMaskUnimplemented:
    """sound_mask is deliberately unimplemented in this step."""

    @pytest.mark.parametrize("kind", ["program", "combination"])
    def test_raises_not_implemented(self, codec, kind):
        with pytest.raises(NotImplementedError, match="the masks are the next step"):
            codec.sound_mask(kind)
