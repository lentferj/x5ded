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

"""General MIDI name table for Bank G."""

import pytest

from x5 import gm


def test_melodic_count():
    assert len(gm.MELODIC_NAMES) == 128


def test_kit_count():
    assert len(gm.KIT_NAMES) == 8


def test_melodic_spot_checks():
    assert gm.MELODIC_NAMES[0] == "Acoustic Grand Piano"
    assert gm.MELODIC_NAMES[127] == "Gunshot"
    assert gm.MELODIC_NAMES[64] == "Soprano Sax"
    assert gm.melodic_name(0) == "Acoustic Grand Piano"
    assert gm.melodic_name(127) == "Gunshot"
    assert gm.melodic_name(64) == "Soprano Sax"


def test_kit_spot_checks():
    assert gm.KIT_NAMES[0] == "GM Kit"
    assert gm.KIT_NAMES[7] == "Orch Kit"
    assert gm.kit_name(128) == "GM Kit"
    assert gm.kit_name(135) == "Orch Kit"


def test_name_g():
    assert gm.name("G", 0) == "Acoustic Grand Piano"
    assert gm.name("G", 127) == "Gunshot"
    assert gm.name("G", 128) == "GM Kit"
    assert gm.name("G", 135) == "Orch Kit"


def test_name_other_bank_is_none():
    assert gm.name("A", 0) is None


def test_out_of_range_raises():
    with pytest.raises(ValueError):
        gm.melodic_name(-1)
    with pytest.raises(ValueError):
        gm.melodic_name(128)
    with pytest.raises(ValueError):
        gm.kit_name(127)
    with pytest.raises(ValueError):
        gm.kit_name(136)


def test_name_out_of_range_is_none():
    assert gm.name("G", -1) is None
    assert gm.name("G", 136) is None
    assert gm.name("G", 200) is None
