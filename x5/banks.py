# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# The bank layout is transcribed as data from Korg's X5D/X5DR documentation
# and published specifications.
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

"""What an X5D holds, and what selects it.

Three kinds of thing, and they are not interchangeable:

* **Bank A** -- 100 programs, ``A00``-``A99``. The user bank. A soundset
  overwrites this and the combinations; nothing else.
* **Bank G** -- 136 General MIDI programs, ``G001``-``G136``. Read-only.
* **Combinations** -- 100, each layering up to eight programs.

Plus a 16-part **multi** setup, which is a configuration rather than a bank.

**The numbering trap on this machine is Bank G.** Korg numbers those
programs from **1** (``G001``), where a Program Change counts from 0 and
every other bank here counts from 0 as well. :class:`Slot` therefore carries
``number`` -- what the unit's display shows -- and ``program_change`` -- the
byte on the wire -- as separate attributes, and nothing converts silently
between them. That is the same rule the sibling rxved applies to Roland's
1-based patch numbers, and it exists because the two are equal for 100 of
the 236 programs here, so a conflation is right often enough to survive
casual testing.

**A second trap, and this one is the machine's.** On power-up the X5D's
parts default to Bank G, and a sequencer cannot get out of bank G by
program change alone -- the bank has to be changed on the unit first. So
"my sequencer only ever plays GM sounds" is the expected behaviour of a
freshly powered X5D and not a fault. x5ded says so rather than letting
somebody hunt it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

__all__ = [
    "Kind",
    "Bank",
    "Slot",
    "BANKS",
    "BANK_A",
    "BANK_G",
    "COMBI",
    "MULTI",
    "bank",
    "bank_ids",
    "slots",
    "slot",
    "lookup",
    "MULTI_PARTS",
    "BANK_SELECT",
    "DRUM_BANK_SELECT",
    "DRUM_PROGRAMS",
    "bank_select",
]

#: A multi setup has sixteen parts.
MULTI_PARTS = 16

BANK_SELECT: dict[str, tuple[int, int]] = {"A": (0, 0), "G": (56, 0)}
DRUM_BANK_SELECT = (62, 0)
DRUM_PROGRAMS: dict[int, int] = {
    129: 0,
    130: 16,
    131: 25,
    132: 32,
    133: 40,
    134: 64,
    135: 24,
    136: 48,
}


def bank_select(entry: Slot) -> tuple[int, int, int] | None:
    if entry.bank_id == "C":
        return None
    if entry.bank_id == "A":
        return (0, 0, entry.program_change)
    if entry.bank_id == "G":
        if entry.number >= 129:
            return (62, 0, DRUM_PROGRAMS[entry.number])
        return (56, 0, entry.program_change)
    return None


class Kind:
    PROGRAM = "program"
    COMBINATION = "combination"


@dataclass(frozen=True)
class Bank:
    """One bank of selectable sounds."""

    id: str
    label: str
    kind: str
    count: int
    #: What the unit's own display calls the first slot. Bank G starts at 1;
    #: everything else at 0.
    first_number: int
    #: Whether a soundset or the user can write here.
    writable: bool

    @property
    def last_number(self) -> int:
        return self.first_number + self.count - 1


@dataclass(frozen=True)
class Slot:
    """One selectable program or combination.

    ``number`` is what the display shows. ``program_change`` is the wire
    byte. They are **separate** and nothing derives one from the other at
    the point of use -- see the module docstring.
    """

    bank: Bank
    number: int
    program_change: int

    @property
    def bank_id(self) -> str:
        return self.bank.id

    @property
    def kind(self) -> str:
        return self.bank.kind

    @property
    def key(self) -> str:
        return f"{self.bank.id}:{self.program_change:03d}"

    @property
    def display(self) -> str:
        """As the unit labels it: ``A07``, ``G042``, ``C13``."""
        if self.bank.id == "G":
            return f"G{self.number:03d}"
        return f"{self.bank.id}{self.number:02d}"

    def __str__(self) -> str:
        return f"{self.bank.label} {self.display}"


BANK_A = Bank(
    id="A", label="Bank A", kind=Kind.PROGRAM, count=100, first_number=0, writable=True
)

#: 136 GM programs, numbered from 1 on the unit's display. A Program Change
#: counts from 0, so G001 goes out as program change 0 -- see Slot.
BANK_G = Bank(
    id="G",
    label="Bank G (GM)",
    kind=Kind.PROGRAM,
    count=136,
    first_number=1,
    writable=False,
)

COMBI = Bank(
    id="C",
    label="Combination",
    kind=Kind.COMBINATION,
    count=100,
    first_number=0,
    writable=True,
)

#: The live 16-part Multi setup. It is not a stored bank and deliberately
#: absent from BANKS/bank_ids(); the browser adds it as a live view.
MULTI = Bank(
    id="M",
    label="Multi (live)",
    kind="multi",
    count=16,
    first_number=1,
    writable=True,
)

BANKS: Tuple[Bank, ...] = (BANK_A, BANK_G, COMBI)

_BY_ID: Dict[str, Bank] = {entry.id: entry for entry in (*BANKS, MULTI)}


def bank(bank_id: str) -> Bank:
    try:
        return _BY_ID[bank_id]
    except KeyError:
        raise LookupError(f"no bank {bank_id!r}; have {', '.join(_BY_ID)}") from None


def bank_ids(kind: Optional[str] = None) -> List[str]:
    return [entry.id for entry in BANKS if kind is None or entry.kind == kind]


def slots(bank_id: str) -> List[Slot]:
    entry = bank(bank_id)
    return [
        Slot(bank=entry, number=entry.first_number + index, program_change=index)
        for index in range(entry.count)
    ]


def slot(bank_id: str, program_change: int) -> Slot:
    """One program in a bank, addressed by its wire program change.

    Named ``slot`` because that is what this module's own callers have
    always said, but the word a user reads is **program**, which is what the
    X5D's display calls it. The two meet here: ``program_change`` is the
    wire's number and the display's is ``number``. See x5/terms.py.
    """
    entry = bank(bank_id)
    if not 0 <= program_change < entry.count:
        raise LookupError(
            f"{bank_id} holds {entry.count} programs, so program change "
            f"{program_change} is outside 0-{entry.count - 1}"
        )
    return Slot(
        bank=entry,
        number=entry.first_number + program_change,
        program_change=program_change,
    )


def by_number(bank_id: str, number: int) -> Slot:
    """The slot the unit's display calls ``number``.

    Separate from :func:`slot`, which takes a program change, because on
    Bank G those are different numbers and a single function taking "the
    number" would be ambiguous exactly where it matters.
    """
    entry = bank(bank_id)
    if not entry.first_number <= number <= entry.last_number:
        raise LookupError(
            f"{bank_id} is numbered {entry.first_number}-"
            f"{entry.last_number} on the unit; {number} is outside that"
        )
    return slot(bank_id, number - entry.first_number)


def lookup(bank_id: str, program_change: int) -> Optional[Slot]:
    """What does this bank and program change select? ``None`` if nothing."""
    try:
        return slot(bank_id, program_change)
    except LookupError:
        return None
