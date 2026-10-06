# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# The bulk dump record sizes were derived from System Exclusive dumps the
# machine itself produced; see the module docstring.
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

"""Reading the X5D's bulk dumps.

An All Program dump carries 100 programs of **164 bytes**; an All
Combination dump carries 100 combinations of **136 bytes**. Each record
begins with its 10-character name.

**Those sizes were derived, not read out of a manual**, and the derivation
is worth stating because it is the evidence:

* The All Program dump's packed body is 18743 bytes after the leading byte.
  Korg's packing carries seven data bytes per eight sent, so that unpacks to
  2342 whole groups plus a six-byte tail: ``2342 * 7 + 6 = 16400``.
* ``16400 / 100 = 164`` exactly, with nothing left over.
* The All Combination dump gives ``13600 / 100 = 136``, also exact.
* Decoding names at offset 0 of every record then yields English words --
  100 of 100 combination names and 94 of 100 program names are entirely
  printable ASCII, the rest containing characters a user may legitimately
  have typed.

Two independent dumps landing on exact record sizes, and those sizes
producing readable names, is not what a wrong reading does.

**What is not established**: everything inside a record past the name. The
manual to hand is a scan with no text layer, so the parameter layout has
not been read. x5ded browses and does not edit, so it does not need it --
see TODO.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

from x5 import banks
from x5 import messages as m

__all__ = [
    "PROGRAM_RECORD",
    "COMBINATION_RECORD",
    "MULTI_RECORD",
    "MULTI_TAIL",
    "BulkDump",
    "MultiDump",
    "parse_bulk",
    "parse_multi",
    "names_from_dump",
    "parse_program_dump",
    "program_name",
    "read_syx_file",
]

#: Bytes per program in an All Program dump.
PROGRAM_RECORD = 164

#: Bytes per combination in an All Combination dump.
COMBINATION_RECORD = 136

#: Bytes per part in a Multi dump. Derived from a real X5DR dump captured
#: 2026-10-02 (see docs/RESOLUTION_NOTES.md §10). The dump unpacks to 208
#: bytes, which is 16 parts of 12 plus a 16-byte tail -- and it is the
#: *arithmetic that fits* rather than the arithmetic that divides, that fixes
#: it: 208 is also 16 x 13, so 13 was the obvious wrong answer. What settles
#: it is that only the 12-byte reading puts each record's own part number in
#: its last byte, ascending 00..0F across the sixteen.
MULTI_RECORD = 12

#: Bytes following the part records: **one per part**, in order. Confirmed by
#: the only part whose byte differs also being the only part whose record
#: differs -- two signals pointing at the same part, which is not a
#: coincidence.
MULTI_TAIL = 16

#: Offset of the part number within its record. It counts the part, so it is
#: self-checking: a dump whose records do not number themselves 0..15 is not
#: being read the way this was derived, and :func:`parse_multi` refuses it.
MULTI_INDEX_OFFSET = 11

#: Which function code carries which record, and into which bank.
_LAYOUT = {
    m.Function.ALL_PROGRAM_DUMP: ("A", PROGRAM_RECORD),
    m.Function.ALL_COMBINATION_DUMP: ("C", COMBINATION_RECORD),
}


def parse_program_dump(packet: m.Packet) -> bytes:
    """The single-program dump (function ``0x40``) as its 164 raw bytes.

    **This message is where the record size stops being arithmetic.** A real
    X5DR answered it with 188 payload bytes, and 188 bytes of Korg packing
    carry exactly 164 -- the same number the All Program dump's size implies
    by division. Two unrelated messages agreeing on 164 is the confirmation.

    Note it has **no leading byte**: unlike the bulk dumps, the packing
    starts immediately. Applying :func:`x5.messages.split_bulk` here would
    eat the first data byte and shift everything after it.
    """
    if packet.function != m.Function.PROGRAM_DUMP:
        raise m.ProtocolError(f"{packet.function_name} is not a program dump")
    data = m.unpack7(packet.payload)
    if len(data) < PROGRAM_RECORD:
        raise m.ProtocolError(
            f"program dump unpacked to {len(data)} bytes, fewer than the "
            f"{PROGRAM_RECORD} a program occupies"
        )
    return data[:PROGRAM_RECORD]


def program_name(record: Sequence[int]) -> str:
    """The name at the start of a program or combination record."""
    return m.decode_name(bytes(record)[: m.NAME_LEN])


@dataclass(frozen=True)
class BulkDump:
    """One decoded bulk dump."""

    function: int
    bank_id: str
    #: The byte that precedes the packed data. Meaning unestablished; it is
    #: zero in every dump to hand, and is carried rather than discarded.
    leading: int
    record_size: int
    records: Tuple[bytes, ...]

    @property
    def count(self) -> int:
        return len(self.records)

    def name(self, index: int) -> str:
        return m.decode_name(self.records[index][: m.NAME_LEN])

    def names(self) -> Dict[int, str]:
        """``{program change: name}``, skipping records with no name.

        A record whose name is entirely blank is omitted rather than
        recorded as an empty string: "this slot is called nothing" and "this
        slot was not read" are different claims, and only the second is
        true here.
        """
        out: Dict[int, str] = {}
        for index in range(self.count):
            name = self.name(index)
            if name:
                out[index] = name
        return out


def parse_bulk(packet: m.Packet) -> BulkDump:
    """Decode an All Program or All Combination dump.

    Refuses a dump that does not divide exactly into records. That check is
    the whole safety net here: the record size was derived from these dumps
    rather than documented, so a dump from a different model or firmware
    that used another size would otherwise be sliced into plausible-looking
    nonsense, names and all.
    """
    if packet.function not in _LAYOUT:
        raise m.ProtocolError(
            f"{packet.function_name} is not a bulk dump x5ded reads; it "
            f"reads {', '.join(m.Function.name(f) for f in _LAYOUT)}"
        )
    bank_id, size = _LAYOUT[packet.function]

    leading, data = m.split_bulk(packet.payload)
    if len(data) % size:
        raise m.ProtocolError(
            f"{packet.function_name} unpacked to {len(data)} bytes, which is "
            f"not a whole number of {size}-byte records ({len(data) % size} "
            f"left over). x5ded derived that record size from dumps it had; "
            f"a unit that uses another would decode into nonsense, so this "
            f"is refused instead."
        )

    expected = banks.bank(bank_id).count
    records = tuple(
        data[index * size : (index + 1) * size] for index in range(len(data) // size)
    )
    if len(records) != expected:
        raise m.ProtocolError(
            f"{packet.function_name} holds {len(records)} records; bank "
            f"{bank_id} has {expected} slots"
        )
    return BulkDump(
        function=packet.function,
        bank_id=bank_id,
        leading=leading,
        record_size=size,
        records=records,
    )


@dataclass(frozen=True)
class MultiDump:
    """One decoded Multi dump: sixteen part records and a per-part tail.

    **What the columns mean is not known** and this class does not pretend
    otherwise. It exposes the records as bytes because that much is verified:
    the size divides exactly, and every record numbers itself. The interior --
    what patch each part holds, what the flags are -- is the part the Owner's
    Manual would answer and it is still a scan nobody can read.

    Observed on the unit captured, for reference and not as an identification:
    fifteen of the sixteen records were byte-identical apart from their own
    number, and the sixteenth differed in three columns as well as carrying a
    different tail byte.
    """

    parts: Tuple[bytes, ...]
    tail: bytes

    @property
    def count(self) -> int:
        return len(self.parts)

    def record(self, number: int) -> bytes:
        """Part ``number``'s record, counting parts from 1 as the unit does."""
        if not 1 <= number <= len(self.parts):
            raise LookupError(
                f"a multi setup has {len(self.parts)} parts, not {number}"
            )
        return self.parts[number - 1]

    def flag(self, number: int) -> int:
        """The one tail byte belonging to part ``number``."""
        if not 1 <= number <= len(self.tail):
            raise LookupError(f"a multi setup has {len(self.tail)} parts, not {number}")
        return self.tail[number - 1]


