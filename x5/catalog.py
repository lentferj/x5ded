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

"""Preset names, and where each one came from.

Two sources, kept apart all the way to the screen:

* **Printed** names, from the instrument-definition files shipped for the
  X5 family. Generated locally into ``x5/data/catalog.json``, which is
  gitignored -- those names are Korg's and are not redistributed here.
* **Live** names, read from a unit over System Exclusive.

A single mapping cannot keep them distinguishable, and the distinction is
the useful part: a user bank whose live name differs from the printed one is
a bank somebody has saved their own work into, and that is the single most
informative thing this program can put on a screen.

An X5D will not name one program on request; it dumps all hundred at once,
which is a single silent message. So a catalog is a convenience for working
without the unit rather than a substitute for asking it, and there is no
"this will play the instrument" warning anywhere in x5ded -- reading names
does not.
"""

from __future__ import annotations

import datetime
import json
import sys
import os
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

from vinsynlib.catalog import make_key, split_key

__all__ = [
    "Entry",
    "Staleness",
    "Catalog",
    "load",
    "load_live",
    "empty",
    "DEFAULT_PATH",
    "LIVE_PATH",
]

DEFAULT_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "data", "catalog.json"
)

#: Where names read off a unit are cached, so a new start has them before it
#: has asked the unit anything. Same rule as DEFAULT_PATH above and the same
#: reason: these names are Korg's, read off the user's own instrument, and
#: ``x5/data/`` is gitignored so they are never redistributed. Unlike the
#: generated catalog this is written by x5ded itself, at runtime, from a read
#: that makes no sound.
LIVE_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "data", "live.json"
)


@dataclass(frozen=True)
class Entry:
    bank_id: str
    program_change: int
    name: str

    @property
    def key(self) -> str:
        # program_change is the wire value (Bank G: 0 -> display G001)
        return make_key(self.bank_id, self.program_change)


@dataclass(frozen=True)
class Staleness:
    """How a printed catalog lined up against a unit that has just answered.

    Returned by :meth:`Catalog.check_staleness` so a caller can report the
    numbers rather than a bare verdict.
    """

    bank_id: str
    #: Slots where the two sources disagree.
    different: int
    #: Slots where both had a name, i.e. the ones that could disagree.
    comparable: int
    stale: bool
    #: Whether the catalog reaches far enough into the bank for a verdict
    #: to mean anything. False with :attr:`stale` and worth saying so: a
    #: list holding three names out of a hundred is not evidence of
    #: anything, and reporting it as such would be its own kind of lie.
    covers: bool
    #: How many slots the bank has, when the caller knew.
    bank_size: Optional[int]
    #: What the catalog recorded as its origin -- "A=JayB_X5D.syx", or
    #: empty if it was generated without recording one.
    source: str

    @property
    def source_files(self) -> List[str]:
        """The filenames out of the catalog's ``source`` string.

        ``"A=JayB_X5D.syx; C=JayB_X5D.syx"`` names the file twice, once per
        bank, and naming it once per line of output is noise.
        """
        seen: List[str] = []
        for part in self.source.split(";"):
            _, _, name = part.strip().partition("=")
            name = name.strip() or part.strip()
            if name and name not in seen:
                seen.append(name)
        return seen

    def describe(self) -> str:
        """One sentence, for a status line.

        Says which bank, how far out, what the catalog claims to be, and
        what the user can do -- and does not say the unit is wrong, because
        on a user bank it is not.
        """
        if self.comparable == 0:
            return f"{self.bank_id}: no printed names to compare against"
        where = ", ".join(self.source_files)
        if not self.covers:
            return (
                f"{self.bank_id}: {self.different} of {self.comparable} names "
                f"differ, but the catalog only covers {self.comparable} of "
                f"{self.bank_size or '?'} programs, so there is not enough of it "
                f"to compare"
            )
        if not self.stale:
            return (
                f"{self.bank_id}: {self.different} of {self.comparable} names "
                f"differ from the catalog"
            )
        return (
            f"{self.bank_id}: the catalog disagrees with the unit on "
            f"{self.different} of {self.comparable} names, so it describes a "
            f"different soundset and the '*' marks are off for this bank"
            + (f". It was built from {where}" if where else "")
        )


