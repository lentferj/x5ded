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

"""Bulk dumps. Fixtures are built here, not captured from a machine."""

import pytest

from x5 import banks
from x5 import dumps
from x5 import messages as m


def _bulk(function, bank_id, size, names=None):
    entry = banks.bank(bank_id)
    raw = bytearray()
    for index in range(entry.count):
        record = bytearray(size)
        label = (names or {}).get(index, f"Slot{index:03d}")
        record[: m.NAME_LEN] = bytes(m.encode_name(label))
        record[m.NAME_LEN] = 0x80 | (index & 0x7F)  # exercise the packing
        raw.extend(record)
    return m.parse(m.frame(function, [0x00] + list(m.pack7(bytes(raw)))))


class TestBulkDumps:
    def test_a_program_dump_gives_a_hundred_records(self):
        dump = dumps.parse_bulk(
            _bulk(m.Function.ALL_PROGRAM_DUMP, "A", dumps.PROGRAM_RECORD)
        )
        assert dump.count == 100
        assert dump.record_size == dumps.PROGRAM_RECORD
        assert dump.bank_id == "A"

    def test_a_combination_dump_gives_a_hundred(self):
        dump = dumps.parse_bulk(
            _bulk(m.Function.ALL_COMBINATION_DUMP, "C", dumps.COMBINATION_RECORD)
        )
        assert dump.count == 100
        assert dump.record_size == dumps.COMBINATION_RECORD

    def test_names_survive_the_packing(self):
        dump = dumps.parse_bulk(
            _bulk(
                m.Function.ALL_PROGRAM_DUMP,
                "A",
                dumps.PROGRAM_RECORD,
                {0: "Woven Bell", 99: "Rusted Pad"},
            )
        )
        assert dump.name(0) == "Woven Bell"
        assert dump.name(99) == "Rusted Pad"

    def test_a_high_bit_byte_survives_too(self):
        """The records carry one on purpose: all-7-bit data would let a
        broken high-bits implementation pass."""
        dump = dumps.parse_bulk(
            _bulk(m.Function.ALL_PROGRAM_DUMP, "A", dumps.PROGRAM_RECORD)
        )
        assert dump.records[3][m.NAME_LEN] == 0x83

    def test_the_leading_byte_is_kept_not_discarded(self):
        dump = dumps.parse_bulk(
            _bulk(m.Function.ALL_PROGRAM_DUMP, "A", dumps.PROGRAM_RECORD)
        )
        assert dump.leading == 0x00

    def test_blank_names_are_omitted_not_recorded_empty(self):
        """ "Called nothing" and "not read" are different claims."""
        dump = dumps.parse_bulk(
            _bulk(m.Function.ALL_PROGRAM_DUMP, "A", dumps.PROGRAM_RECORD, {5: "   "})
        )
        assert 5 not in dump.names()
        assert 6 in dump.names()


class TestRefusals:
    def test_a_wrong_function_is_refused(self):
        with pytest.raises(m.ProtocolError, match="not a bulk dump"):
            dumps.parse_bulk(m.parse(m.frame(m.Function.GLOBAL_DUMP, [0])))

    def test_a_dump_that_does_not_divide_is_refused(self):
        """The record size was derived, not documented. A unit using a
        different one must not be sliced into plausible nonsense."""
        payload = [0x00] + list(m.pack7(bytes(100 * 164 + 5)))
        packet = m.parse(m.frame(m.Function.ALL_PROGRAM_DUMP, payload))
        with pytest.raises(m.ProtocolError, match="whole number"):
            dumps.parse_bulk(packet)

    def test_a_short_dump_is_refused(self):
        payload = [0x00] + list(m.pack7(bytes(50 * 164)))
        packet = m.parse(m.frame(m.Function.ALL_PROGRAM_DUMP, payload))
        with pytest.raises(m.ProtocolError, match="100 slots"):
            dumps.parse_bulk(packet)


