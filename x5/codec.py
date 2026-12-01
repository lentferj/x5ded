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

"""The codec that answers the shared library's questions about X5 records.

:mod:`vinsynlib.syxdb` owns what a duplicate is, where the rows live, how
an import treats a hit and how a fingerprint is computed. What it cannot
own is what a byte *means*: the record's width, its name and the bits that
count as sound are facts about this instrument, and they belong to the
project that reads it. This module is that answer for the X5D's program
and combination records, so the shared store can be the store without
learning the X5D's wire format.

Nothing here repeats a number another module already owns. The record
widths come from :mod:`x5.dumps`, and the name is decoded by the same
:func:`x5.messages.decode_name` the device path and the importer share, so
a correction to the packed layout is automatically the library's truth
too. That single-truth rule is why this class delegates rather than
re-deriving. The masks are the instrument's own: the name region and the
common effect block, derived from :mod:`x5.messages` and
:mod:`x5.effects` in step 2.2 -- for now they are deliberately left
unimplemented, because a mask written before its derivation is pinned
would be a second source of truth.

Two kinds exist: ``program`` (a stored program) and ``combination`` (a
stored combination). Effects, mixes and globals are not kinds here; they
are different records and become new entries in ``kinds`` only when their
readers exist, never new columns in the shared schema.
"""

from __future__ import annotations

from vinsynlib.syxdb import KindSpec, Mask, RecordCodec
from x5 import dumps
from x5 import messages as m

__all__ = ["X5Codec"]


class X5Codec(RecordCodec):
    """The X5D's record shapes, as the shared store needs them.

    The kind table is the codec's own constant, not per-instance state;
    the library reads it at codec level too.
    """

    # A class attribute on purpose: the kinds are the codec's own constant,
    # not per-instance state, and the base class declares them at codec
    # level too. Hence no ClassVar -- mypy reads the base's annotation as an
    # instance variable -- and no per-instance re-assignment either.
    kinds = {  # noqa: RUF012
        "program": KindSpec(
            name="program",
            # The constant, not a bare width: x5.dumps is the single truth
            # about the record size, and KindSpec refuses anything else.
            record_bytes=dumps.PROGRAM_RECORD,
            help="a stored program",
        ),
        "combination": KindSpec(
            name="combination",
            record_bytes=dumps.COMBINATION_RECORD,
            help="a stored combination",
        ),
    }

    def name(self, record: bytes, kind: str) -> str:
        """The instrument's own name for one record, before any cleanup.

        The decoding is :func:`x5.messages.decode_name`'s -- the same one
        the device path and the importer share -- so a record this store
        accepted always decodes here too. Nothing is stripped beyond what
        ``decode_name`` already does: it removes trailing spaces only and
        keeps a centred name's leading spaces, because the instrument
        centres a short name and that centring is how it looks on its
        display. ``kind`` is accepted for the interface; the store validates
        the kind and the width, so no validation belongs here.
        """
        return m.decode_name(record[: m.NAME_LEN])

    def sound_mask(self, kind: str) -> Mask:
        """Bits two records may differ in and still be the same sound.

        The derivation lands in step 2.2 (name region plus effect block);
        until then this deliberately refuses rather than guess a mask that
        would silently change every digest.
        """
        raise NotImplementedError("the masks are the next step")