class Catalog:
    """Printed names, plus whatever has been read from a unit."""

    def __init__(
        self, entries: Iterable[Entry] = (), *, source: str = "", generated: str = ""
    ) -> None:
        self._entries: Dict[str, Entry] = {}
        for entry in entries:
            self._entries[entry.key] = entry
        self._live: Dict[str, str] = {}
        #: Banks whose printed list has been found to describe another
        #: soundset. Populated only by check_staleness().
        self._stale: set = set()
        self.source = source
        self.generated = generated

    # --- printed ------------------------------------------------------------

    def entry(self, bank_id: str, program_change: int) -> Optional[Entry]:
        # program_change is the wire value (Bank G: 0 -> display G001)
        return self._entries.get(make_key(bank_id, program_change))

    def name(self, bank_id: str, program_change: int) -> Optional[str]:
        found = self.entry(bank_id, program_change)
        return found.name if found is not None else None

    def has(self, bank_id: str) -> bool:
        prefix = f"{bank_id}:"
        return any(key.startswith(prefix) for key in self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def __bool__(self) -> bool:
        return bool(self._entries)

    # --- live ---------------------------------------------------------------

    def set_live_name(self, bank_id: str, program_change: int, name: str) -> None:
        # program_change is the wire value (Bank G: 0 -> display G001)
        self._live[make_key(bank_id, program_change)] = name

    def has_live(self, bank_id: str) -> bool:
        """Whether any name in this bank has been read off a unit.

        Not "whether this bank is fully read": a refusal mid-bank is
        possible in principle and the caller only ever wants to know
        whether there is anything to show.
        """
        prefix = f"{bank_id}:"
        return any(key.startswith(prefix) for key in self._live)

    def live_snapshot(self) -> Dict[str, Dict[int, str]]:
        """The live names, grouped by bank -- what :meth:`save_live` writes.

        Keyed on ``program_change``, not on the displayed number, because
        that is what :meth:`set_live_name` is given and the two differ on
        Bank G. Round-tripping through this and :meth:`apply_live` must be
        exact or a reload would quietly renumber a bank.
        """
        out: Dict[str, Dict[int, str]] = {}
        for key, name in self._live.items():
            try:
                bank_id, _, number = split_key(key)
            except ValueError:
                continue
            out.setdefault(bank_id, {})[int(number)] = name
        return out

    def apply_live(self, snapshot: Dict[str, Dict[int, str]]) -> int:
        """Adopt a :meth:`live_snapshot`, returning how many names arrived.

        Last writer wins per slot, which is right here: this is one unit's
        own cache being reloaded, not two dumps of the same bank being
        merged -- the "first file wins" rule in tools/extract_catalog.py
        is about the user's own competing dumps and does not apply.
        """
        count = 0
        for bank_id, names in snapshot.items():
            for program_change, name in names.items():
                self.set_live_name(bank_id, program_change, name)
                count += 1
        return count

    def save_live(self, path: Optional[str] = None) -> str:
        """Write the live names out; returns the path written.

        **Atomic**, via a temporary file in the same directory: this is
        rewritten every time a bank is read, and a half-written JSON file
        would leave the next start with no names at all -- which is the one
        thing worse than stale names.
        """
        target = path or LIVE_PATH
        payload = {
            "note": (
                "Names read from the user's own instrument over System "
                "Exclusive, by x5ded at runtime. Not distributed with x5ded."
            ),
            "saved": datetime.datetime.now().isoformat(timespec="seconds"),
            "banks": {
                bank_id: [
                    {"pc": pc, "name": name} for pc, name in sorted(names.items())
                ]
                for bank_id, names in sorted(self.live_snapshot().items())
            },
        }
        directory = os.path.dirname(os.path.abspath(target))
        os.makedirs(directory, exist_ok=True)
        tmp = target + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=1, ensure_ascii=False)
            handle.write("\n")
        os.replace(tmp, target)
        return target

    def live_name(self, bank_id: str, program_change: int) -> Optional[str]:
        # program_change is the wire value (Bank G: 0 -> display G001)
        return self._live.get(make_key(bank_id, program_change))

    def is_live(self, bank_id: str, program_change: int) -> bool:
        # program_change is the wire value (Bank G: 0 -> display G001)
        return make_key(bank_id, program_change) in self._live

    def differs(self, bank_id: str, program_change: int) -> bool:
        """Whether the unit and the printed list disagree about this slot.

        **What a disagreement means depends on the bank.** In a user bank it
        means somebody has saved their own work over the factory preset,
        which is the most useful thing this program can point out. In a ROM
        bank it cannot mean that -- ROM does not change -- so it means the
        printed list is wrong, and the unit is right.

        That is not hypothetical. Reading all 640 presets of one ROM off a
        unit on 2026-09-12 and comparing them with Korg's own patch list for
        that ROM left 11 names differing, every one by internal whitespace
        alone -- the instrument holds two spaces where the document prints
        one. Callers should say which kind of disagreement they are
        showing; see :meth:`disagreement` and x5ded/app.py.

        **A bank the printed list does not describe reports no
        disagreement at all.** See :meth:`check_staleness`: when a catalog
        disagrees with the unit about nearly every slot, it was built from
        some other dump, and marking each row individually would be both
        useless and wrong -- it would say "you changed this patch" about a
        hundred patches whose names it never knew.
        """
        if self.is_stale(bank_id):
            return False
        live = self.live_name(bank_id, program_change)
        if live is None:
            return False
        printed = self.name(bank_id, program_change)
        return printed is not None and printed != live

    # --- a catalog that describes some other instrument -----------------------

    def check_staleness(
        self, bank_id: str, *, bank_size: Optional[int] = None
    ) -> Staleness:
        """Recompute whether the printed list describes *this* unit.

        Two conditions, and both are needed.

        **The catalog must cover the bank.** A list holding one name out of
        a hundred says nothing about whether it is the right list -- and
        judging it on that one name calls a partial catalog stale and
        silences the one row it could actually speak about. ``bank_size`` is
        how many slots the bank has; the catalog must reach half of them.
        Callers that know it should pass it (:mod:`x5.banks` does).

        **It must then disagree about more than half of what it covers.**
        Half rather than all, because a catalog built from an earlier state
        of the same bank differs in most slots and is still the right list,
        and because a handful of genuine differences is the interesting
        case rather than the failure.

        The point is that these are two different facts. "This patch was
        renamed" is worth marking on the row. "This catalog was generated
        from a dump of a different soundset" is worth saying **once**, in
        words, and marking a hundred rows with a ``*`` communicates neither
        -- it reads as a fault in the read path, which is the one thing
        the ``*`` is meant to be evidence *against*.

        Called after every read of a bank, so it is self-healing: point the
        catalog at the dump that matches the unit and the marks come back
        on their own.

        Returns the counts as well as the verdict, so a caller can say
        "98 of 100" instead of just "stale".
        """
        comparable = different = 0
        for key, printed in self._entries.items():
            try:
                bank_of, _, _number = split_key(key)
            except ValueError:
                continue
            if bank_of != bank_id:
                continue
            live = self._live.get(key)
            if live is None:
                continue
            comparable += 1
            if printed.name != live:
                different += 1
        covers = comparable > 0 and (bank_size is None or comparable * 2 >= bank_size)
        stale = covers and different * 2 > comparable
        if stale:
            self._stale.add(bank_id)
        else:
            self._stale.discard(bank_id)
        return Staleness(
            bank_id=bank_id,
            different=different,
            comparable=comparable,
            stale=stale,
            covers=covers,
            bank_size=bank_size,
            source=self.source,
        )

    def is_stale(self, bank_id: str) -> bool:
        """Whether the printed list is known to describe another soundset.

        False until :meth:`check_staleness` has run, which is the safe
        direction: an unchecked bank is shown as it always was.
        """
        return bank_id in self._stale

    def disagreement(
        self, bank_id: str, program_change: int, writable: bool
    ) -> Optional[str]:
        """Why the unit and the catalog differ here, in words.

        ``None`` when they agree or the slot has not been read.
        """
        if not self.differs(bank_id, program_change):
            return None
        if writable:
            return "saved over the factory preset"
        return "the printed list is wrong; the unit is right"

    def display_name(self, bank_id: str, program_change: int) -> str:
        """What to show: the unit's name if known, else the printed one."""
        live = self.live_name(bank_id, program_change)
        if live is not None:
            return live
        return self.name(bank_id, program_change) or ""

    # --- search -------------------------------------------------------------

    def search(self, needle: str) -> List[Tuple[str, int, str]]:
        """Case-insensitive substring search over both sources."""
        wanted = needle.strip().lower()
        if not wanted:
            return []
        seen: Dict[str, Tuple[str, int, str]] = {}
        for key, entry in self._entries.items():
            if wanted in entry.name.lower():
                seen[key] = (entry.bank_id, entry.program_change, entry.name)
        for key, name in self._live.items():
            if wanted in name.lower():
                try:
                    bank_id, _, number = split_key(key)
                except ValueError:
                    continue
                seen[key] = (bank_id, int(number), name)
        return [seen[key] for key in sorted(seen)]


