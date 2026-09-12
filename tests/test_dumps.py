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
        record[:m.NAME_LEN] = bytes(m.encode_name(label))
        record[m.NAME_LEN] = 0x80 | (index & 0x7F)   # exercise the packing
        raw.extend(record)
    return m.parse(m.frame(function, [0x00] + list(m.pack7(bytes(raw)))))


class TestBulkDumps:
    def test_a_program_dump_gives_a_hundred_records(self):
        dump = dumps.parse_bulk(
            _bulk(m.Function.ALL_PROGRAM_DUMP, "A", dumps.PROGRAM_RECORD))
        assert dump.count == 100
        assert dump.record_size == dumps.PROGRAM_RECORD
        assert dump.bank_id == "A"

    def test_a_combination_dump_gives_a_hundred(self):
        dump = dumps.parse_bulk(
            _bulk(m.Function.ALL_COMBINATION_DUMP, "C",
                  dumps.COMBINATION_RECORD))
        assert dump.count == 100
        assert dump.record_size == dumps.COMBINATION_RECORD

    def test_names_survive_the_packing(self):
        dump = dumps.parse_bulk(
            _bulk(m.Function.ALL_PROGRAM_DUMP, "A", dumps.PROGRAM_RECORD,
                  {0: "Woven Bell", 99: "Rusted Pad"}))
        assert dump.name(0) == "Woven Bell"
        assert dump.name(99) == "Rusted Pad"

    def test_a_high_bit_byte_survives_too(self):
        """The records carry one on purpose: all-7-bit data would let a
        broken high-bits implementation pass."""
        dump = dumps.parse_bulk(
            _bulk(m.Function.ALL_PROGRAM_DUMP, "A", dumps.PROGRAM_RECORD))
        assert dump.records[3][m.NAME_LEN] == 0x83

    def test_the_leading_byte_is_kept_not_discarded(self):
        dump = dumps.parse_bulk(
            _bulk(m.Function.ALL_PROGRAM_DUMP, "A", dumps.PROGRAM_RECORD))
        assert dump.leading == 0x00

    def test_blank_names_are_omitted_not_recorded_empty(self):
        """"Called nothing" and "not read" are different claims."""
        dump = dumps.parse_bulk(
            _bulk(m.Function.ALL_PROGRAM_DUMP, "A", dumps.PROGRAM_RECORD,
                  {5: "   "}))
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
        record[:m.NAME_LEN] = bytes(m.encode_name("Amber Pad"))
        packet = m.parse(m.frame(m.Function.PROGRAM_DUMP,
                                 list(m.pack7(bytes(record)))))
        got = dumps.parse_program_dump(packet)
        assert len(got) == dumps.PROGRAM_RECORD
        assert dumps.program_name(got) == "Amber Pad"

    def test_a_wrong_function_is_refused(self):
        with pytest.raises(m.ProtocolError, match="not a program dump"):
            dumps.parse_program_dump(
                m.parse(m.frame(m.Function.ALL_PROGRAM_DUMP, [0])))

    def test_a_short_dump_is_refused(self):
        packet = m.parse(m.frame(m.Function.PROGRAM_DUMP,
                                 list(m.pack7(bytes(20)))))
        with pytest.raises(m.ProtocolError, match="fewer than"):
            dumps.parse_program_dump(packet)
