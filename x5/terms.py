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

"""What the X5D calls things, declared once.

**The instrument's word is the instrument's.** The X5D's display says
PROGRAM for one stored sound and calls the area a BANK, so those are the
words every string a user reads uses here -- the list view, the pane
headings, the help, the README.

**x5ded used to say "slot" in its list view and "program" on the wire.**
Both were in the same program, in the same session, and both were correct
about different things: a program change is the wire's word, and "slot" was
a local invention with no manufacturer behind it. It is now "program"
everywhere a user reads, and "program change" stays where the code builds a
wire message -- :mod:`x5.banks` and :mod:`x5.messages`. The wire's word is
the instrument's and it belongs in the wire.

**The X5's banks are reached by Bank Select.** Bank A, Bank G melodic, and
the Bank G drum presets are selected with CC#0/CC#32 as specified in the
Owner's Manual; ``bank`` is the container chosen by those explicit messages
rather than implicitly.
"""

from __future__ import annotations

from vinsynlib.terms import Terminology, register

__all__ = ["TERMS"]

TERMS = Terminology(
    app_name="x5ded",
    sound="program",
    container="bank",
    device="Korg X5D/X5DR",
    own={
        # An X5's card banks have a kind: ROM or RAM. Both hold programs;
        # only one of them can be written.
        "kind": "kind",
        # Names read off the unit and cached, kept distinct from the
        # printed catalog's.
        "live names": "live names",
    },
)

#: Registered at import so the family's registry knows what this tool calls
#: its concepts. Registration rather than a monkeypatched module global: a
#: library cannot know the name of the program using it, and passing it in is
#: honest where patching is global.
register(TERMS)