def empty() -> Catalog:
    return Catalog()


def load_live(path: Optional[str] = None) -> Dict[str, Dict[int, str]]:
    """The live names saved by a previous run, grouped by bank.

    A missing file is the normal case on a first run and is not an error --
    it returns an empty mapping and the caller asks the unit instead. A
    damaged one is reported and also treated as empty, for the reason
    :func:`load` gives: the program runs on numbers alone, so a corrupt
    cache must not be what stops it opening.
    """
    target = path or LIVE_PATH
    if not os.path.exists(target):
        return {}
    try:
        with open(target, encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        print(
            f"warning: {target} could not be read ({exc}); ignoring it. "
            f"Delete it, or read the names from the unit again.",
            file=sys.stderr,
        )
        return {}
    if not isinstance(payload, dict):
        print(
            f"warning: {target} does not hold a names cache, ignoring it",
            file=sys.stderr,
        )
        return {}
    out: Dict[str, Dict[int, str]] = {}
    skipped = 0
    for bank_id, rows in payload.get("banks", {}).items():
        if not isinstance(rows, list):
            skipped += 1
            continue
        for row in rows:
            # Same reasoning as load(): one bad row costs one name, not
            # the whole cache.
            try:
                out.setdefault(bank_id, {})[int(row["pc"])] = row["name"]
            except (KeyError, TypeError, ValueError):
                skipped += 1
    if skipped:
        print(
            f"warning: {target} has {skipped} unreadable row(s), skipped",
            file=sys.stderr,
        )
    return out


def load(path: Optional[str] = None) -> Catalog:
    """Load the generated catalog, or an empty one.

    A missing catalog is normal and not an error: x5ded works without it,
    showing numbers only, and a connected unit can supply every name itself.
    """
    target = path or DEFAULT_PATH
    if not os.path.exists(target):
        return empty()
    try:
        with open(target, encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return empty()
    if not isinstance(payload, dict):
        print(
            f"warning: {target} does not hold a catalog object, "
            f"ignoring it; regenerate it with tools/extract_catalog.py",
            file=sys.stderr,
        )
        return empty()
    entries = []
    skipped = 0
    for bank_id, rows in payload.get("banks", {}).items():
        for row in rows:
            # One bad row must not cost the whole catalog. A missing one is
            # already normal here -- the program runs on numbers alone and
            # a connected unit can supply every name -- so a corrupt one
            # taking the program down with it is the odd behaviour, not
            # skipping it.
            try:
                entries.append(
                    Entry(
                        bank_id=bank_id, program_change=int(row["pc"]), name=row["name"]
                    )
                )
            except (KeyError, TypeError, ValueError):
                skipped += 1
    if skipped:
        print(
            f"warning: {target} has {skipped} unreadable row(s), skipped; "
            f"regenerate it with tools/extract_catalog.py",
            file=sys.stderr,
        )
    return Catalog(
        entries,
        source=payload.get("source", ""),
        generated=payload.get("generated", ""),
    )
