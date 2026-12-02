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

"""x5ded keeps the contract the other eight projects in the family keep.

Every check below is the same one, run against this program rather than
written out again here. The reasons are in docs/UX-SPEC.md section 5 and in
the library: what drifted was never a bug anyone chose, it was a copy that
nobody had a second copy to compare against.
"""

from vinsynlib import conformance
from vinsynlib.config import config_help
from x5.terms import TERMS
from x5ded.app import KEY_HINTS, X5dedApp, build_parser

# The library re-export is the app-facing module for the shared screen name;
# the app and the TUI tests build through `x5ded.syxdbui.build_library_screen`,
# but the screen class itself is re-exported here for the same reason the app
# exposes it.
from x5ded.library import LibraryScreen


def test_flags_match_the_family() -> None:
    # A tuple rather than a set: check_flags takes a Sequence, and mypy is
    # right that a set is not one. --scan IS required here, unlike the other
    # three browsers: an X5 is often on a USB port that re-enumeration
    # renumbers, so re-probing every port is a real remedy.
    #
    # --config is checked separately below. The family's spec still spells
    # the old relative default (./config.toml); this tool binds the per-tool
    # platform path (delta item 3), so the family's literal is the one thing
    # that must differ. Everything else about the flag is still checked.
    assert not conformance.check_flags(
        build_parser(),
        required=(
            "port",
            "scan",
            "recv-port",
            "demo",
            "device-channel",
            "catalog",
            "favorites",
            "allow-write",
        ),
    )


def test_the_config_flag_names_this_tools_own_cache() -> None:
    """The one deliberate difference from the family's flag text."""
    parser = build_parser()
    action = next(a for a in parser._actions if a.dest == "config")
    assert action.help == config_help("x5ded")
    assert "--config" in action.option_strings


def test_keys_match_the_family() -> None:
    # select=False, and the reason is in x5ded/app.py: a focused DataTable
    # consumes Enter for its own row selection, so it arrives as RowSelected
    # and calls action_select from there. The key works and the legend
    # promises it; what it cannot be is a BINDINGS entry, because binding it
    # would mean the App taking Enter from the table and every other table key
    # with it. Checked from the other side below.
    assert not conformance.check_bindings(
        X5dedApp, favourites=True, channel=True, select=False
    )


def test_the_legend_matches_the_family() -> None:
    # select=True here even though the binding check above says False: the
    # legend is a promise about which keys work, and this one does. The one
    # extra is the scan key: reading every dumpable bank is a whole-device
    # action, so it belongs in the legend beside `r`.
    assert not conformance.check_legend(
        KEY_HINTS,
        extras=(
            "* rating",
            "V rating filter",
            "S scan",
            "E rename",
            "P parameters",
            "C combination",
            "M unit mode",
            "m multi",
            "x fx",
            "z undo",
            "Z undo all",
            "w write gate",
            "b backup",
            "e export",
            "B full backup",
            "I import",
            "L library",
            "R restore full",
            "N init bank",
        ),
    )


def test_the_legend_caps_where_x5ded_needs_it() -> None:
    """The family caps the legend; x5ded chooses five lines, deliberately.

    The default of two is right for the canonical list, but x5ded's is
    longer: at 98 columns it needs four, and a two-line cap would hide the
    later keys -- scan, write gate, backup, help and quit -- behind the
    pointer.
    """
    from vinsynlib.keys import LEGEND_SEPARATOR, wrap_blocks
    from vinsynlib.ui.hints import KeyHints

    assert KeyHints.MAX_LINES == 5
    lines = wrap_blocks(KEY_HINTS, 98, LEGEND_SEPARATOR).split("\n")
    assert len(lines) <= 5
    shown = "\n".join(lines[:5])
    for needle in ("S scan", "w write gate", "b backup", "? help", "q quit"):
        assert needle in shown, needle


def test_the_vocabulary_is_declared() -> None:
    assert not conformance.check_terms(TERMS)


def test_the_library_screen_keeps_the_family_keys() -> None:
    """The shared library browser binds the family's library keys.

    The screen is the library's, constructed for this app by
    :func:`x5ded.syxdbui.build_library_screen`; the contract it keeps is the
    library's, so the check runs against the re-exported class rather than a
    test-only copy of its bindings.
    """
    # `q` and `escape` close the modal; the library deliberately leaves them
    # outside `LIBRARY_KEYS` because either spelling is allowed, so this check
    # does not weaken by omitting them.
    assert not conformance.check_library_screen(LibraryScreen)