class TestSingleProgramDump:
    """Function 0x40 has NO leading byte, unlike the bulk dumps."""

    def test_it_decodes_to_one_record(self):
        record = bytearray(dumps.PROGRAM_RECORD)
        record[: m.NAME_LEN] = bytes(m.encode_name("Amber Pad"))
        packet = m.parse(m.frame(m.Function.PROGRAM_DUMP, list(m.pack7(bytes(record)))))
        got = dumps.parse_program_dump(packet)
        assert len(got) == dumps.PROGRAM_RECORD
        assert dumps.program_name(got) == "Amber Pad"

    def test_a_wrong_function_is_refused(self):
        with pytest.raises(m.ProtocolError, match="not a program dump"):
            dumps.parse_program_dump(m.parse(m.frame(m.Function.ALL_PROGRAM_DUMP, [0])))

    def test_a_short_dump_is_refused(self):
        packet = m.parse(m.frame(m.Function.PROGRAM_DUMP, list(m.pack7(bytes(20)))))
        with pytest.raises(m.ProtocolError, match="fewer than"):
            dumps.parse_program_dump(packet)


def _multi(records=None, tail=None, size=None):
    """A synthetic Multi dump. Defaults to a well-formed one."""
    n = banks.MULTI_PARTS
    body = bytearray()
    for i in range(n):
        rec = bytearray(dumps.MULTI_RECORD)
        rec[dumps.MULTI_INDEX_OFFSET] = i  # every record numbers itself
        if records:
            rec = bytearray(records[i])
        body.extend(rec)
    body.extend(tail if tail is not None else bytes([2] * dumps.MULTI_TAIL))
    return m.parse(m.frame(m.Function.MULTI_DUMP, list(m.pack7(bytes(body)[:size]))))


class TestMultiDump:
    """Sixteen parts of twelve bytes, plus one tail byte per part.

    Derived from a real X5DR dump captured 2026-10-02; see
    docs/RESOLUTION_NOTES.md §10. 208 bytes unpacks to exactly sixteen
    twelves plus sixteen, and only that reading puts each part's own number
    in its last byte.
    """

    def test_it_gives_sixteen_parts(self):
        multi = dumps.parse_multi(_multi())
        assert multi.count == banks.MULTI_PARTS == 16
        assert len(multi.parts) == 16

    def test_each_record_carries_its_own_part_number(self):
        multi = dumps.parse_multi(_multi())
        assert [p[dumps.MULTI_INDEX_OFFSET] for p in multi.parts] == list(range(16))

    def test_the_tail_is_one_byte_per_part(self):
        multi = dumps.parse_multi(_multi())
        assert len(multi.tail) == dumps.MULTI_TAIL == 16

    def test_parts_are_addressed_from_one(self):
        """The unit counts parts from 1; the wire numbers them from 0."""
        multi = dumps.parse_multi(_multi())
        assert multi.record(1)[dumps.MULTI_INDEX_OFFSET] == 0
        assert multi.record(16)[dumps.MULTI_INDEX_OFFSET] == 15

    def test_a_part_outside_the_setup_is_refused(self):
        multi = dumps.parse_multi(_multi())
        for bad in (0, 17):
            with pytest.raises(LookupError):
                multi.record(bad)
            with pytest.raises(LookupError):
                multi.flag(bad)

    def test_a_wrong_function_is_refused(self):
        with pytest.raises(m.ProtocolError, match="not a multi dump"):
            dumps.parse_multi(m.parse(m.frame(m.Function.PROGRAM_DUMP, [0])))

    def test_a_dump_of_the_wrong_size_is_refused(self):
        """Arithmetic that merely divides is not a layout."""
        with pytest.raises(m.ProtocolError, match="not the 208"):
            dumps.parse_multi(_multi(size=208 - dumps.MULTI_RECORD))

    def test_records_that_do_not_number_themselves_are_refused(self):
        """The check that makes this more than an arithmetic fit.

        Thirteen-byte records also divide 208 exactly, and 13 was the obvious
        wrong answer. What gives it away is that the part numbers then fall
        where they do not ascend -- which decodes perfectly and means nothing.
        """
        body = bytearray()
        for i in range(banks.MULTI_PARTS):
            rec = bytearray(dumps.MULTI_RECORD + 1)
            rec[dumps.MULTI_INDEX_OFFSET] = i
            body.extend(rec)
        packet = m.parse(m.frame(m.Function.MULTI_DUMP, list(m.pack7(bytes(body)))))
        # 16 x 13 = 208, so this passes the size check and must fail the
        # numbering one.
        assert len(m.unpack7(packet.payload)) == 208
        with pytest.raises(m.ProtocolError, match="not 0-15"):
            dumps.parse_multi(packet)