def parse_multi(packet: m.Packet) -> MultiDump:
    """Decode a Multi dump into its part records.

    Like :func:`parse_bulk`, this refuses anything that does not fit exactly,
    and for the same reason: the layout was derived from one captured dump,
    so a reading that merely *decodes* is not evidence that it is right. Two
    independent checks are applied -- the size must divide, and every record
    must carry its own part number, ascending. The second is what makes this
    more than an arithmetic fit; see :data:`MULTI_RECORD`.

    **This message has no leading byte**, unlike the bulk dumps. The packed
    payload is 238 bytes, which unpacks to 208 and no further; taking a byte
    for a leading one would leave 207, which is not sixteen twelves plus
    sixteen.
    """
    if packet.function != m.Function.MULTI_DUMP:
        raise m.ProtocolError(f"{packet.function_name} is not a multi dump")
    data = m.unpack7(packet.payload)
    expected = banks.MULTI_PARTS * MULTI_RECORD + MULTI_TAIL
    if len(data) != expected:
        raise m.ProtocolError(
            f"multi dump unpacked to {len(data)} bytes, not the {expected} "
            f"that {banks.MULTI_PARTS} parts of {MULTI_RECORD} bytes plus "
            f"{MULTI_TAIL} would make. x5ded derived that layout from one "
            f"dump; a unit using another would be sliced into plausible "
            f"nonsense, so this is refused."
        )
    parts = tuple(
        data[n * MULTI_RECORD : (n + 1) * MULTI_RECORD]
        for n in range(banks.MULTI_PARTS)
    )
    numbered = [part[MULTI_INDEX_OFFSET] for part in parts]
    if numbered != list(range(banks.MULTI_PARTS)):
        raise m.ProtocolError(
            f"multi dump records number themselves {numbered}, not "
            f"0-{banks.MULTI_PARTS - 1}. This is what a wrong record size "
            f"looks like rather than an error: the bytes decode, they are "
            f"just not arranged as the unit arranges them."
        )
    return MultiDump(parts=parts, tail=data[banks.MULTI_PARTS * MULTI_RECORD :])


def names_from_dump(packet: m.Packet) -> Tuple[str, Dict[int, str]]:
    dump = parse_bulk(packet)
    return dump.bank_id, dump.names()


def read_syx_file(path: str) -> List[m.Packet]:
    """Every X5 message in a ``.syx`` file, in order.

    Foreign messages are skipped rather than raising: a ``.syx`` somebody
    assembled by hand may carry other devices' data, and that is their
    business.
    """
    with open(path, "rb") as handle:
        raw = handle.read()
    out: List[m.Packet] = []
    cursor = 0
    while True:
        start = raw.find(b"\xf0", cursor)
        if start < 0:
            break
        end = raw.find(b"\xf7", start)
        if end < 0:
            break
        packet = m.parse(raw[start : end + 1])
        if packet is not None:
            out.append(packet)
        cursor = end + 1
    return out
