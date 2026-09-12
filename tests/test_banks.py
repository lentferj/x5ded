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

"""The bank table, and the two numbers that are not each other."""

import pytest

from x5 import banks


class TestTable:
    def test_the_three_banks(self):
        assert banks.bank_ids() == ["A", "G", "C"]

    def test_their_sizes(self):
        assert banks.bank("A").count == 100
        assert banks.bank("G").count == 136
        assert banks.bank("C").count == 100

    def test_only_a_and_c_are_writable(self):
        assert banks.bank("A").writable
        assert banks.bank("C").writable
        assert not banks.bank("G").writable

    def test_slots_are_complete(self):
        for bank_id in banks.bank_ids():
            assert len(banks.slots(bank_id)) == banks.bank(bank_id).count


class TestTheTwoNumbers:
    """Bank G is numbered from 1; a program change counts from 0.

    They are equal for Bank A and the combinations, which is why conflating
    them survives casual testing and has to be tested for directly.
    """

    def test_bank_a_they_coincide(self):
        entry = banks.slot("A", 7)
        assert entry.number == 7 and entry.program_change == 7

    def test_bank_g_they_do_not(self):
        entry = banks.slot("G", 0)
        assert entry.program_change == 0
        assert entry.number == 1
        assert entry.display == "G001"

    def test_the_last_gm_program(self):
        entry = banks.slot("G", 135)
        assert entry.number == 136 and entry.program_change == 135

    def test_by_number_takes_the_displayed_number(self):
        assert banks.by_number("G", 1).program_change == 0
        assert banks.by_number("G", 136).program_change == 135

    def test_by_number_and_slot_disagree_on_bank_g(self):
        """The whole reason both functions exist."""
        assert banks.by_number("G", 10) != banks.slot("G", 10)
        assert banks.by_number("A", 10) == banks.slot("A", 10)

    def test_a_number_outside_the_display_range_is_refused(self):
        with pytest.raises(LookupError, match="1-136"):
            banks.by_number("G", 0)


class TestDisplay:
    def test_bank_a_is_two_digits(self):
        assert banks.slot("A", 7).display == "A07"

    def test_bank_g_is_three(self):
        assert banks.slot("G", 6).display == "G007"

    def test_combinations_use_c(self):
        assert banks.slot("C", 12).display == "C12"


class TestErrors:
    def test_an_unknown_bank_lists_the_real_ones(self):
        with pytest.raises(LookupError, match="A, G, C"):
            banks.bank("Z")

    def test_a_program_change_past_the_bank_is_refused(self):
        with pytest.raises(LookupError, match="0-99"):
            banks.slot("A", 100)

    def test_lookup_returns_none_rather_than_raising(self):
        assert banks.lookup("A", 999) is None
