# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# The key-hint legend is ported from the sibling rxved and p2ked projects,
# which port it from s3ked, eosed and k2kremote:
#   Copyright (C) 2026  rxved / p2ked / s3ked / eosed / k2kremote
#   contributors                                     - GPL-2.0-or-later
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

"""``x5ded`` -- a terminal browser for the Korg X5D / X5DR.

Two panes: banks on the left, that bank's programs on the right.

Three rules, each about not lying to the user:

**Moving the cursor never sends anything.** Selecting a program changes what
the instrument plays. Selection is bound to Enter and nothing else, and a
test enforces it.

**Reading names makes no sound.** One bulk dump per bank, no selection. The
unit may refuse -- it sometimes answers "data format error" for reasons not
yet understood -- and the status line says *refused*, which is different
from silence and worth distinguishing.

**Names are read at startup, and kept.** Every bank that can be dumped is
asked for in the background once the window is up, so the common case costs
no keypress and the browser is usable while it happens. What came back is
cached, and the next start puts those names on screen before it has asked the
unit anything -- rather than opening on numbers and repainting itself a
moment later, which reads as a glitch. A refusal keeps the cached names and
says so; it never blanks them.

**Enter also selects the bank.** The X5D sits in Bank G when freshly powered,
whatever a sequencer sends. So Enter first switches the unit to the matching
play mode, then sends Bank Select plus the Program Change (Bank A: CC#0=0,
Bank G melodic: CC#0=56, drums G129-136: CC#0=62); combinations use a bare
Program Change in Combination Play mode.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import datetime
import os
import sys
import threading
from typing import Any, Dict, List, Optional

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import DataTable, Header, Input, Label, Static

from vinsynlib import cli as vincli
from vinsynlib.keys import wrap_blocks  # re-exported: it is in __all__
from vinsynlib.ui.hints import KeyHints
from vinsynlib.ui.modals import (
    ChoiceScreen,
    RatingFilter,
    RatingFilterScreen,
    SearchScreen,
)
from vinsynlib.ui.report import ReportScreen
from vinsynlib.ui.work import BusyGate, close_when_idle
from x5 import (
    banks,
    combination_change,
    effects,
    initbank,
    livenames,
    multi_change,
    param_change,
    undo,
    writeflow,
)
from x5 import catalog as cat
from x5 import config as cfg
from x5 import messages as m
from x5.undo import Record
from x5ded.scan import SCAN_OFFER, ScanOfferScreen, ScanScreen
from x5ded.writeui import WriteConfirmScreen, WritePlan

from .buildinfo import build_epilog, build_line
from .combinationscreen import CombinationScreen
from .gate import EditGate
from .loading import LoadingScreen
from .multiscreen import MultiScreen
from .paramsui import ParamsScreen
from .soundpicker import SoundPickerScreen
from .transferui import (
    FilePickerScreen,
    ImportMappingScreen,
    InitBankScreen,
    TransferProgressScreen,
)

# The legend's wrapping and the widget that draws it are the family's; see
# src/vinsynlib/keys.py and src/vinsynlib/ui/hints.py, which carry the
# copyright of every sibling the shared version was assembled from. The
# library's KeyHints takes the blocks as a constructor argument, so the
# construction site below passes KEY_HINTS explicitly. The CSS selector is
# unchanged -- same class name, so the stylesheet rule still matches.

__all__ = [
    "X5dedApp",
    "main",
    "build_parser",
    "KEY_HINTS",
    "wrap_blocks",
    "ScanOfferScreen",
    "ScanScreen",
]

#: What `F` steps through. The same three the sibling rxved and p2ked use,
#: so the key means the same thing across these projects.
VIEW_ALL = "all"
VIEW_BANK_FAVOURITES = "bank-favourites"
VIEW_ALL_FAVOURITES = "all-favourites"
VIEW_CYCLE = (VIEW_ALL, VIEW_BANK_FAVOURITES, VIEW_ALL_FAVOURITES)
VIEW_LABELS = {
    VIEW_ALL: "all programs",
    VIEW_BANK_FAVOURITES: "favourites in this bank",
    VIEW_ALL_FAVOURITES: "every favourite, all banks",
}

KEY_HINTS = (
    "↑↓ move",
    "tab pane",
    "⏎ select on the unit",
    "r read names",
    "/ search",
    "[ ] channel",
    "c set channel",
    "f favourite",
    "F favourites view",
    "t tags",
    "n note",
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
    "i device",
    "? help",
    "q quit",
)

# The family caps the legend and lets an app pick the cap. Two lines is the
# right default for the canonical list, but x5ded's is longer: at 98
# columns it needs four, and a two-line cap would hide `S` scan, `w` write
# gate, `b` backup, `?` help and `q` quit behind the pointer. Four shows
# the whole list at that width and still caps it on a narrow terminal.
KeyHints.MAX_LINES = 5


class PromptScreen(ModalScreen[Optional[str]]):
    """One line of text."""

    DEFAULT_CSS = """
    PromptScreen { align: center middle; }
    PromptScreen > Vertical {
        width: 70; height: auto; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    """

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, prompt: str, current: str = "") -> None:
        super().__init__()
        self._prompt = prompt
        self._current = current

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(self._prompt)
            yield Input(value=self._current, id="value")

    def on_mount(self) -> None:
        self.query_one("#value", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value)

    def action_cancel(self) -> None:
        self.dismiss(None)


class X5dedApp(App):
    """The browser."""

    CSS = """
    Screen { layers: base; }
    #panes { height: 1fr; }
    /* Sized to its content. A fixed width does not truncate the end
       of a label -- the table scrolls sideways and clips the
       *start*, so a bank reads as nonsense rather than as narrow. */
    #bank-table {
        width: auto; min-width: 20; max-width: 52;
        border-right: solid $panel;
    }
    #slot-table { width: 1fr; }
    DataTable { height: 1fr; }
    #detail { height: 3; padding: 0 1; border-top: solid $panel; }
    #status { height: 1; background: $boost; color: $text; padding: 0 1; }
    #status.refused {
        background: $error 30%; color: $text; text-style: bold;
    }
    """

    BINDINGS = [
        # Enter is NOT bound here: a focused DataTable consumes it for its
        # own row selection, so it arrives as RowSelected instead.
        Binding("r", "read_names", "Read names"),
        Binding("left_square_bracket", "channel_down", "Channel -"),
        Binding("right_square_bracket", "channel_up", "Channel +"),
        Binding("c", "pick_channel", "Set channel"),
        Binding("f", "toggle_favorite", "Favourite"),
        Binding("F", "cycle_favorites", "Favourites view"),
        Binding("t", "edit_tags", "Tags"),
        Binding("n", "edit_note", "Note"),
        Binding("asterisk", "edit_rating", "Rating"),
        Binding("V", "rating_filter", "Rating filter"),
        Binding("slash", "search", "Search"),
        Binding("i", "device_info", "Device"),
        Binding("z", "undo", "Undo"),
        Binding("Z", "undo_all", "Undo all"),
        Binding("w", "toggle_write_gate", "Write gate"),
        Binding("b", "backup", "Backup"),
        Binding("e", "export", "Export"),
        Binding("B", "full_backup", "Full backup"),
        Binding("I", "import_library", "Import"),
        Binding("L", "open_library", "Library"),
        Binding("R", "restore_full", "Restore full"),
        Binding("N", "init_bank", "Init bank"),
        Binding("question_mark", "help", "Help"),
        Binding("tab", "switch_pane", "Switch pane"),
        Binding("q", "quit", "Quit"),
        Binding("S", "scan_device", "Scan"),
        Binding("E", "rename", "Rename"),
        Binding("P", "params", "Parameters"),
        Binding("C", "combination", "Combination timbres"),
        Binding("m", "multi", "Multi"),
        Binding("x", "fx", "FX"),
        Binding("M", "mode_picker", "Unit mode"),
    ]

    def __init__(
        self,
        device,
        *,
        catalog=None,
        favorites=None,
        library=None,
        config_path: Optional[str] = None,
        live_path: Optional[str] = None,
        allow_write: bool = False,
    ) -> None:
        super().__init__()
        self.device = device
        self.catalog = catalog if catalog is not None else cat.empty()
        #: Injected, never opened here, so a test cannot write into the
        #: user's real database.
        self.favorites = favorites
        #: Injected library store/path/None. Coerced by the library screen.
        self.library = library
        #: Where the send channel is remembered. Injected and None
        #: in tests, so a test cannot drop a config into the
        #: working directory.
        self._config_path = config_path
        #: Where names read off the unit are cached between runs. Injected
        #: and None in tests, so a test cannot write into the user's real
        #: names -- and None is also what --demo runs with, because its
        #: invented names must never overwrite the real ones.
        self._live_path = live_path
        self.view_mode = VIEW_ALL
        self.rating_filter: RatingFilter | None = None
        self._lock = threading.RLock()
        self._busy_gate = BusyGate()
        self._exchange = threading.Lock()
        self._bank_ids: List[str] = [*banks.bank_ids(), "M"]
        self._current_bank = self._bank_ids[0]
        self._current: List[banks.Slot] = []
        self._filling = False
        #: Set while the startup read is in flight, so a second one cannot
        #: be started on top of it. Not _busy: _busy is cleared by whichever
        #: worker finishes and means "a device call is running right now".
        self._starting = False
        #: Whether the last startup read got names. Reported on the status
        #: line so "the unit refused" is never silently the same screen as
        #: "we asked and it answered".
        self._startup_read = "none"
        #: Scan state
        self._scanning = False
        self._scan_cancel = threading.Event()
        self._scan_offer_dismissed = (
            cfg.load_scan_offer_dismissed(self._config_path)
            if self._config_path is not None
            else False
        )
        self._write_gate = EditGate(armed=allow_write)
        self._undo_log = undo.make_log(
            apply_hook=self._undo_apply,
            gate_hook=self._undo_gate,
            status_hook=self.notify_status,
        )
        #: The last requested unit mode, or PROGRAM (2) if never requested.
        self._unit_mode = m.Mode.PROGRAM

    def _undo_gate(self) -> str | None:
        """Check if the write gate is armed before allowing undo."""
        return None if self._write_gate.armed else "the write gate is locked"

    def _undo_apply(self, record: Record) -> bool:
        """Apply an undo record by re-sending the original bytes."""
        try:
            payload = record.payload
            kind, destination, original = payload
            if kind == "program":
                self.device.write_program_record(original, destination)
            elif kind == "combination":
                self.device.write_combination_record(original, destination)
            elif kind == "multi":
                self.device.write_multi_exp(original)
            else:
                raise ValueError(f"unknown record kind: {kind}")
            return True
        except Exception as exc:
            # The worker reports the count through settle(); a direct call
            # (a test, or a main-thread caller) says which record failed.
            if threading.current_thread() is threading.main_thread():
                self.notify_status(f"undo failed: {exc}", refused=True)
            return False

    def _record_write(
        self, kind: str, destination: int, original: bytes, mode: int
    ) -> None:
        """Record a write for possible undo."""
        label = f"{kind} at {destination}"
        self._undo_log.push(Record(label=label, payload=(kind, destination, original)))
        # Whole-record writes leave the unit in a play mode that depends on
        # the kind of write; keep the picker's remembered mode honest.
        self._unit_mode = mode

    def _undo_settle(
        self, results: List[bool], failed: Optional[List[Record]] = None
    ) -> None:
        """Report the results and put failed records back on the log."""
        # ``plan`` consumes on take. A refused undo must stay retryable, so
        # push the failed records back oldest-first before settling.
        for record in reversed(failed or []):
            self._undo_log.push(record)
        message = self._undo_log.settle(results)
        self.notify_status(message)

    @work(thread=True)
    def _undo_worker(self, records: List[Record]) -> None:
        """Undo a batch of records on a background thread."""
        results: List[bool] = []
        failed: List[Record] = []
        try:
            for record in records:
                with self._busy_gate, self._lock:
                    ok = self._undo_apply(record)
                results.append(ok)
                if not ok:
                    failed.append(record)
        finally:
            self._exchange.release()
        self.call_from_thread(self._undo_settle, results, failed)

    def action_undo(self) -> None:
        """Undo the last write operation."""
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        if self._busy:
            self.notify_status("busy", refused=True)
            return
        records = self._undo_log.plan(1)
        if not records:
            self.notify_status("nothing to undo", refused=True)
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._undo_worker(records)

    def action_undo_all(self) -> None:
        """Undo all write operations."""
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        if self._busy:
            self.notify_status("busy", refused=True)
            return
        records = self._undo_log.plan(len(self._undo_log))
        if not records:
            self.notify_status("nothing to undo", refused=True)
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._undo_worker(records)

    @property
    def _busy(self) -> bool:
        """Whether a MIDI exchange is pending or in flight.

        A property over the gate and the exchange, not a flag set beside the
        check: a ``@work(thread=True)`` method returns at once, so a boolean
        it set could only be set on its own thread, too late -- which is the
        race two quick selections used to win.
        """
        return (
            self._busy_gate.check() is not None
            or self._busy_gate.is_busy()
            or self._exchange.locked()
        )

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="panes"):
            yield DataTable(id="bank-table", cursor_type="row")
            yield DataTable(id="slot-table", cursor_type="row")
        yield Static("", id="detail")
        yield Static("", id="status")
        # The library's widget takes the blocks; the list itself is ours.
        yield KeyHints(KEY_HINTS)

    def on_mount(self) -> None:
        self.title = "x5ded"
        table = self.query_one("#bank-table", DataTable)
        for label, key in (("bank", "bank"), ("n", "n"), ("", "rw"), ("♥", "fav")):
            table.add_column(label, key=key)
        for bank_id in self._bank_ids:
            entry = banks.bank(bank_id)
            marked = len(self._favorite_keys(bank_id))
            table.add_row(
                entry.label,
                str(entry.count),
                "" if entry.writable else "ro",
                # blank rather than "0": a column of zeroes is
                # noise, and the eye wants the few that differ
                str(marked) if marked else "",
                key=bank_id,
            )

        slots = self.query_one("#slot-table", DataTable)
        # The favourite marker leads the row rather than trailing it: it is
        # a gutter mark the eye runs down, and gluing it to the name would
        # carry it into anything that sorts or searches.
        for label, key in (
            ("♥", "fav"),
            ("#", "num"),
            ("name", "name"),
            ("PC", "pc"),
            ("MSB", "msb"),
            ("LSB", "lsb"),
        ):
            slots.add_column(label, key=key)
        self._restore_live()
        self._fill(self._current_bank)
        table.focus()
        self.notify_status(
            f"{len(self.catalog)} names from the catalog"
            if self.catalog
            else "no catalog -- numbers only. Build one with "
            "tools/extract_catalog.py, or press r to read from the unit."
        )
        # Off the critical path: the browser is usable while this runs, and
        # the names it brings back replace the ones on screen in place.
        self._read_all_banks()
        # Offer to scan for names if there is no catalog at all
        self.set_timer(0.6, self._maybe_offer_scan)
        # KeyHints renders in on_mount before the first layout has given it a
        # real width. At width 0 it wraps to a very tall block; only a later
        # resize corrects it. Re-render after the first layout so the opening
        # frame already has the legend at its proper height.
        self.call_after_refresh(self._refresh_legend)

    def _refresh_legend(self) -> None:
        """Re-wrap the legend once its real width is known."""
        hints = self.query_one(KeyHints)
        hints.on_resize()
        hints.refresh(layout=True)

    # --- restoring and refreshing names --------------------------------------

    def _restore_live(self) -> None:
        """Adopt the names a previous run read, before anything is drawn.

        Done in ``on_mount`` and not in ``main``, so the first frame the
        user sees already has names in it. Without this the browser would
        open on numbers and then repaint itself a moment later, which reads
        as a glitch rather than as a refresh.
        """
        if self._live_path is None:
            return
        livenames.apply_to(self.catalog, self._live_path)

    def _read_all_banks(self) -> None:
        """Ask the unit for every bank it can be asked for, once, at startup.

        **Silent**, like the `r` it is the same request as -- one bulk
        message per bank, nothing selected. It exists so the common case
        needs no keypress at all, and so a name that changed on the unit
        since last time is corrected without the user thinking to check.
        """
        if self._live_path is None and not self.catalog.has_live("A"):
            # Nothing to cache into and nothing cached already: this is a
            # --demo-style run with no persistence, where an unsolicited
            # read would be pure noise.
            return
        if self._starting:
            return
        self._starting = True
        self._startup_read = "pending"
        self._read_all_worker()

    @work(thread=True)
    def _read_all_worker(self) -> None:
        """**MIDI only** -- names, tables and disk are touched on the main thread."""
        got: List[str] = []
        refused: List[str] = []
        readable = [b for b in banks.bank_ids() if b != "G"]
        for bank_id in readable:
            try:
                with self._busy_gate, self._lock:
                    names = self.device.read_bank_names(bank_id)
            except LookupError:
                continue
            except Exception as exc:
                refused.append(f"{bank_id}: {exc}")
            else:
                self.call_from_thread(self._adopt, bank_id, names)
                got.append(bank_id)
        self.call_from_thread(self._startup_done, got, refused)

    def _has_cached_names(self) -> bool:
        """Whether any bank has names to fall back on.

        ``Catalog.__bool__`` is about the *printed* catalog, which is a
        different question: a user with no generated catalog but a cache
        from last week has something to show, and must not be told
        "numbers only".
        """
        return any(self.catalog.has_live(b) for b in banks.bank_ids())

    def _stale_clause(self) -> str:
        """The catalog-mismatch explanation, appended to the startup report.

        Without this the summary line overwrites what ``_adopt`` said about
        each bank, and the one thing worth knowing after a hundred starred
        names -- *why* they were starred -- is the thing that gets lost.
        """
        stale = [b for b in banks.bank_ids() if self.catalog.is_stale(b)]
        if not stale:
            return ""
        return ". " + "; ".join(
            self.catalog.check_staleness(b, bank_size=banks.bank(b).count).describe()
            for b in stale
        )

    def _startup_done(self, got: List[str], refused: List[str]) -> None:
        self._starting = False
        stale = (
            " -- showing the names saved last time"
            if self._has_cached_names()
            else " -- numbers only"
        )
        clause = self._stale_clause()
        if got and not refused:
            self._startup_read = "all"
            self.notify_status(
                f"read {len(got)} bank(s) from the unit: " + ", ".join(got) + clause
            )
            if (
                not got
                and not self._has_cached_names()
                and not self._scan_offer_dismissed
                and self._live_path is not None
            ):
                self.set_timer(0.2, self._maybe_offer_scan)
            return
        if got:
            self._startup_read = "partial"
            self.notify_status(
                f"read {', '.join(got)}; the unit refused {'; '.join(refused)}"
                + stale
                + clause,
                refused=True,
            )
            if (
                not got
                and not self._has_cached_names()
                and not self._scan_offer_dismissed
                and self._live_path is not None
            ):
                self.set_timer(0.2, self._maybe_offer_scan)
            return
        self._startup_read = "refused" if refused else "empty"
        self.notify_status(
            "the unit would not read its banks: " + "; ".join(refused) + stale,
            refused=True,
        )
        if (
            not got
            and not self._has_cached_names()
            and not self._scan_offer_dismissed
            and self._live_path is not None
        ):
            self.set_timer(0.2, self._maybe_offer_scan)

    # --- filling ------------------------------------------------------------

    def _favorite_keys(self, bank_id: str) -> set:
        if self.favorites is None:
            return set()
        return self.favorites.keys_for_bank(bank_id)

    def _all_favourites(self) -> List[banks.Slot]:
        """Every favourite in every bank, in bank order then number.

        Built from the slots rather than from the favourites rows, so a row
        naming a bank this build does not know is skipped rather than
        breaking the list.
        """
        if self.favorites is None:
            return []
        wanted = {}
        for favourite in self.favorites.all(order="bank"):
            wanted.setdefault(favourite.bank_id, set()).add(favourite.number)
        out = []
        for bank_id in banks.bank_ids():
            numbers = wanted.get(bank_id)
            if not numbers:
                continue
            # e.number, not e.program_change: the store is keyed on the
            # displayed number, which differs from the wire byte on Bank G.
            out.extend(e for e in banks.slots(bank_id) if e.number in numbers)
        return out

    def _by_rating(self, entries: List[banks.Slot]) -> List[banks.Slot]:
        """Keep the slots whose stored rating matches the filter."""
        if self.rating_filter is None:
            return entries
        out: List[banks.Slot] = []
        for entry in entries:
            if self.favorites is None:
                rating = 0
            else:
                fav = self.favorites.get(entry.bank_id, entry.number)
                rating = fav.rating if fav is not None else 0
            if self.rating_filter.at_least:
                if rating >= self.rating_filter.stars:
                    out.append(entry)
            elif rating == self.rating_filter.stars:
                out.append(entry)
        return out

    def _visible(self, bank_id: str) -> List[banks.Slot]:
        if self.view_mode == VIEW_ALL_FAVOURITES:
            entries = self._all_favourites()
        else:
            entries = banks.slots(bank_id)
            if self.view_mode == VIEW_BANK_FAVOURITES:
                marked = self._favorite_keys(bank_id)
                entries = [e for e in entries if e.number in marked]
        return self._by_rating(entries)

    def _cursor_entry(self):
        """The row under the cursor, or None."""
        table = self.query_one("#slot-table", DataTable)
        row = table.cursor_row
        if not self._current or row is None or row >= len(self._current):
            return None
        return self._current[row]

    # --- the send channel ---------------------------------------------------

    def _channel(self) -> int:
        return getattr(self.device, "channel", 0)

    def _set_channel(self, channel: int) -> None:
        """Change the channel selections are sent on, and remember it."""
        channel = max(0, min(15, channel))
        try:
            self.device.channel = channel
        except Exception:
            self.notify_status("this device has no settable channel", refused=True)
            return
        self._remember_channel(channel)
        self.notify_status(f"sending on MIDI channel {channel + 1}")

    def _remember_channel(self, channel: int) -> None:
        """Save it for next time. Only OSError is swallowed."""
        if getattr(self, "_config_path", None) is None:
            return
        from x5 import config

        try:
            config.save_channel(channel, self._config_path)
        except OSError:
            pass

    def action_channel_up(self) -> None:
        self._set_channel(self._channel() + 1)

    def action_channel_down(self) -> None:
        self._set_channel(self._channel() - 1)

    def action_pick_channel(self) -> None:
        def apply(choice):
            if choice is None:
                return
            self._set_channel(choice)

        self.push_screen(
            ChoiceScreen(
                "MIDI channel (1-16)",
                [str(n) for n in range(1, 17)],
                current=self._channel(),
            ),
            apply,
        )

    def action_toggle_favorite(self) -> None:
        """Mark or unmark the slot under the cursor. Sends no MIDI."""
        if self.favorites is None:
            self.notify_status("no favourites database")
            return
        table = self.query_one("#slot-table", DataTable)
        row = table.cursor_row
        if not self._current or row is None or row >= len(self._current):
            return
        entry = self._current[row]
        # entry.bank_id, not self._current_bank. In the all-favourites view
        # the rows come from every bank while the bank pane sits on one of
        # them, so using the pane's bank favourited a slot the user was not
        # looking at and left the one they were. _fill has always read the
        # row's own bank; these did not.
        bank_id = entry.bank_id
        name = self.catalog.display_name(bank_id, entry.program_change)
        # Favorites.toggle, not remove-then-add: un-favouriting keeps
        # the row so a rating, tags, a note and the original date
        # survive being toggled off and on. As a delete followed by a
        # fresh add this destroyed all four, and this is one keystroke.
        # The store is keyed on the displayed number, not the wire byte:
        # they differ on Bank G (G001 is number 1, program change 0).
        now = self.favorites.toggle(bank_id, entry.number, name=name)
        self.notify_status(f"{'favourited' if now else 'unfavourited'} {name}")
        self._refill_keeping_place()

    def _favourite_under_cursor(self):
        """The favourite row for the slot under the cursor, if there is one.

        Tags and notes hang off a favourite, so there is nothing to attach
        them to until `f` has been pressed. Saying so is better than
        silently creating one: the user asked to annotate, not to favourite.
        """
        entry = self._cursor_entry()
        if entry is None or self.favorites is None:
            return None, None
        # The row's bank, for the reason action_toggle_favorite gives: in
        # the all-favourites view a tag or a note written against the bank
        # pane's bank lands on a different slot than the one on screen.
        # The number is the displayed one, not the wire byte (see above:
        # they differ on Bank G).
        bank_id = entry.bank_id
        number = entry.number
        return (bank_id, number), self.favorites.get(bank_id, number)

    def action_edit_tags(self) -> None:
        where, existing = self._favourite_under_cursor()
        if where is None:
            return
        if existing is None:
            self.notify_status("not a favourite yet -- press f first", refused=True)
            return

        def apply(value):
            if value is None:
                return
            self.favorites.set_tags(where[0], where[1], value)
            self._refill_keeping_place()
            self.notify_status("tags set")

        self.push_screen(PromptScreen("Tags (comma separated):", existing.tags), apply)

    def action_edit_note(self) -> None:
        where, existing = self._favourite_under_cursor()
        if where is None:
            return
        if existing is None:
            self.notify_status("not a favourite yet -- press f first", refused=True)
            return

        def apply(value):
            if value is None:
                return
            self.favorites.set_note(where[0], where[1], value)
            self._refill_keeping_place()
            self.notify_status("note set")

        self.push_screen(PromptScreen("Note:", existing.note), apply)

    def action_edit_rating(self) -> None:
        """Set the favourite's star rating. Sends no MIDI."""
        where, existing = self._favourite_under_cursor()
        if where is None or self.favorites is None:
            return
        if existing is None:
            self.notify_status("not a favourite yet -- press f first", refused=True)
            return

        current = existing.rating if existing.rating is not None else 0

        def apply(choice):
            if choice is None:
                return
            self.favorites.set_rating(where[0], where[1], choice)
            self._refill_keeping_place()
            self.notify_status(f"rating {choice}")

        self.push_screen(
            ChoiceScreen(
                "Rating (0-5)",
                ["0 (none)", "1 ★", "2 ★★", "3 ★★★", "4 ★★★★", "5 ★★★★★"],
                current=current,
            ),
            apply,
        )

    def action_rating_filter(self) -> None:
        """Choose which star ratings the slot pane shows. Sends no MIDI."""
        if self.favorites is None:
            self.notify_status("no favourites database")
            return
        current = self.rating_filter or RatingFilter(stars=0, at_least=False)

        def apply(value):
            if value is None:
                return
            if value.stars == 0 and value.at_least:
                self.rating_filter = None
                self.notify_status("rating filter cleared")
            else:
                self.rating_filter = value
                if value.at_least:
                    self.notify_status(f"rating filter: at least {value.stars} star(s)")
                else:
                    self.notify_status(f"rating filter: exactly {value.stars} star(s)")
            self._refill_keeping_place()

        self.push_screen(RatingFilterScreen(current), apply)

    def action_cycle_favorites(self) -> None:
        """Step: all programs -> this bank's favourites -> every favourite.

        Always exactly three steps, even when a view is empty: skipping one
        to be helpful makes a keypress land somewhere different depending on
        what happens to be favourited.
        """
        if self.favorites is None:
            self.notify_status("no favourites database")
            return
        index = VIEW_CYCLE.index(self.view_mode)
        self.view_mode = VIEW_CYCLE[(index + 1) % len(VIEW_CYCLE)]
        self._refill_keeping_place()
        shown = len(self._current)
        if self.view_mode == VIEW_ALL:
            self.notify_status(VIEW_LABELS[self.view_mode])
        elif not shown:
            where = (
                "this bank" if self.view_mode == VIEW_BANK_FAVOURITES else "any bank"
            )
            self.notify_status(
                f"{VIEW_LABELS[self.view_mode]} - nothing favourited in {where} yet"
            )
        else:
            self.notify_status(f"{VIEW_LABELS[self.view_mode]} - {shown}")

    def _refill_keeping_place(self) -> None:
        table = self.query_one("#slot-table", DataTable)
        row = table.cursor_row or 0
        self._fill(self._current_bank)
        if self._current:
            table.move_cursor(row=min(row, len(self._current) - 1))

    def _fill(self, bank_id: str) -> None:
        table = self.query_one("#slot-table", DataTable)
        self._current_bank = bank_id
        if bank_id == "M":
            self._current = banks.slots("M")
            self._filling = True
            try:
                table.clear()
                for part in self._current:
                    table.add_row(
                        "",
                        part.display,
                        f"Part {part.number}",
                        "",
                        "",
                        "",
                        key=part.key,
                    )
            finally:
                self._filling = False
            self._detail(0)
            return
        self._current = self._visible(bank_id)
        # Only needed outside the all-favourites view, where every row
        # carries its own bank and the marker is looked up per row below.
        marked = (
            set()
            if self.view_mode == VIEW_ALL_FAVOURITES
            else self._favorite_keys(bank_id)
        )
        self._filling = True
        try:
            table.clear()
            for entry in self._current:
                name = self.catalog.display_name(entry.bank_id, entry.program_change)
                if self.catalog.differs(entry.bank_id, entry.program_change):
                    shown = f"[b]{name}[/b] [dim]*[/dim]"
                elif self.catalog.is_live(entry.bank_id, entry.program_change):
                    shown = f"[b]{name}[/b]"
                else:
                    shown = name
                here = (
                    self._favorite_keys(entry.bank_id)
                    if self.view_mode == VIEW_ALL_FAVOURITES
                    else marked
                )
                sel = banks.bank_select(entry)
                if sel is None:
                    pc = str(entry.program_change)
                    msb = lsb = "—"
                else:
                    msb, lsb, pc = (str(value) for value in sel)
                table.add_row(
                    "[b]♥[/b]" if entry.number in here else "",
                    entry.display,
                    shown,
                    pc,
                    msb,
                    lsb,
                    key=entry.key,
                )
        finally:
            self._filling = False
        self._detail(0)

    def _detail(self, row: int) -> None:
        if not self._current or row >= len(self._current):
            self.query_one("#detail", Static).update("")
            return
        entry = self._current[row]
        if entry.bank.id == "M":
            self.query_one("#detail", Static).update(
                f"[b]Multi part {entry.number}[/b]\n"
                "Live 16-part setup. Press Enter or m to edit it."
            )
            return
        name = self.catalog.display_name(entry.bank_id, entry.program_change)
        note = ""
        if entry.bank.id == "G":
            # The one place the two numbers differ, and the reason they are
            # separate attributes at all.
            note = (
                "   [dim]Bank G is numbered from 1 on the unit; the "
                "program change is one lower[/dim]"
            )
        sel = banks.bank_select(entry)
        if sel is None:
            route = f"Bare Program Change [b]{entry.program_change}[/b]"
        else:
            msb, lsb, pc = sel
            route = (
                f"Bank Select MSB [b]{msb}[/b] · LSB [b]{lsb}[/b] · "
                f"Program Change [b]{pc}[/b]"
            )
        self.query_one("#detail", Static).update(
            f"[b]{entry.bank.label} {entry.display}[/b]  {name}\n{route}{note}"
        )

    def notify_status(self, message: str, *, refused: bool = False) -> None:
        prefix = "[b]refused[/b] · " if refused else ""
        status = self.query_one("#status", Static)
        status.update(prefix + message)
        if refused:
            status.add_class("refused")
        else:
            status.remove_class("refused")

    # --- navigation ---------------------------------------------------------

    def on_data_table_row_highlighted(self, event) -> None:
        if self._filling:
            return
        if event.data_table.id == "bank-table":
            row = event.cursor_row
            if 0 <= row < len(self._bank_ids):
                self._fill(self._bank_ids[row])
        elif event.data_table.id == "slot-table":
            self._detail(event.cursor_row)

    def on_data_table_row_selected(self, event) -> None:
        """Enter on a slot. It arrives here, not as a binding."""
        if event.data_table.id == "slot-table":
            if self._current_bank == "M":
                self.action_multi()
            else:
                self.action_select()

    def action_switch_pane(self) -> None:
        left = self.query_one("#bank-table", DataTable)
        right = self.query_one("#slot-table", DataTable)
        (right if left.has_focus else left).focus()

    # --- operations ---------------------------------------------------------

    def action_select(self) -> None:
        table = self.query_one("#slot-table", DataTable)
        row = table.cursor_row
        if not 0 <= row < len(self._current):
            return
        if self._current_bank == "M":
            self.action_multi()
            return
        if self._busy:
            self.notify_status("busy", refused=True)
            return
        # Claim the exchange before spawning the worker: the claim must be
        # taken on the main thread before the worker is spawned to maintain
        # the double-press race guarantee.
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._select_worker(self._current[row])

    @work(thread=True)
    def _select_worker(self, entry: banks.Slot) -> None:
        """**MIDI only.** The caller claimed the exchange; this frees it."""
        try:
            with self._busy_gate, self._lock:
                self.device.select(entry)
        except Exception as exc:
            self.call_from_thread(self.notify_status, f"select: {exc}", refused=True)
            return
        finally:
            self._exchange.release()
        self.call_from_thread(
            self.notify_status,
            f"program change {entry.program_change} sent — selects "
            f"{entry} if the unit is already on {entry.bank.label}",
        )

    def action_read_names(self) -> None:
        if self._starting:
            # Not "busy": the startup read is doing exactly this, for
            # every bank, and a second bulk request on top of it is the
            # back-to-back traffic that draws "data format error".
            self.notify_status(
                "the startup read is already asking the unit (silent); "
                "press r again once it finishes",
                refused=True,
            )
            return
        if self._busy:
            self.notify_status("busy", refused=True)
            return
        if self._current_bank == "G":
            self.notify_status(
                "Bank G is read-only General MIDI and the X5D offers no "
                "dump for it; its names are the standard GM set",
                refused=True,
            )
            return
        # Claim the exchange before spawning the worker: the claim must be
        # taken on the main thread before the worker is spawned to maintain
        # the double-press race guarantee.
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._read_worker(self._current_bank)

    @work(thread=True)
    def _read_worker(self, bank_id: str) -> None:
        """**MIDI only** -- the catalog is updated on the main thread.

        The caller claimed the exchange; this frees it.
        """
        try:
            self.call_from_thread(
                self.notify_status,
                f"asking for all of {bank_id} in one message (silent)...",
            )
            with self._busy_gate, self._lock:
                names = self.device.read_bank_names(bank_id)
        except Exception as exc:
            self.call_from_thread(self.notify_status, f"read: {exc}", refused=True)
            return
        finally:
            self._exchange.release()
        self.call_from_thread(self._adopt, bank_id, names)

    def _adopt(self, bank_id: str, names: Dict[int, str]) -> None:
        """Take names just read off the unit, and write them out.

        The single place live names enter the app, so the startup read and
        the `r` key cannot drift apart in what they do with them. Main
        thread: it repaints tables and touches the disk.
        """
        for program_change, name in names.items():
            self.catalog.set_live_name(bank_id, program_change, name)
        # Before the fill, so the '*' decision is already made: check_staleness
        # is what decides whether differs() reports anything at all, and a
        # table filled before that would paint a hundred marks it is about to
        # retract.
        staleness = self.catalog.check_staleness(
            bank_id, bank_size=banks.bank(bank_id).count
        )
        if bank_id == self._current_bank:
            self._fill(bank_id)
        self._save_live()
        detail = staleness.describe() if staleness.different else ""
        self.notify_status(
            f"read {len(names)} names from {bank_id}"
            + (f"; {detail}" if detail else "")
        )

    def _save_live(self) -> None:
        """Cache the names for next time. Best-effort, and quiet about it.

        This is a cache of what the unit said, not the user's own work --
        unlike the favourites database, which is never written from here.
        The shared writer swallows an unwritable path on purpose: the names
        are on screen either way, and being unable to write them out must
        not cost the user the names they just read.
        """
        if self._live_path is None:
            return
        flat = livenames.names_from_snapshot(self.catalog.live_snapshot())
        livenames.save(flat, self._live_path)

    def action_search(self) -> None:
        def done(result) -> None:
            if result is None:
                return
            needle, _fields = result
            if not needle:
                return
            hits = self.catalog.search(needle)
            if not hits:
                self.notify_status(f"nothing matching {needle!r}")
                return
            lines = [f"{len(hits)} match(es) for {needle!r}", ""]
            for bank_id, program_change, name in hits[:400]:
                try:
                    entry = banks.slot(bank_id, program_change)
                except LookupError:
                    continue
                lines.append(
                    f"{entry.display:<6} {name:<12} PC {entry.program_change:>3}"
                )
            if len(hits) > 400:
                lines.append(f"... and {len(hits) - 400} more")
            self.push_screen(ReportScreen("Search", "\n".join(lines)))

        self.push_screen(SearchScreen("Search names:", fields={"names": True}), done)

    def action_device_info(self) -> None:
        self._info_worker()

    @work(thread=True)
    def _info_worker(self) -> None:
        """**MIDI only** -- the report is built on the main thread."""
        try:
            with self._lock:
                fields = self.device.identify()
        except Exception as exc:
            self.call_from_thread(self.notify_status, f"device: {exc}", refused=True)
            return
        self.call_from_thread(self._show_info, fields)

    def _show_info(self, fields) -> None:
        lines = [f"connection      {self.device.description}", ""]
        if fields:
            lines.append(
                f"manufacturer    {fields['manufacturer']:#04x}"
                + ("  (Korg)" if fields["is_korg"] else "")
            )
            lines.append(
                f"family          {fields['family']}"
                + ("  (X5 family)" if fields["is_x5_family"] else "")
            )
            lines.append(f"global channel  {fields['channel'] + 1}")
            lines.append("")
            lines.append("The global channel comes from the unit. Every")
            lines.append("System Exclusive request is answered only on it.")
        else:
            lines.append("nothing answered an Identity Request")
        lines.append("")
        lines.append(
            f"catalog         {len(self.catalog)} names"
            + (f" from {self.catalog.source}" if self.catalog.source else "")
        )
        read_banks = [b for b in banks.bank_ids() if self.catalog.has_live(b)]
        lines.append(
            f"names from unit {', '.join(read_banks) if read_banks else 'none yet'}"
            f"  (startup read: {self._startup_read})"
        )
        stale = [b for b in banks.bank_ids() if self.catalog.is_stale(b)]
        if stale:
            lines.append("")
            lines.append(f"stale catalog   {', '.join(stale)}")
            lines.append("")
            lines.append("The printed list disagrees with the unit about")
            lines.append("most of that bank, so it was built from some other")
            lines.append("dump and the per-row '*' is off there. On a user")
            lines.append("bank the unit is the instrument; the catalog is")
            lines.append("only a note of what it looked like once.")
        lines.append("")
        lines.append("Names read from a unit are cached, so the next start")
        lines.append("has them before it has asked the unit anything. A name")
        lines.append("that arrived from the cache is not marked as having")
        lines.append("been read just now; the startup read says which it was.")
        self.push_screen(ReportScreen("Device", "\n".join(lines)))

    def action_help(self) -> None:
        self.push_screen(ReportScreen("x5ded", f"{build_line()}\n\n{_HELP}"))

    def action_open_library(self) -> None:
        """Open the persistent sysex library browser."""
        from x5ded.syxdbui import build_library_screen

        self.push_screen(build_library_screen(self))

    def library_send(self, source_bank: Any, screen: Any = None) -> None:
        """Hand a prepared library SourceBank to the existing import plan.

        Builds an :class:`x5.importing.ImportPlan` via
        ``importing.plan_selected`` (one pair per row: ordinal → slot) and
        hands it to :meth:`_prepare_import_plan`, so the destination backup,
        ``WriteConfirmScreen`` confirmation, ``_import_worker`` write with
        read-back verify, undo entries and the names update are exactly the
        import path's.  No second writer is introduced.
        """
        if source_bank is None:
            message = "send is not wired"
            if screen is not None:
                with contextlib.suppress(AttributeError):
                    screen._say(message, refused=True)
            self.notify_status(message, refused=True)
            return
        if not self._write_gate.armed:
            message = self._write_gate.refuse("the send")
            if screen is not None:
                with contextlib.suppress(AttributeError):
                    screen._say(message, refused=True)
            self.notify_status(message, refused=True)
            return
        from x5 import importing

        rows = list(getattr(source_bank, "records", ()))
        pairs: list[tuple[int, int]] = []
        for ordinal, record in enumerate(rows):
            slot = getattr(record, "slot", None)
            if (
                isinstance(slot, bool)
                or not isinstance(slot, int)
                or not (0 <= slot <= 99)
            ):
                slot = ordinal
            pairs.append((ordinal, slot))
        try:
            plan = importing.plan_selected(source_bank, pairs)
        except Exception as exc:
            self.notify_status(f"send: {exc}", refused=True)
            return
        self._prepare_import_plan(plan)

    def action_toggle_write_gate(self) -> None:
        self._write_gate.toggle()
        self.notify_status(self._write_gate.describe())

    def action_scan_device(self) -> None:
        """Read Bank A and the Combinations in one silent pass.

        Bank G is read-only General MIDI and has no dump, so it is skipped.
        A second `S` stops at the next bank boundary. The demo is refused:
        its names are invented, and scanning it would write fiction into the
        live cache.
        """
        if self._scanning:
            self._scan_cancel.set()
            self.notify_status("stopping the scan after the current bank", refused=True)
            return
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        if self._live_path is None:
            self.notify_status(
                "this is the demo -- it invents its names, and scanning "
                "it would write fiction into the live cache. Nothing has "
                "been sent.",
                refused=True,
            )
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._scan_cancel.clear()
        self._scanning = True
        self.push_screen(ScanScreen(self._scan_cancel))
        self._scan_worker(["A", "C"])

    @work(thread=True)
    def _scan_worker(self, bank_ids: List[str]) -> None:
        """**MIDI only** -- read each bank, then hand the names to the app.

        A read already in flight is not interrupted: the cancel flag is
        checked between banks, so cancelling stops at the next boundary and
        never leaves a half-read bank behind. The names come back through
        the device, the adopting and the saving are the main thread's.
        """
        done = 0
        total = len(bank_ids)
        try:
            for bank_id in bank_ids:
                if self._scan_cancel.is_set():
                    break

                try:
                    with self._busy_gate, self._lock:
                        names = self.device.read_bank_names(bank_id)
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status, f"scan {bank_id}: {exc}", refused=True
                    )
                    continue
                self.call_from_thread(self._adopt, bank_id, names)
                self.call_from_thread(self._scan_progress, f"scanned {bank_id}")
                done += 1
        finally:
            self._exchange.release()
            self.call_from_thread(self._scan_done, done, total)

    def _scan_progress(self, line: str) -> None:
        """Main thread. Show the running bank, if its screen is up.

        The worker starts and the screen is pushed in the same breath, so
        the first report can outrun the mount; set_progress keeps the line
        itself and this only reaches it when it exists.
        """
        screen = self.screen
        if screen and isinstance(screen, ScanScreen):
            screen.set_progress(line)

    def _scan_done(self, done: int, total: int) -> None:
        """Main thread. Pop the ScanScreen and report what was done."""
        self._scanning = False
        screen = self.screen
        if screen and isinstance(screen, ScanScreen):
            self.pop_screen()
        if done:
            self.notify_status(f"scanned {done} of {total} bank(s)")
        else:
            self.notify_status("scan stopped")

    # --- empty-catalog offer ----------------------------------------------------

    def _maybe_offer_scan(self) -> None:
        """Ask to scan, once, when there is no catalog at all.

        Only when there is *nothing*: a catalog that knows any bank means
        the browser is usable and a modal would be an interruption. The
        demo is skipped because its names are invented -- scanning it would
        write fiction into the real catalog -- and a test that presses keys
        before the timer fires must not have a screen land on them, which is
        why `_busy` is checked too.
        """
        if (
            self._live_path is None
            or self.catalog
            or self._has_cached_names()
            or self._busy
            or self._starting
            or self._scanning
            or self._scan_offer_dismissed
        ):
            return
        self.push_screen(ScanOfferScreen(SCAN_OFFER), self._scan_offer_answered)

    def _scan_offer_answered(self, answer: str | None) -> None:
        """Act on the offer's three answers.

        Only "never" is remembered. Escape and the "Not now" button arrive
        as "later", and a key pressed to make a dialog go away must not
        quietly change a preference -- hence the three-way answer rather
        than a yes/no.
        """
        if answer == "never":
            self._scan_offer_dismissed = True
            if self._config_path is not None:
                cfg.save_scan_offer_dismissed(True, self._config_path)
            return
        if answer == "scan":
            self.action_scan_device()
        # "later" and a bare dismissal change nothing.

    def action_rename(self) -> None:
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        entry = self._cursor_entry()
        if entry is None:
            return
        if entry.bank.id == "G":
            self.notify_status("Bank G is read-only General MIDI", refused=True)
            return
        current = self.catalog.display_name(entry.bank_id, entry.program_change) or ""
        self.push_screen(
            PromptScreen("New name:", current),
            lambda name: self._rename_name_chosen(entry, current, name),
        )

    def _rename_name_chosen(self, entry, current: str, name: Optional[str]) -> None:
        if name is None:
            return
        name = str(name)
        if not name or name == current:
            return
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._rename_read_worker(entry, name)

    @work(thread=True)
    def _rename_read_worker(self, entry, name: str) -> None:
        """**MIDI only.** Read the record to confirm the slot is reachable."""
        try:
            with self._busy_gate, self._lock:
                dump = self.device.read_bank_dump(entry.bank_id)
                _ = dump.records[entry.program_change]
        except Exception as exc:
            self.call_from_thread(self.notify_status, f"rename: {exc}", refused=True)
            return
        finally:
            self._exchange.release()
        plan = WritePlan(
            kind="program" if entry.bank.kind == "program" else "combination",
            target=entry.display,
            summary=f"rename to {name!r}",
            backup_path="will be taken on confirm",
        )
        self.call_from_thread(self._rename_open_confirm, entry, name, plan)

    def _rename_open_confirm(self, entry, name: str, plan: WritePlan) -> None:
        self.push_screen(
            WriteConfirmScreen(plan),
            lambda ok: self._rename_confirmed(entry, name, ok),
        )

    def _rename_confirmed(
        self,
        entry,
        name: str,
        ok: Optional[bool],
    ) -> None:
        if not ok:
            return
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._rename_worker(entry, name)

    @work(thread=True)
    def _rename_worker(
        self,
        entry,
        name: str,
    ) -> None:
        try:
            with self._busy_gate, self._lock:
                dump = self.device.read_bank_dump(entry.bank_id)
                record = bytearray(dump.records[entry.program_change])
                original_record = bytes(record)
                record[: m.NAME_LEN] = m.encode_name(name)
                new_record = bytes(record)
                try:
                    writeflow.backup_slot(self.device, entry.bank_id, entry.number)
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status, f"rename: {exc}", refused=True
                    )
                    return
                try:
                    if entry.bank.kind == "program":
                        self.device.write_program_record(
                            new_record, entry.program_change
                        )
                    else:
                        self.device.write_combination_record(
                            new_record, entry.program_change
                        )
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status, f"rename: {exc}", refused=True
                    )
                    return
            self.call_from_thread(self._rename_done, entry, name, original_record)
        finally:
            self._exchange.release()

    def _rename_done(self, entry, name: str, original_record: bytes) -> None:
        self.catalog.set_live_name(entry.bank_id, entry.program_change, name)
        self._save_live()
        self._refill_keeping_place()
        self._record_write(
            "program" if entry.bank.kind == "program" else "combination",
            entry.program_change,
            original_record,
            mode=(m.Mode.PROGRAM if entry.bank.id == "A" else m.Mode.COMBINATION),
        )
        self.notify_status(f"renamed {entry.display} to {name!r}")

    def action_backup(self) -> None:
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        if self._current_bank == "M":
            self.notify_status(
                "the Multi view is live and is not a stored bank", refused=True
            )
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._backup_worker()

    @work(thread=True)
    def _backup_worker(self) -> None:
        try:
            try:
                with self._busy_gate, self._lock:
                    path = writeflow.backup_bank(self.device, self._current_bank)
            except Exception as exc:
                self.call_from_thread(
                    self.notify_status, f"backup: {exc}", refused=True
                )
                return
            self.call_from_thread(self._backup_done, path)
        finally:
            self._exchange.release()

    def _backup_done(self, path: str) -> None:
        self.push_screen(
            ReportScreen("Backup", f"Saved the current bank to:\n\n{path}")
        )
        self.notify_status("backup saved")

    # --- transfer (export / backup / import / restore) ----------------------

    def _default_export_path(self, suffix: str = ".syx") -> str:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        name = f"x5ded-export-{stamp}{suffix}"
        return os.path.join(os.path.expanduser("~/temp/x5ded-exports"), name)

    def _default_full_backup_path(self) -> str:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        return os.path.join(
            os.path.expanduser("~/temp/x5ded-exports"),
            f"x5ded-full-{stamp}.syx",
        )

    def action_export(self) -> None:  # noqa: C901
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return

        def on_choice(choice):  # noqa: C901
            if choice is None:
                return
            labels = ["Selected slot", "Favourites", "Current bank"]
            kind = labels[choice]
            targets: list[tuple[str, int]] = []
            bank_id: str | None = None
            mode = "selected"
            if kind == "Selected slot":
                entry = self._cursor_entry()
                if entry is None or entry.bank_id not in ("A", "C"):
                    self.notify_status("select an A or C slot first", refused=True)
                    return
                targets = [(entry.bank_id, entry.program_change)]
            elif kind == "Favourites":
                for bid in ("A", "C"):
                    for pc in sorted(self._favorite_keys(bid)):
                        targets.append((bid, pc))
                if not targets:
                    self.notify_status(
                        "no active favourites in Bank A or C", refused=True
                    )
                    return
            else:
                if self._current_bank not in ("A", "C"):
                    self.notify_status("current bank must be A or C", refused=True)
                    return
                bank_id = self._current_bank
                mode = "bank"

            path_default = self._default_export_path()

            def on_path(path):
                if not path:
                    return
                if not self._exchange.acquire(blocking=False):
                    self.notify_status("busy", refused=True)
                    return
                self._export_worker(mode, targets, bank_id, path)

            self.push_screen(PromptScreen("Export path:", path_default), on_path)

        self.push_screen(
            ChoiceScreen("Export", ["Selected slot", "Favourites", "Current bank"]),
            on_choice,
        )

    @work(thread=True)
    def _export_worker(self, mode: str, targets, bank_id, path: str) -> None:
        from x5 import exporting

        try:
            with self._busy_gate, self._lock:
                if mode == "bank":
                    result = exporting.export_bank(self.device, bank_id, path)
                else:
                    result = exporting.export_selected(self.device, list(targets), path)
            self.call_from_thread(self._export_done, result)
        except Exception as exc:
            self.call_from_thread(self.notify_status, f"export: {exc}", refused=True)
        finally:
            self._exchange.release()

    def _export_done(self, result) -> None:
        self.push_screen(
            ReportScreen(
                "Export",
                f"Exported {result.count} record(s) to:\n\n{result.path}",
            )
        )
        self.notify_status("export saved")

    def _transfer_failed(self, message: str) -> None:
        if isinstance(self.screen, LoadingScreen):
            self.pop_screen()
        self.notify_status(message, refused=True)

    def action_full_backup(self) -> None:
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        default_path = self._default_full_backup_path()

        def on_path(path):
            if not path:
                return
            if not self._exchange.acquire(blocking=False):
                self.notify_status("busy", refused=True)
                return
            self._full_backup_worker(path)

        self.push_screen(PromptScreen("Full backup path:", default_path), on_path)

    @work(thread=True)
    def _full_backup_worker(self, path: str) -> None:
        from x5 import fullbackup

        try:
            with self._busy_gate, self._lock:
                result = fullbackup.backup_device(self.device, path)
            self.call_from_thread(self._full_backup_done, result)
        except Exception as exc:
            self.call_from_thread(
                self.notify_status, f"full backup: {exc}", refused=True
            )
        finally:
            self._exchange.release()

    def _full_backup_done(self, result) -> None:
        self.push_screen(
            ReportScreen(
                "Full backup",
                f"Saved {result.programs} programs, {result.combinations} "
                f"combinations, multi={result.multi}, global={result.global_} to:\n\n"
                f"{result.path}",
            )
        )
        self.notify_status("full backup saved")

    def action_import_library(self) -> None:  # noqa: C901
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return

        def on_file(path):
            if not path:
                return
            from x5 import sysex

            try:
                library = sysex.read_library(path)
            except Exception as exc:
                self.notify_status(f"import: {exc}", refused=True)
                return

            def on_choice(choice):
                if choice is None:
                    return
                if choice == 0:
                    # whole bank
                    banks_list = list(library.banks)
                    if len(banks_list) == 1:
                        self._import_whole_bank(library, 0)
                    else:
                        labels = [
                            f"{b.index}: {b.label} ({b.kind}) {len(b.records)} records"
                            for b in banks_list
                        ]

                        def on_bank(bchoice):
                            if bchoice is None:
                                return
                            self._import_whole_bank(library, bchoice)

                        self.push_screen(ChoiceScreen("Source bank", labels), on_bank)
                elif choice == 1:
                    self._import_selected_flow(library)
                else:
                    self._import_append_flow(library)

            self.push_screen(
                ChoiceScreen(
                    "Import", ["Whole bank", "Selected records", "Append free slots"]
                ),
                on_choice,
            )

        self.push_screen(FilePickerScreen(), on_file)

    def _import_whole_bank(self, library, bank_index: int) -> None:
        from x5 import importing

        if bank_index < 0 or bank_index >= len(library.banks):
            self.notify_status("invalid source bank", refused=True)
            return
        bank = library.banks[bank_index]
        if bank.kind == "combination":
            programs = self._first_program_bank(library)
            if programs is not None:
                pairs = [
                    (i, rec.slot if rec.slot is not None else i)
                    for i, rec in enumerate(bank.records)
                ]
                self._import_mapping_chosen(library, bank, pairs)
                return
        try:
            plan = importing.plan_bank(bank)
        except Exception as exc:
            self.notify_status(f"import: {exc}", refused=True)
            return
        self._prepare_import_plan(plan)

    @staticmethod
    def _first_program_bank(library):
        return next((b for b in library.banks if b.kind == "program"), None)

    def _import_selected_flow(self, library) -> None:
        banks_list = list(library.banks)
        if len(banks_list) == 1:
            self._import_selected_mapping(library, 0)
        else:
            labels = [
                f"{b.index}: {b.label} ({b.kind}) {len(b.records)} records"
                for b in banks_list
            ]

            def on_bank(bchoice):
                if bchoice is None:
                    return
                self._import_selected_mapping(library, bchoice)

            self.push_screen(ChoiceScreen("Source bank", labels), on_bank)

    def _import_selected_mapping(self, library, bank_index: int) -> None:
        if not 0 <= bank_index < len(library.banks):
            self.notify_status("invalid source bank", refused=True)
            return
        bank = library.banks[bank_index]
        if not bank.records:
            self.notify_status("source bank contains no records", refused=True)
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self.push_screen(LoadingScreen("Reading destination slots..."))
        self._import_mapping_worker(library, bank)

    @work(thread=True)
    def _import_mapping_worker(self, library, bank) -> None:
        from x5 import importing

        try:
            with self._busy_gate, self._lock:
                dest_id = importing.destination_bank(bank.kind)
                targets = [
                    bytes(record)
                    for record in self.device.read_bank_dump(dest_id).records
                ]
            self.call_from_thread(self._import_mapping_ready, library, bank, targets)
        except Exception as exc:
            self.call_from_thread(self._transfer_failed, f"import: {exc}")
        finally:
            self._exchange.release()

    def _import_mapping_ready(self, library, bank, targets) -> None:
        if isinstance(self.screen, LoadingScreen):
            self.pop_screen()
        title = f"Assign {bank.kind}s"
        self.push_screen(
            ImportMappingScreen(bank, targets, title=title),
            lambda pairs: self._import_mapping_chosen(library, bank, pairs),
        )

    def _import_mapping_chosen(self, library, bank, pairs) -> None:
        if not pairs:
            return
        from x5 import importing

        programs = (
            self._first_program_bank(library) if bank.kind == "combination" else None
        )
        if programs is not None:
            refs: set[int] = set()
            for source_ordinal, _target in pairs:
                record = bank.records[source_ordinal].record
                refs.update(importing.combination_program_slots(record))
            if refs:
                labels = [
                    f"Import the {len(refs)} referenced Bank A program(s) too",
                    "Import only the Combination(s)",
                ]

                def on_program_choice(choice):
                    if choice is None:
                        return
                    if choice == 1:
                        self._finish_selected_plan(bank, pairs)
                    else:
                        self._ask_program_placement(bank, pairs, programs)

                self.push_screen(
                    ChoiceScreen("Combination import: referenced programs", labels),
                    on_program_choice,
                )
                return
        self._finish_selected_plan(bank, pairs)

    def _ask_program_placement(self, bank, pairs, programs) -> None:
        labels = [
            "Keep the source Bank A slots",
            "Move referenced programs to free Bank A slots (defragment)",
        ]

        def on_placement(choice):
            if choice is None:
                return
            self._build_combined_plan(
                bank,
                pairs,
                programs,
                "keep" if choice == 0 else "free",
            )

        self.push_screen(ChoiceScreen("Program destinations", labels), on_placement)

    def _finish_selected_plan(self, bank, pairs) -> None:
        from x5 import importing

        try:
            plan = importing.plan_selected(bank, pairs)
        except Exception as exc:
            self.notify_status(f"import: {exc}", refused=True)
            return
        self._prepare_import_plan(plan)

    def _build_combined_plan(self, bank, pairs, programs, placement: str) -> None:
        from x5 import importing

        if placement == "keep":
            try:
                plan = importing.plan_combination_selection(
                    bank,
                    programs,
                    pairs,
                    import_programs=True,
                    placement="keep",
                )
            except Exception as exc:
                self.notify_status(f"import: {exc}", refused=True)
                return
            self._prepare_import_plan(plan)
            return

        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self.push_screen(LoadingScreen("Finding free Bank A slots..."))
        self._combined_free_worker(bank, pairs, programs)

    @work(thread=True)
    def _combined_free_worker(self, bank, pairs, programs) -> None:
        from x5 import importing

        plan = None
        failure = None
        try:
            with self._busy_gate, self._lock:
                dest = [
                    bytes(record) for record in self.device.read_bank_dump("A").records
                ]
                plan = importing.plan_combination_selection(
                    bank,
                    programs,
                    pairs,
                    dest,
                    import_programs=True,
                    placement="free",
                )
        except Exception as exc:
            failure = exc
        finally:
            self._exchange.release()
        if failure is not None:
            self.call_from_thread(self._transfer_failed, f"import: {failure}")
        elif plan is not None:
            self.call_from_thread(self._prepare_import_plan, plan)

    def _import_append_flow(self, library) -> None:
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self.push_screen(LoadingScreen("Reading destination banks..."))
        self._import_append_prepare_worker(library)

    @work(thread=True)
    def _import_append_prepare_worker(self, library) -> None:
        from x5 import importing

        try:
            with self._busy_gate, self._lock:
                dest_records = {}
                needed_kinds = {b.kind for b in library.banks}
                for kind in needed_kinds:
                    dest_id = importing.destination_bank(kind)
                    dest_records[dest_id] = [
                        bytes(r) for r in self.device.read_bank_dump(dest_id).records
                    ]
                plan = importing.plan_append(library, dest_records, cut=False)
                # fill old names
                dest_ids = {importing.destination_bank(s.kind) for s in plan.steps}
                dumps_by_dest = {
                    d: [bytes(r) for r in self.device.read_bank_dump(d).records]
                    for d in dest_ids
                    if d not in dest_records
                }
                # merge
                for d in dest_ids:
                    if d not in dumps_by_dest:
                        dumps_by_dest[d] = dest_records.get(d, [])
                new_steps = []
                overwrites = []
                for step in plan.steps:
                    dest_id = importing.destination_bank(step.kind)
                    records = dumps_by_dest[dest_id]
                    old = None
                    if 0 <= step.target < len(records):
                        from x5 import dumps as _dumps

                        old = _dumps.program_name(records[step.target]).strip()
                    new_step = dataclasses.replace(step, old_name=old)
                    new_steps.append(new_step)
                    overwrites.append(
                        f"overwrite {dest_id}{step.target:02d}"
                        + (f" ({old})" if old else "")
                        + f" with {step.source_label}"
                    )
                plan = dataclasses.replace(
                    plan, steps=tuple(new_steps), overwrites=tuple(overwrites)
                )
                plan = self._check_combination_dependencies(plan)
            self.call_from_thread(self._import_plan_prepared, plan)
        except Exception as exc:
            self.call_from_thread(self._transfer_failed, f"import: {exc}")
        finally:
            self._exchange.release()

    def _prepare_import_plan(self, plan) -> None:
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self.push_screen(LoadingScreen("Reading destination bank..."))
        self._import_prepare_worker(plan)

    @work(thread=True)
    def _import_prepare_worker(self, plan) -> None:
        from x5 import importing

        try:
            with self._busy_gate, self._lock:
                dest_ids = {importing.destination_bank(s.kind) for s in plan.steps}
                dumps_by_dest = {
                    d: [bytes(r) for r in self.device.read_bank_dump(d).records]
                    for d in dest_ids
                }
                new_steps = []
                overwrites = []
                for step in plan.steps:
                    dest_id = importing.destination_bank(step.kind)
                    records = dumps_by_dest[dest_id]
                    old = None
                    if 0 <= step.target < len(records):
                        from x5 import dumps as _dumps

                        old = _dumps.program_name(records[step.target]).strip()
                    new_step = dataclasses.replace(step, old_name=old)
                    new_steps.append(new_step)
                    overwrites.append(
                        f"overwrite {dest_id}{step.target:02d}"
                        + (f" ({old})" if old else "")
                        + f" with {step.source_label}"
                    )
                plan = dataclasses.replace(
                    plan, steps=tuple(new_steps), overwrites=tuple(overwrites)
                )
                plan = self._check_combination_dependencies(plan)
            self.call_from_thread(self._import_plan_prepared, plan)
        except Exception as exc:
            self.call_from_thread(self._transfer_failed, f"import: {exc}")
        finally:
            self._exchange.release()

    @staticmethod
    def _plan_summary_with_overwrites(plan, *, limit: int = 8) -> str:
        summary = plan.summary()
        warnings = tuple(getattr(plan, "warnings", ()))
        overwrites = tuple(getattr(plan, "overwrites", ()))
        if not warnings and not overwrites:
            return summary
        lines = [summary]
        if warnings:
            lines.append("Combination dependency warning:")
            lines.extend(warnings[:4])
            if len(warnings) > 4:
                lines.append(f"… and {len(warnings) - 4} more warning(s)")
        if overwrites:
            lines.extend(overwrites[:limit])
            remaining = len(overwrites) - min(len(overwrites), limit)
            if remaining > 0:
                lines.append(f"… and {remaining} more overwrite(s)")
        return "\n".join(lines)

    def _check_combination_dependencies(self, plan):
        from x5 import importing

        if not any(step.kind == "program" for step in plan.steps):
            return plan
        dump = self.device.read_bank_dump("C")
        return importing.with_combination_warnings(plan, dump.records)

    def _import_plan_prepared(self, plan) -> None:
        if isinstance(self.screen, LoadingScreen):
            self.pop_screen()
        from x5ded.writeui import WritePlan

        def on_confirm(ok):
            if not ok:
                self.notify_status("import cancelled")
                return
            if not self._write_gate.armed:
                self.notify_status("write gate is locked", refused=True)
                return
            if not self._exchange.acquire(blocking=False):
                self.notify_status("busy", refused=True)
                return
            self._import_worker(plan)

        wp = WritePlan(
            kind="import",
            target="unit",
            summary=self._plan_summary_with_overwrites(plan),
            backup_path="auto",
        )
        self.push_screen(WriteConfirmScreen(wp), on_confirm)

    @work(thread=True)
    def _import_worker(self, plan) -> None:
        from x5 import importing, writeflow

        backups = {}
        originals = []
        try:
            with self._busy_gate, self._lock:
                dest_ids = {importing.destination_bank(s.kind) for s in plan.steps}
                originals_by_dest = {
                    d: [bytes(r) for r in self.device.read_bank_dump(d).records]
                    for d in dest_ids
                }
                backups = {}
                for d in dest_ids:
                    backups[d] = writeflow.backup_bank(self.device, d)
                originals = []
                for step in plan.steps:
                    dest_id = importing.destination_bank(step.kind)
                    recs = originals_by_dest[dest_id]
                    original = (
                        recs[step.target] if 0 <= step.target < len(recs) else b""
                    )
                    # Record the original before attempting the write: the
                    # unit may already hold the new bytes even if read-back
                    # verification refuses, and restoring the original is a
                    # no-op if nothing landed.
                    originals.append((step.kind, step.target, original))
                    if step.kind == "program":
                        self.device.write_program_record(step.record, step.target)
                    else:
                        self.device.write_combination_record(step.record, step.target)
            self.call_from_thread(
                self._import_done, plan, len(plan.steps), backups, originals
            )
        except Exception as exc:
            self.call_from_thread(self._import_failed, plan, exc, backups, originals)
        finally:
            self._exchange.release()

    def _clear_plan_favorites(self, plan, *, only=None) -> int:
        """Un-favourite slots whose stored content this plan replaced."""
        if self.favorites is None:
            return 0
        cleared = 0
        for step in plan.steps:
            key = (step.kind, step.target)
            if only is not None and key not in only:
                continue
            bank_id = "A" if step.kind == "program" else "C"
            if self.favorites.remove(bank_id, step.target):
                cleared += 1
        return cleared

    def _clear_bank_favorites(self, bank_id: str) -> int:
        if self.favorites is None:
            return 0
        cleared = 0
        for number in list(self.favorites.keys_for_bank(bank_id)):
            if self.favorites.remove(bank_id, number):
                cleared += 1
        return cleared

    def _apply_plan_names(self, plan, *, only=None) -> None:
        """Show imported names immediately, without a fresh bank read."""
        if self.catalog is None:
            return
        changed = False
        for step in plan.steps:
            key = (step.kind, step.target)
            if only is not None and key not in only:
                continue
            bank_id = "A" if step.kind == "program" else "C"
            name = m.decode_name(step.record[: m.NAME_LEN]).strip()
            if not name:
                continue
            self.catalog.set_live_name(bank_id, step.target, name)
            changed = True
        if changed:
            self._save_live()

    def _import_done(self, plan, count, backups, originals) -> None:
        from x5 import messages as m

        for kind, target, original in originals:
            mode = m.Mode.PROGRAM if kind == "program" else m.Mode.COMBINATION
            self._record_write(kind, target, original, mode=mode)
        self._apply_plan_names(plan)
        cleared = self._clear_plan_favorites(plan)
        self._refill_keeping_place()
        backup_str = ", ".join(f"{k}={v}" for k, v in backups.items())
        msg = f"imported {count} record(s); backups: {backup_str}"
        if cleared:
            msg += f"; cleared {cleared} favourite mark(s)"
        self.notify_status(msg)

    def _import_failed(self, plan, exc, backups, originals) -> None:
        from x5 import messages as m

        for kind, target, original in originals:
            mode = m.Mode.PROGRAM if kind == "program" else m.Mode.COMBINATION
            self._record_write(kind, target, original, mode=mode)
        self._apply_plan_names(
            plan, only={(kind, target) for kind, target, _ in originals}
        )
        cleared = self._clear_plan_favorites(
            plan, only={(kind, target) for kind, target, _ in originals}
        )
        self._refill_keeping_place()
        backup_str = ", ".join(f"{k}={v}" for k, v in (backups or {}).items())
        msg = f"import failed at step {len(originals) or 1}: {exc}"
        if cleared:
            msg += f"; cleared {cleared} favourite mark(s)"
        if backup_str:
            msg += f"; backups: {backup_str}"
        self.notify_status(msg, refused=True)

    def action_restore_full(self) -> None:
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return

        def on_file(path):
            if not path:
                return
            from x5 import importing, sysex

            try:
                library = sysex.read_library(path)
                plan = importing.plan_restore(library)
            except Exception as exc:
                self.notify_status(f"restore: {exc}", refused=True)
                return
            self._prepare_restore_plan(plan, library)

        self.push_screen(FilePickerScreen(), on_file)

    def _prepare_restore_plan(self, plan, library) -> None:
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self.push_screen(LoadingScreen("Reading destination banks..."))
        self._restore_prepare_worker(plan, library)

    @work(thread=True)
    def _restore_prepare_worker(self, plan, library) -> None:
        from x5 import importing

        try:
            with self._busy_gate, self._lock:
                dest_ids = {importing.destination_bank(s.kind) for s in plan.steps}
                dumps_by_dest = {
                    d: [bytes(r) for r in self.device.read_bank_dump(d).records]
                    for d in dest_ids
                }
                new_steps = []
                overwrites = []
                for step in plan.steps:
                    dest_id = importing.destination_bank(step.kind)
                    records = dumps_by_dest[dest_id]
                    old = None
                    if 0 <= step.target < len(records):
                        from x5 import dumps as _dumps

                        old = _dumps.program_name(records[step.target]).strip()
                    new_step = dataclasses.replace(step, old_name=old)
                    new_steps.append(new_step)
                    overwrites.append(
                        f"overwrite {dest_id}{step.target:02d}"
                        + (f" ({old})" if old else "")
                        + f" with {step.source_label}"
                    )
                plan = dataclasses.replace(
                    plan, steps=tuple(new_steps), overwrites=tuple(overwrites)
                )
            self.call_from_thread(self._restore_plan_prepared, plan, library)
        except Exception as exc:
            self.call_from_thread(self._transfer_failed, f"restore: {exc}")
        finally:
            self._exchange.release()

    def _restore_plan_prepared(self, plan, library) -> None:
        if isinstance(self.screen, LoadingScreen):
            self.pop_screen()
        from x5ded.writeui import WritePlan

        def on_confirm(ok):
            if not ok:
                self.notify_status("restore cancelled")
                return
            if not self._write_gate.armed:
                self.notify_status("write gate is locked", refused=True)
                return
            if not self._exchange.acquire(blocking=False):
                self.notify_status("busy", refused=True)
                return
            self._restore_worker(plan, library)

        wp = WritePlan(
            kind="restore",
            target="unit",
            summary=self._plan_summary_with_overwrites(plan),
            backup_path="auto",
        )
        self.push_screen(WriteConfirmScreen(wp), on_confirm)

    @work(thread=True)
    def _restore_worker(self, plan, library) -> None:
        from x5 import importing, writeflow

        backups = {}
        originals = []
        multi_messages = []
        global_warn = False
        try:
            with self._busy_gate, self._lock:
                dest_ids = {importing.destination_bank(s.kind) for s in plan.steps}
                originals_by_dest = {
                    d: [bytes(r) for r in self.device.read_bank_dump(d).records]
                    for d in dest_ids
                }
                backups = {}
                for d in dest_ids:
                    backups[d] = writeflow.backup_bank(self.device, d)
                originals = []
                for step in plan.steps:
                    dest_id = importing.destination_bank(step.kind)
                    recs = originals_by_dest[dest_id]
                    original = (
                        recs[step.target] if 0 <= step.target < len(recs) else b""
                    )
                    # Record the original before attempting the write: the
                    # unit may already hold the new bytes even if read-back
                    # verification refuses, and restoring the original is a
                    # no-op if nothing landed.
                    originals.append((step.kind, step.target, original))
                    if step.kind == "program":
                        self.device.write_program_record(step.record, step.target)
                    else:
                        self.device.write_combination_record(step.record, step.target)
                # load multi into edit buffer (0x68 only; 0x55 is backed up
                # but its write path is unverified, so it is not written)
                multi_messages = []
                if library.multi_exp is not None:
                    try:
                        self.device.write_multi_exp(library.multi_exp)
                        multi_messages.append("multi exp loaded into edit buffer")
                    except Exception as exc:
                        multi_messages.append(f"multi exp failed: {exc}")
                if library.multi_setup is not None:
                    multi_messages.append(
                        "0x55 multi setup present but not restored "
                        "(write path unverified)"
                    )
                global_warn = library.global_payload is not None
            self.call_from_thread(
                self._restore_done,
                plan,
                len(plan.steps),
                backups,
                originals,
                global_warn,
                multi_messages,
            )
        except Exception as exc:
            self.call_from_thread(self._restore_failed, plan, exc, backups, originals)
        finally:
            self._exchange.release()

    def _restore_done(  # noqa: PLR0917
        self, plan, count, backups, originals, global_warn, multi_messages
    ) -> None:
        from x5 import messages as m

        for kind, target, original in originals:
            mode = m.Mode.PROGRAM if kind == "program" else m.Mode.COMBINATION
            self._record_write(kind, target, original, mode=mode)
        self._apply_plan_names(plan)
        cleared = self._clear_plan_favorites(plan)
        self._refill_keeping_place()
        backup_str = ", ".join(f"{k}={v}" for k, v in backups.items())
        msg = f"restored {count} record(s); backups: {backup_str}"
        if cleared:
            msg += f"; cleared {cleared} favourite mark(s)"
        if multi_messages:
            msg += "; " + "; ".join(multi_messages)
        if global_warn:
            msg += "; warning: global settings present but not written"
        self.notify_status(msg)

    def _restore_failed(self, plan, exc, backups, originals) -> None:
        from x5 import messages as m

        for kind, target, original in originals:
            mode = m.Mode.PROGRAM if kind == "program" else m.Mode.COMBINATION
            self._record_write(kind, target, original, mode=mode)
        self._apply_plan_names(
            plan, only={(kind, target) for kind, target, _ in originals}
        )
        cleared = self._clear_plan_favorites(
            plan, only={(kind, target) for kind, target, _ in originals}
        )
        self._refill_keeping_place()
        backup_str = ", ".join(f"{k}={v}" for k, v in (backups or {}).items())
        msg = f"restore failed at step {len(originals) or 1}: {exc}"
        if cleared:
            msg += f"; cleared {cleared} favourite mark(s)"
        if backup_str:
            msg += f"; backups: {backup_str}"
        self.notify_status(msg, refused=True)

    def action_init_bank(self) -> None:
        """Initialise Bank A or the Combination bank from an Init template."""
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        bank_id = self._current_bank
        if bank_id not in ("A", "C"):
            entry = self._cursor_entry()
            bank_id = (
                entry.bank_id
                if entry is not None and entry.bank_id in ("A", "C")
                else bank_id
            )
        if bank_id not in ("A", "C"):
            self.notify_status("select Bank A or Combination first", refused=True)
            return
        self.push_screen(
            InitBankScreen(gate=self._write_gate, bank=bank_id),
            lambda confirmed: self._init_bank_confirmed(bank_id, confirmed),
        )

    @staticmethod
    def _init_kind(bank_id: str) -> str:
        return "program" if bank_id == "A" else "combination"

    @staticmethod
    def _init_label(bank_id: str) -> str:
        return "Bank A" if bank_id == "A" else "Combination bank"

    def _init_bank_confirmed(self, bank_id: str, confirmed: bool | None) -> None:
        if not confirmed:
            return
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self.push_screen(LoadingScreen("Finding the Init template..."))
        self._init_find_worker(bank_id)

    @work(thread=True)
    def _init_find_worker(self, bank_id: str) -> None:
        found = None
        failure = None
        try:
            with self._busy_gate, self._lock:
                dump = self.device.read_bank_dump(bank_id)
                found = initbank.find_template(dump.records, self._init_kind(bank_id))
        except Exception as exc:
            failure = exc
        finally:
            self._exchange.release()
        if failure is not None:
            self.call_from_thread(self._transfer_failed, f"init: {failure}")
        elif found is None:
            self.call_from_thread(self._init_template_missing, bank_id)
        else:
            slot, template = found
            self.call_from_thread(
                self._init_template_found,
                bank_id,
                template,
                f"{bank_id}{slot:02d}",
            )

    def _init_template_missing(self, bank_id: str) -> None:
        if isinstance(self.screen, LoadingScreen):
            self.pop_screen()
        names = "Init Voice" if bank_id == "A" else "Init Combi"
        label = self._init_label(bank_id)
        self.notify_status(
            f"no {names} template in {label}; choose a .syx with one",
            refused=True,
        )
        self.push_screen(
            FilePickerScreen(
                status_message=f"Choose a .syx/.sqs file containing {names}"
            ),
            lambda path: self._init_file_chosen(bank_id, path),
        )

    def _init_file_chosen(self, bank_id: str, path: str | None) -> None:
        if not path:
            return
        from x5 import sysex

        try:
            library = sysex.read_library(path)
            found = initbank.find_template_in_library(library, self._init_kind(bank_id))
        except Exception as exc:
            self.notify_status(f"init: {exc}", refused=True)
            return
        names = "Init Voice" if bank_id == "A" else "Init Combi"
        if found is None:
            self.notify_status(f"init: no {names} in {path}", refused=True)
            return
        slot, template = found
        self._start_init_from_template(bank_id, template, f"{path} record {slot}")

    def _init_template_found(self, bank_id: str, template: bytes, source: str) -> None:
        if isinstance(self.screen, LoadingScreen):
            self.pop_screen()
        self._start_init_from_template(bank_id, template, source)

    def _start_init_from_template(
        self, bank_id: str, template: bytes, source: str
    ) -> None:
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self.push_screen(LoadingScreen("Preparing the Init plan..."))
        self._init_prepare_worker(bank_id, template, source)

    @work(thread=True)
    def _init_prepare_worker(self, bank_id: str, template: bytes, source: str) -> None:
        from x5 import importing

        try:
            with self._busy_gate, self._lock:
                kind = self._init_kind(bank_id)
                plan = importing.plan_init(template, kind=kind, source_label=source)
                if kind == "program":
                    combos = self.device.read_bank_dump("C")
                    plan = importing.with_combination_warnings(plan, combos.records)
            self.call_from_thread(self._init_plan_prepared, bank_id, plan)
        except Exception as exc:
            self.call_from_thread(self._transfer_failed, f"init: {exc}")
        finally:
            self._exchange.release()

    def _init_plan_prepared(self, bank_id: str, plan) -> None:
        if isinstance(self.screen, LoadingScreen):
            self.pop_screen()
        from x5ded.writeui import WritePlan

        def on_confirm(ok):
            if not ok:
                self.notify_status("init cancelled")
                return
            if not self._write_gate.armed:
                self.notify_status("write gate is locked", refused=True)
                return
            if not self._exchange.acquire(blocking=False):
                self.notify_status("busy", refused=True)
                return
            label = self._init_label(bank_id)
            self.push_screen(
                TransferProgressScreen(f"Initialising {label}", total=len(plan.steps))
            )
            self._init_worker(bank_id, plan)

        target = (
            "Bank A (100 programs)"
            if bank_id == "A"
            else "Combination bank (100 combinations)"
        )
        wp = WritePlan(
            kind="init",
            target=target,
            summary=self._plan_summary_with_overwrites(plan),
            backup_path="auto",
        )
        self.push_screen(WriteConfirmScreen(wp), on_confirm)

    @work(thread=True)
    def _init_worker(self, bank_id: str, plan) -> None:
        from x5 import writeflow

        kind = self._init_kind(bank_id)
        backups = {}
        originals = []
        try:
            with self._busy_gate, self._lock:
                dump = self.device.read_bank_dump(bank_id)
                old = [bytes(record) for record in dump.records]
                backups[bank_id] = writeflow.backup_bank(self.device, bank_id)
                for done, step in enumerate(plan.steps, start=1):
                    original = old[step.target]
                    # Record the original before attempting the write: the
                    # unit may already hold the new bytes even if read-back
                    # verification refuses, and restoring the original is a
                    # no-op if nothing landed.
                    originals.append((kind, step.target, original))
                    if kind == "program":
                        self.device.write_program_record(step.record, step.target)
                    else:
                        self.device.write_combination_record(step.record, step.target)
                    self.call_from_thread(
                        self._init_progress, done, len(plan.steps), step.target
                    )
            self.call_from_thread(self._init_done, plan, bank_id, backups, originals)
        except Exception as exc:
            self.call_from_thread(self._init_failed, plan, exc, backups, originals)
        finally:
            self._exchange.release()

    def _init_progress(self, done: int, total: int, target: int) -> None:
        if isinstance(self.screen, TransferProgressScreen):
            self.screen.set_progress(done, total, f"writing slot {target:02d}")

    def _init_done(self, plan, bank_id: str, backups, originals) -> None:
        if isinstance(self.screen, TransferProgressScreen):
            self.pop_screen()
        from x5 import messages as m

        mode = m.Mode.PROGRAM if bank_id == "A" else m.Mode.COMBINATION
        for kind, target, original in originals:
            self._record_write(kind, target, original, mode=mode)
        self._apply_plan_names(plan)
        cleared = self._clear_bank_favorites(bank_id)
        self._refill_keeping_place()
        backup_str = ", ".join(f"{k}={v}" for k, v in backups.items())
        label = self._init_label(bank_id)
        noun = "programs" if bank_id == "A" else "combinations"
        msg = f"initialised {len(originals)} {label} {noun}; backups: {backup_str}"
        if cleared:
            msg += f"; cleared {cleared} favourite mark(s)"
        self.notify_status(msg)

    def _init_failed(self, plan, exc, backups, originals) -> None:
        if isinstance(self.screen, TransferProgressScreen):
            self.pop_screen()
        from x5 import messages as m

        for kind, target, original in originals:
            mode = m.Mode.PROGRAM if kind == "program" else m.Mode.COMBINATION
            self._record_write(kind, target, original, mode=mode)
        self._apply_plan_names(
            plan, only={(kind, target) for kind, target, _ in originals}
        )
        cleared = self._clear_plan_favorites(
            plan, only={(kind, target) for kind, target, _ in originals}
        )
        self._refill_keeping_place()
        backup_str = ", ".join(f"{k}={v}" for k, v in (backups or {}).items())
        msg = f"init failed at step {len(originals) or 1}: {exc}"
        if cleared:
            msg += f"; cleared {cleared} favourite mark(s)"
        if backup_str:
            msg += f"; backups: {backup_str}"
        self.notify_status(msg, refused=True)

    def _parameter_map(self, bank_id: str):
        if bank_id == "A":
            return param_change.PROGRAM_PARAM_CHANGES
        if bank_id == "C":
            return combination_change.COMBINATION_PARAM_CHANGES
        return None

    def action_params(self) -> None:
        """List and edit verified parameters for the slot under the cursor."""
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        entry = self._cursor_entry()
        if entry is None:
            return
        changes = self._parameter_map(entry.bank.id)
        if changes is None:
            self.notify_status(
                "parameter editing is available for Bank A and Bank C only",
                refused=True,
            )
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._params_open_worker(entry, changes)

    def action_combination(self) -> None:
        """Open the collapsed eight-timbre Combination editor."""
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        entry = self._cursor_entry()
        if entry is None or entry.bank.id != "C":
            self.notify_status("select a Combination slot first (Bank C)", refused=True)
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self.push_screen(LoadingScreen(f"Reading {entry.display}…"))
        self._combination_open_worker(entry)

    @work(thread=True)
    def _combination_open_worker(self, entry: banks.Slot) -> None:
        """**MIDI only.** Read the combination; caller claimed the exchange."""
        try:
            with self._busy_gate, self._lock:
                dump = self.device.read_bank_dump("C")
                record = dump.records[entry.program_change]
        except Exception as exc:
            self.call_from_thread(self._combination_failed, f"combination: {exc}")
            return
        finally:
            self._exchange.release()
        self.call_from_thread(self._show_combination, entry, bytes(record))

    def _combination_failed(self, message: str) -> None:
        if isinstance(self.screen, LoadingScreen):
            self.screen.dismiss(None)
        self.notify_status(message, refused=True)

    def _show_combination(self, entry: banks.Slot, record: bytes) -> None:
        if isinstance(self.screen, LoadingScreen):
            self.screen.dismiss(None)
        changes = combination_change.COMBINATION_PARAM_CHANGES
        name = m.decode_name(record[: m.NAME_LEN])
        screen = CombinationScreen(
            record,
            gate=self._write_gate,
            name=name,
            catalog=self.catalog,
            on_bump=lambda number, value: self._combination_bump(
                entry, number, value, screen
            ),
        )
        self.push_screen(
            screen,
            lambda number: self._parameter_selected(
                entry, record, number, changes, reopen=True
            ),
        )

    @work(thread=True)
    def _params_open_worker(
        self,
        entry: banks.Slot,
        changes,
        numbers=None,
        title: str = "Program parameters",
    ) -> None:
        """**MIDI only.** Read the record; caller claimed the exchange."""
        try:
            with self._busy_gate, self._lock:
                dump = self.device.read_bank_dump(entry.bank.id)
                record = dump.records[entry.program_change]
                rows = [
                    (
                        number,
                        change.name,
                        "read-only"
                        if (
                            value := (
                                combination_change.get_value(record, number)
                                if entry.bank.id == "C" and 0 <= number <= 7
                                else param_change.get_value(
                                    record, number, changes=changes
                                )
                            )
                        )
                        is None
                        else str(value),
                        f"{change.minimum}-{change.maximum}",
                    )
                    for number, change in changes.items()
                    if numbers is None or number in numbers
                ]
        except Exception as exc:
            self.call_from_thread(self.notify_status, f"params: {exc}", refused=True)
            return
        finally:
            self._exchange.release()
        self.call_from_thread(
            self._params_open_done, entry, bytes(record), rows, changes, title
        )

    def _params_open_done(
        self,
        entry: banks.Slot,
        record: bytes,
        rows: list,
        changes,
        title: str = "Program parameters",
    ) -> None:
        self.push_screen(
            ParamsScreen(rows, title=title, gate=self._write_gate),
            lambda number: self._parameter_selected(entry, record, number, changes),
        )

    def _parameter_selected(
        self,
        entry: banks.Slot,
        record: bytes,
        number: int | None,
        changes,
        *,
        reopen: bool = False,
    ) -> None:
        if number is None:
            return
        if number == -2:
            self._combination_batch_channel(entry, record)
            return
        change = changes.get(number)
        if change is None:
            self.notify_status(f"parameter {number} is not mapped", refused=True)
            return
        current = (
            combination_change.get_value(record, number)
            if entry.bank.id == "C" and 0 <= number <= 7
            else param_change.get_value(record, number, changes=changes)
        )
        if current is None:
            self.notify_status(
                f"parameter {number} is read-only; not editable yet", refused=True
            )
            return
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        if entry.bank.id == "C" and 0 <= number <= 7:
            self._select_combination_program(
                entry, number, change, current, changes, reopen=reopen
            )
            return
        self.push_screen(
            PromptScreen(
                f"{change.name} ({change.minimum}-{change.maximum}):", str(current)
            ),
            lambda value: self._parameter_value_chosen(
                entry, number, change, value, changes, reopen=reopen
            ),
        )

    def _select_combination_program(
        self,
        entry: banks.Slot,
        number: int,
        change: param_change.ParamChange,
        current: int,
        changes,
        *,
        reopen: bool,
    ) -> None:
        bank_id = combination_change.program_bank(current)
        if bank_id is None:
            self.notify_status(
                "program is OFF/unknown; not editable from the picker",
                refused=True,
            )
            if reopen:
                self._reopen_combination(entry)
            return
        pc = combination_change.program_number(current)
        self.push_screen(
            SoundPickerScreen(
                banks.slots("A"),
                slots_g=banks.slots("G"),
                catalog=self.catalog,
                favorites=self.favorites,
                current=pc,
                current_bank=bank_id,
            ),
            lambda choice: self._combination_program_chosen(
                entry, number, change, choice, changes, reopen=reopen
            ),
        )

    def _combination_batch_channel(self, entry: banks.Slot, record: bytes) -> None:
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        current = combination_change.get_value(record, 16) or 1
        self.push_screen(
            ChoiceScreen(
                "MIDI channel for all eight timbres",
                [str(n) for n in range(1, 17)],
                current=current - 1,
            ),
            lambda choice: self._combination_batch_chosen(
                entry, choice + 1 if choice is not None else None
            ),
        )

    def _combination_batch_chosen(self, entry: banks.Slot, channel: int | None) -> None:
        if channel is None:
            self._reopen_combination(entry)
            return
        plan = WritePlan(
            kind="combination",
            target=entry.display,
            summary=f"set all Timbre MIDI channels to {channel}",
            backup_path="will be taken on confirm",
        )
        self.push_screen(
            WriteConfirmScreen(plan),
            lambda ok: self._combination_batch_confirmed(entry, channel, ok),
        )

    def _combination_batch_confirmed(
        self, entry: banks.Slot, channel: int, ok: Optional[bool]
    ) -> None:
        if not ok:
            return
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._combination_batch_worker(entry, channel)

    @work(thread=True)
    def _combination_batch_worker(self, entry: banks.Slot, channel: int) -> None:
        """**MIDI only.** Fresh read, set all 8 channels, backup, write."""
        try:
            with self._busy_gate, self._lock:
                try:
                    dump = self.device.read_bank_dump("C")
                    original = bytes(dump.records[entry.program_change])
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status,
                        f"combination channels: read failed: {exc}",
                        refused=True,
                    )
                    return
                new_record = bytearray(original)
                for timbre in range(8):
                    combination_change.set_value(new_record, 16 + timbre, channel)
                try:
                    writeflow.backup_slot(self.device, "C", entry.number)
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status,
                        f"combination channels: backup failed: {exc}",
                        refused=True,
                    )
                    return
                try:
                    self.device.write_combination_record(
                        bytes(new_record), entry.program_change
                    )
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status,
                        f"combination channels: {exc}",
                        refused=True,
                    )
                    return
            self.call_from_thread(
                self._combination_batch_done, entry, original, channel
            )
        finally:
            self._exchange.release()

    def _combination_batch_done(
        self, entry: banks.Slot, original: bytes, channel: int
    ) -> None:
        self._record_write(
            "combination",
            entry.program_change,
            original,
            mode=m.Mode.COMBINATION,
        )
        self._refill_keeping_place()
        self.notify_status(f"all Timbre MIDI channels = {channel} on {entry.display}")

    def _combination_bump(
        self,
        entry: banks.Slot,
        number: int,
        value: int,
        screen: CombinationScreen | None = None,
    ) -> bool:
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return False
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return False
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return False
        self._combination_bump_worker(entry, number, value, screen)
        return True

    @work(thread=True)
    def _combination_bump_worker(
        self,
        entry: banks.Slot,
        number: int,
        value: int,
        screen: CombinationScreen | None,
    ) -> None:
        """**MIDI only.** Write one bumped Timbre field."""
        try:
            with self._busy_gate, self._lock:
                dump = self.device.read_bank_dump("C")
                original = bytes(dump.records[entry.program_change])
                new_record = bytearray(original)
                combination_change.set_value(new_record, number, value)
                writeflow.backup_slot(self.device, "C", entry.number)
                self.device.write_combination_record(
                    bytes(new_record), entry.program_change
                )
            self.call_from_thread(
                self._combination_bump_done, entry, original, number, value, screen
            )
        except Exception as exc:
            self.call_from_thread(
                self.notify_status, f"combination bump: {exc}", refused=True
            )
        finally:
            self._exchange.release()

    def _combination_bump_done(
        self,
        entry: banks.Slot,
        original: bytes,
        number: int,
        value: int,
        screen: CombinationScreen | None,
    ) -> None:
        self._record_write(
            "combination", entry.program_change, original, mode=m.Mode.COMBINATION
        )
        if screen is not None and screen.is_attached:
            screen.apply_bump(number, value)
        self.notify_status(f"combination parameter {number} = {value}")

    def _combination_program_chosen(
        self,
        entry: banks.Slot,
        number: int,
        change: param_change.ParamChange,
        choice: tuple[str, int] | int | None,
        changes,
        *,
        reopen: bool = False,
    ) -> None:
        if choice is None:
            if reopen:
                self._reopen_combination(entry)
            return
        if isinstance(choice, tuple):
            bank_id, program_change = choice
            program = combination_change.encode_program(bank_id, program_change)
        else:
            program = choice
        self._parameter_value_chosen(
            entry, number, change, str(program), changes, reopen=reopen
        )

    def _reopen_combination(self, entry: banks.Slot) -> None:
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self.push_screen(LoadingScreen(f"Reading {entry.display}…"))
        self._combination_open_worker(entry)

    def _parameter_value_chosen(
        self,
        entry: banks.Slot,
        number: int,
        change: param_change.ParamChange,
        value_text: Optional[str],
        changes,
        *,
        reopen: bool = False,
    ) -> None:
        if value_text is None:
            if reopen:
                self._reopen_combination(entry)
            return
        try:
            value = int(value_text)
        except ValueError:
            self.notify_status(f"parameter {number}: not a number", refused=True)
            return
        if not change.minimum <= value <= change.maximum:
            self.notify_status(
                f"parameter {number} is {change.minimum}-{change.maximum}, got {value}",
                refused=True,
            )
            return
        plan = WritePlan(
            kind="program" if entry.bank.kind == "program" else "combination",
            target=entry.display,
            summary=f"set parameter {number} to {value}",
            backup_path="will be taken on confirm",
        )
        self.push_screen(
            WriteConfirmScreen(plan),
            lambda ok: self._parameter_confirmed(
                entry,
                number,
                value,
                changes=changes,
                ok=ok,
            ),
        )

    def _parameter_confirmed(
        self,
        entry: banks.Slot,
        number: int,
        value: int,
        *,
        changes,
        ok: Optional[bool],
    ) -> None:
        if not ok:
            return
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._set_param_worker(entry, number, value, changes=changes)

    @work(thread=True)
    def _set_param_worker(
        self,
        entry: banks.Slot,
        number: int,
        value: int,
        *,
        changes,
    ) -> None:
        """**MIDI only.** Fresh read, edit, backup, then write."""
        try:
            with self._busy_gate, self._lock:
                try:
                    fresh = self.device.read_bank_dump(entry.bank.id).records[
                        entry.program_change
                    ]
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status,
                        f"parameter {number}: read failed: {exc}",
                        refused=True,
                    )
                    return
                original = bytes(fresh)
                new_record = bytearray(fresh)
                try:
                    if entry.bank.id == "C" and 0 <= number <= 7:
                        combination_change.set_value(new_record, number, value)
                    else:
                        param_change.set_value(
                            new_record, number, value, changes=changes
                        )
                except ValueError as exc:
                    self.call_from_thread(
                        self.notify_status, f"parameter {number}: {exc}", refused=True
                    )
                    return
                try:
                    writeflow.backup_slot(self.device, entry.bank.id, entry.number)
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status,
                        f"parameter {number}: backup failed: {exc}",
                        refused=True,
                    )
                    return
                try:
                    if entry.bank.kind == "program":
                        self.device.write_program_record(
                            bytes(new_record), entry.program_change
                        )
                    else:
                        self.device.write_combination_record(
                            bytes(new_record), entry.program_change
                        )
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status, f"parameter {number}: {exc}", refused=True
                    )
                    return
            self.call_from_thread(
                self._set_param_done, entry, original, number, value, changes
            )
        finally:
            self._exchange.release()

    def _set_param_done(
        self,
        entry: banks.Slot,
        original: bytes,
        number: int,
        value: int,
        changes,
    ) -> None:
        self._record_write(
            "program" if entry.bank.kind == "program" else "combination",
            entry.program_change,
            original,
            mode=(m.Mode.PROGRAM if entry.bank.id == "A" else m.Mode.COMBINATION),
        )
        self._refill_keeping_place()
        self.notify_status(f"set parameter {number} to {value} on {entry.display}")

    # --- FX editor ------------------------------------------------------------

    def action_fx(self) -> None:
        """List the verified effect parameters of the slot under the cursor."""
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        entry = self._cursor_entry()
        if entry is None or entry.bank.id not in ("A", "C"):
            self.notify_status(
                "FX editing is available for Bank A and Bank C only", refused=True
            )
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._fx_open_worker(entry)

    @work(thread=True)
    def _fx_open_worker(self, entry: banks.Slot) -> None:
        """**MIDI only.** Read the record; caller claimed the exchange."""
        try:
            with self._busy_gate, self._lock:
                dump = self.device.read_bank_dump(entry.bank.id)
                record = dump.records[entry.program_change]
                offset = effects.block_offset(
                    "program" if entry.bank.id == "A" else "combination"
                )
                block = effects.EffectBlock(bytearray(record[offset : offset + 29]))
                rows = []
                for slot in (1, 2):
                    rows.append(
                        (
                            slot * 100 + 99,
                            f"FX{slot} TYPE",
                            block.type_name(slot),
                            "0-47",
                        )
                    )
                    try:
                        params = block.params(slot)
                    except Exception:
                        params = ()
                    for row in params:
                        value = block.get_param(slot, row.index)
                        rows.append(
                            (
                                slot * 100 + row.index,
                                f"FX{slot} {row.name}",
                                "read-only" if value is None else str(value),
                                f"{row.minimum}-{row.maximum}",
                            )
                        )
                title = f"FX: {block.type_name(1)} / {block.type_name(2)}"
        except Exception as exc:
            self.call_from_thread(self.notify_status, f"fx: {exc}", refused=True)
            return
        finally:
            self._exchange.release()
        if not rows:
            self.call_from_thread(
                self.notify_status,
                "no verified FX rows for this effect type",
                refused=True,
            )
            return
        self.call_from_thread(self._fx_open_done, entry, bytes(record), rows, title)

    def _fx_open_done(
        self, entry: banks.Slot, record: bytes, rows: list, title: str
    ) -> None:
        self.push_screen(
            ParamsScreen(rows, title=title, gate=self._write_gate),
            lambda key: self._fx_selected(entry, record, key),
        )

    def _fx_selected(self, entry: banks.Slot, record: bytes, key: int | None) -> None:
        if key is None:
            return
        slot, index = divmod(key, 100)
        offset = effects.block_offset(
            "program" if entry.bank.id == "A" else "combination"
        )
        block = effects.EffectBlock(bytearray(record[offset : offset + 29]))
        if index == 99:
            if not self._write_gate.armed:
                self.notify_status("write gate is locked", refused=True)
                return
            types = sorted(effects.EFFECT_NAMES)
            names = [effects.EFFECT_NAMES[n] for n in types]
            self.push_screen(
                ChoiceScreen(
                    f"FX{slot} type",
                    names,
                    current=(
                        types.index(block.type(slot))
                        if block.type(slot) in effects.EFFECT_NAMES
                        else 0
                    ),
                ),
                lambda choice: self._fx_type_selected(
                    entry,
                    slot,
                    types[choice]
                    if choice is not None and 0 <= choice < len(types)
                    else None,
                ),
            )
            return
        row = next((p for p in block.params(slot) if p.index == index), None)
        if row is None:
            self.notify_status(f"FX {slot}.{index} is not mapped", refused=True)
            return
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        self.push_screen(
            PromptScreen(
                f"FX{slot} {row.name} ({row.minimum}-{row.maximum}):",
                str(block.get_param(slot, index)),
            ),
            lambda value: self._fx_value_chosen(entry, slot, index, row, value),
        )

    def _fx_type_selected(
        self, entry: banks.Slot, slot: int, type_value: int | None
    ) -> None:
        if type_value is None:
            return
        if type_value not in effects.EFFECT_NAMES:
            return
        name = effects.EFFECT_NAMES[type_value]
        plan = WritePlan(
            kind="program" if entry.bank.kind == "program" else "combination",
            target=entry.display,
            summary=f"change FX{slot} type to {name}; parameter bytes are kept",
            backup_path="will be taken on confirm",
        )
        self.push_screen(
            WriteConfirmScreen(plan),
            lambda ok: self._fx_type_confirmed(
                entry, slot=slot, type_value=type_value, ok=ok
            ),
        )

    def _fx_type_confirmed(
        self,
        entry: banks.Slot,
        *,
        slot: int,
        type_value: int,
        ok: Optional[bool],
    ) -> None:
        if not ok:
            return
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._fx_type_worker(entry, slot=slot, type_value=type_value)

    @work(thread=True)
    def _fx_type_worker(self, entry: banks.Slot, *, slot: int, type_value: int) -> None:
        """**MIDI only.** Fresh read, type change, backup, write."""
        try:
            with self._busy_gate, self._lock:
                try:
                    dump = self.device.read_bank_dump(entry.bank.id)
                    original = bytes(dump.records[entry.program_change])
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status,
                        f"FX{slot} type: read failed: {exc}",
                        refused=True,
                    )
                    return
                new_record = bytearray(original)
                offset = effects.block_offset(
                    "program" if entry.bank.id == "A" else "combination"
                )
                block = effects.EffectBlock(bytearray(original[offset : offset + 29]))
                block.raw[0 if slot == 1 else 1] = type_value
                new_record[offset : offset + 29] = bytes(block.raw)
                try:
                    writeflow.backup_slot(self.device, entry.bank.id, entry.number)
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status,
                        f"FX{slot} type: backup failed: {exc}",
                        refused=True,
                    )
                    return
                try:
                    if entry.bank.kind == "program":
                        self.device.write_program_record(
                            bytes(new_record), entry.program_change
                        )
                    else:
                        self.device.write_combination_record(
                            bytes(new_record), entry.program_change
                        )
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status, f"FX{slot} type: {exc}", refused=True
                    )
                    return
            self.call_from_thread(self._fx_type_done, entry, original, slot, type_value)
        finally:
            self._exchange.release()

    def _fx_type_done(
        self,
        entry: banks.Slot,
        original: bytes,
        slot: int,
        type_value: int,
    ) -> None:
        self._record_write(
            "program" if entry.bank.kind == "program" else "combination",
            entry.program_change,
            original,
            mode=(m.Mode.PROGRAM if entry.bank.id == "A" else m.Mode.COMBINATION),
        )
        self._refill_keeping_place()
        self.notify_status(
            f"FX{slot} type = {effects.EFFECT_NAMES[type_value]} on {entry.display}"
        )

    def _fx_value_chosen(
        self,
        entry: banks.Slot,
        slot: int,
        index: int,
        row: effects.EffectParam,
        value_text: Optional[str],
    ) -> None:
        if value_text is None:
            return
        try:
            value = int(value_text)
        except ValueError:
            self.notify_status(f"FX {slot}.{index}: not a number", refused=True)
            return
        if not row.minimum <= value <= row.maximum:
            self.notify_status(
                f"FX {slot}.{index} is {row.minimum}-{row.maximum}, got {value}",
                refused=True,
            )
            return
        plan = WritePlan(
            kind="program" if entry.bank.kind == "program" else "combination",
            target=entry.display,
            summary=f"set FX{slot} {row.name} to {value}",
            backup_path="will be taken on confirm",
        )
        self.push_screen(
            WriteConfirmScreen(plan),
            lambda ok: self._fx_confirmed(
                entry,
                slot=slot,
                index=index,
                value=value,
                ok=ok,
            ),
        )

    def _fx_confirmed(
        self,
        entry: banks.Slot,
        *,
        slot: int,
        index: int,
        value: int,
        ok: Optional[bool],
    ) -> None:
        if not ok:
            return
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._fx_worker(entry, slot=slot, index=index, value=value)

    @work(thread=True)
    def _fx_worker(
        self,
        entry: banks.Slot,
        *,
        slot: int,
        index: int,
        value: int,
    ) -> None:
        """**MIDI only.** Fresh read, edit, backup, then write."""
        try:
            with self._busy_gate, self._lock:
                try:
                    dump = self.device.read_bank_dump(entry.bank.id)
                    original = bytes(dump.records[entry.program_change])
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status,
                        f"FX {slot}.{index}: read failed: {exc}",
                        refused=True,
                    )
                    return
                new_record = bytearray(original)
                offset = effects.block_offset(
                    "program" if entry.bank.id == "A" else "combination"
                )
                block = effects.EffectBlock(bytearray(original[offset : offset + 29]))
                try:
                    block.set_param(slot, index, value)
                except ValueError as exc:
                    self.call_from_thread(
                        self.notify_status, f"FX {slot}.{index}: {exc}", refused=True
                    )
                    return
                new_record[offset : offset + 29] = bytes(block.raw)
                try:
                    writeflow.backup_slot(self.device, entry.bank.id, entry.number)
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status,
                        f"FX {slot}.{index}: backup failed: {exc}",
                        refused=True,
                    )
                    return
                try:
                    if entry.bank.kind == "program":
                        self.device.write_program_record(
                            bytes(new_record), entry.program_change
                        )
                    else:
                        self.device.write_combination_record(
                            bytes(new_record), entry.program_change
                        )
                except Exception as exc:
                    self.call_from_thread(
                        self.notify_status, f"FX {slot}.{index}: {exc}", refused=True
                    )
                    return
            self.call_from_thread(self._fx_done, entry, original, slot, index, value)
        finally:
            self._exchange.release()

    def _fx_done(
        self, entry: banks.Slot, original: bytes, slot: int, index: int, value: int
    ) -> None:
        self._record_write(
            "program" if entry.bank.kind == "program" else "combination",
            entry.program_change,
            original,
            mode=(m.Mode.PROGRAM if entry.bank.id == "A" else m.Mode.COMBINATION),
        )
        self._refill_keeping_place()
        self.notify_status(f"FX{slot}.{index} = {value} on {entry.display}")

    # --- Multi edit buffer ----------------------------------------------------

    def action_multi(self) -> None:
        """List the verified fields in the live Multi edit buffer."""
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._multi_open_worker()

    @work(thread=True)
    def _multi_open_worker(self) -> None:
        """**MIDI only.** Read the body; caller claimed the exchange."""
        try:
            with self._busy_gate, self._lock:
                self.device.switch_mode(m.Mode.MULTI)
                original = self._read_multi_body()
        except Exception as exc:
            self.call_from_thread(self.notify_status, f"multi: {exc}", refused=True)
        else:
            self.call_from_thread(self._show_multi, original)
        finally:
            self._exchange.release()

    def _show_multi(self, original: bytes) -> None:
        self.push_screen(
            MultiScreen(original, gate=self._write_gate),
            lambda number: self._multi_selected(original, number),
        )

    def _read_multi_body(self) -> bytes:
        multi = self.device.multi_setup()
        return b"".join(multi.parts) + multi.tail

    def _multi_selected(self, original: bytes, number: int | None) -> None:
        if number is None:
            return
        if 400 <= number <= 415:
            self._multi_program_selected(original, number - 400 + 1)
            return
        change = multi_change.MULTI_PARAM_CHANGES.get(number)
        if change is None:
            self.notify_status(f"multi parameter {number} is not mapped", refused=True)
            return
        current = multi_change.get_value(original, number)
        if current is None:
            self.notify_status(
                f"multi parameter {number} is read-only; not editable", refused=True
            )
            return
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        self.push_screen(
            PromptScreen(
                f"{change.name} ({change.minimum}-{change.maximum}):", str(current)
            ),
            lambda value: self._multi_value_chosen(original, number, change, value),
        )

    def _multi_program_selected(self, original: bytes, part: int) -> None:
        if not self._write_gate.armed:
            self.notify_status("write gate is locked", refused=True)
            return
        slots = banks.slots("A")
        # Add Bank G slots (first 128, excluding drum kits G129-G136)
        slots_g = banks.slots("G")[:128]
        current = multi_change.get_value(original, 400 + part - 1)
        current_index = (
            current if current is not None and 0 <= current < len(slots) else 0
        )
        self.push_screen(
            SoundPickerScreen(
                slots,
                catalog=self.catalog,
                favorites=self.favorites,
                current=current_index,
                slots_g=slots_g,
            ),
            lambda choice: self._multi_program_chosen(part, choice),
        )

    def _multi_program_chosen(
        self, part: int, choice: tuple[str, int] | int | None
    ) -> None:
        if choice is None:
            return
        # Handle backward compatibility: old code passed just int
        if isinstance(choice, int):
            bank_id = "A"
            program = choice
        else:
            bank_id, program = choice
        display = f"G{program + 1:03d}" if bank_id == "G" else f"A{program:02d}"
        plan = WritePlan(
            kind="multi",
            target=f"Multi part {part}",
            summary=f"set program {display}",
            backup_path="none (not stored; lost on power-off)",
        )
        self.push_screen(
            WriteConfirmScreen(plan),
            lambda ok: self._multi_confirmed(
                400 + part - 1, program, bank_id=bank_id, ok=ok
            ),
        )

    def _multi_value_chosen(
        self,
        original: bytes,
        number: int,
        change: param_change.ParamChange,
        value_text: Optional[str],
    ) -> None:
        if value_text is None:
            return
        try:
            value = int(value_text)
        except ValueError:
            self.notify_status(f"multi parameter {number}: not a number", refused=True)
            return
        if not change.minimum <= value <= change.maximum:
            self.notify_status(
                f"multi parameter {number} is {change.minimum}-{change.maximum}, "
                f"got {value}",
                refused=True,
            )
            return
        plan = WritePlan(
            kind="multi",
            target="Multi edit buffer",
            summary=f"set parameter {number} to {value}",
            backup_path="none (not stored; lost on power-off)",
        )
        self.push_screen(
            WriteConfirmScreen(plan),
            lambda ok: self._multi_confirmed(number, value, ok=ok),
        )

    def _multi_confirmed(
        self,
        number: int,
        value: int,
        *,
        bank_id: str = "A",
        ok: Optional[bool],
    ) -> None:
        if not ok:
            return
        if not self._exchange.acquire(blocking=False):
            self.notify_status("busy", refused=True)
            return
        self._multi_edit_worker(number, value, bank_id)

    @work(thread=True)
    def _multi_edit_worker(self, number: int, value: int, bank_id: str) -> None:
        """**MIDI only.** Re-read, edit, write; caller holds the exchange."""
        try:
            with self._busy_gate, self._lock:
                original = self._read_multi_body()
                new_body = bytearray(original)
                multi_change.set_value(new_body, number, value)
                self.device.write_multi_exp(bytes(new_body))
        except Exception as exc:
            self.call_from_thread(
                self.notify_status, f"multi parameter {number}: {exc}", refused=True
            )
        else:
            self.call_from_thread(self._multi_done, original, number, value, bank_id)
        finally:
            self._exchange.release()

    def _multi_done(
        self, original: bytes, number: int, value: int, bank_id: str = "A"
    ) -> None:
        self._record_write("multi", 0, original, mode=m.Mode.MULTI)
        if 400 <= number <= 415:
            display = f"G{value + 1:03d}" if bank_id == "G" else f"A{value:02d}"
            self.notify_status(
                f"Multi part {number - 399} program = {display}; "
                "not stored, lost on power-off"
            )
            return
        self.notify_status(
            f"multi parameter {number} = {value} in the edit buffer; "
            "not stored, lost on power-off"
        )

    # --- unit mode picker -----------------------------------------------------

    def _mode_label(self, mode: int) -> str:
        """Map mode number to user-friendly label for ChoiceScreen."""
        return m.Mode.NAMES.get(mode, f"mode {mode}")

    def action_mode_picker(self) -> None:
        """Open a screen to choose the unit's play mode."""
        if self._busy or self._starting:
            self.notify_status("busy", refused=True)
            return
        modes = [m.Mode.COMBINATION, m.Mode.PROGRAM, m.Mode.MULTI]
        choices = [self._mode_label(mode) for mode in modes]
        current_index = modes.index(self._unit_mode) if self._unit_mode in modes else 1

        def apply(choice: int | None) -> None:
            if choice is None:
                return
            mode = modes[choice]
            if not self._exchange.acquire(blocking=False):
                self.notify_status("busy", refused=True)
                return
            self._mode_worker(mode)

        self.push_screen(
            ChoiceScreen("Unit mode", choices, current=current_index),
            apply,
        )

    @work(thread=True)
    def _mode_worker(self, mode: int) -> None:
        """**MIDI only.** The caller claimed the exchange; this frees it."""
        try:
            with self._busy_gate, self._lock:
                self.device.switch_mode(mode)
        except Exception as exc:
            self.call_from_thread(self.notify_status, f"mode: {exc}", refused=True)
        else:
            self.call_from_thread(self._finish_mode, mode)
        finally:
            self._exchange.release()

    def _finish_mode(self, mode: int) -> None:
        """Remember the mode we asked for; the unit does not report it."""
        self._unit_mode = mode
        self.notify_status(
            f"requested {self._mode_label(mode)} mode; "
            "the unit does not report its mode"
        )


_HELP = """\
Two panes. Left: the banks. Right: that bank's programs.

  Bank A   100 programs, A00-A99. Yours; a soundset overwrites these.
  Bank G   136 General MIDI programs, G001-G136. Read-only.
  Combi    100 combinations, C00-C99, each layering up to eight programs.

  #    what the unit's display shows
  PC   the actual Program Change on the wire
  MSB/LSB  Bank Select CC#0 / CC#32 (shown as — for bare-PC combinations)

**Those are different numbers on Bank G.** Korg numbers it from 1 and a
program change counts from 0, so G001 goes out as program change 0. They are
equal on Bank A and the combinations, which is exactly why conflating them
survives casual testing. x5ded keeps them apart everywhere.

  ⏎   send a program change — it will sound
  r   read this bank's names from the unit — SILENT, nothing is selected
  /   search names
  i   device identity and the unit's global channel

  e   export the selected slot, favourites, or current bank — SILENT
  B   full backup: programs, combinations, Multi and global in one .syx
  I   import a .syx/.sqs file — writes; gate + confirm + backup
  R   restore a full backup — writes; gate + confirm + backup
  N   initialise Bank A or the Combination bank from its Init template — writes
      (opens a window; w arms the gate, ctrl+s or y starts)

Selected and favourite exports carry one record per SysEx message and no slot
number; import assigns the records in file order or appends them to the
trailing free slots. A full backup carries Bank A, Bank C, Multi 0x68/0x55
and the global dump. Global settings have no verified write path, so restore
leaves them untouched; Multi is an edit buffer and is lost on power-off.

x5ded reads every bank it can be asked for as it starts, in the background
and silently, and keeps what it read for next time — so the names are usually
already on screen when you arrive. `r` re-reads one bank now.

**Enter also selects the bank.** The X5D sits in Bank G when freshly powered,
whatever a sequencer sends. So Enter first switches the unit to the matching
play mode, then sends Bank Select plus the Program Change (Bank A: CC#0=0,
Bank G melodic: CC#0=56, drums G129-136: CC#0=62); combinations use a bare
Program Change in Combination Play mode.

Moving the cursor sends nothing at all.
"""


def build_parser() -> argparse.ArgumentParser:
    parser = vincli.make_parser(
        prog="x5ded",
        description="Browse a Korg X5D/X5DR's sounds.",
        epilog=build_epilog(),
    )
    # channel=False: the number this tool wants is the unit's own global
    # channel (--device-channel), and on this instrument that number is also
    # the channel a program change goes out on -- they are not two numbers.
    vincli.add_common_arguments(
        parser,
        port=True,
        scan=True,
        recv_port=True,
        channel=False,
        device_channel=True,
        catalog=True,
        config=True,
        favorites=True,
        allow_write=True,
    )
    # Replace the --config help text to use the real default path
    from x5 import config as cfg

    cfg.apply_config_help(parser, tool="x5ded")
    parser.add_argument(
        "--live-names",
        "--live",
        dest="live_names",
        default=None,
        help=(
            "cache of names read off the unit "
            f"(default: {livenames.default_path()}; safe to delete)"
        ),
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    vincli.validate_common(args)
    from x5 import config as cfg

    config_path = getattr(args, "config", None) or cfg.DEFAULT_PATH

    if args.demo:
        from x5ded.demo import DemoDevice

        device = DemoDevice()
        # Deliberately None even when --live-names was given: the demo's names are
        # invented, and writing them over the cache would destroy the real
        # ones the next real run reads back. The demo still reads and shows
        # names -- they just never leave the process.
        live_path = None
    else:
        from x5 import bridge as b

        b.install_clean_exit()
        # Only touch the per-tool cache when the user did not name a file: an
        # explicit --config is theirs, and migrating the default behind it would
        # be a surprise.
        if args.config is None:
            cfg.migrate_legacy_config("x5ded")
            import os

            os.makedirs(cfg.config_dir("x5ded"), exist_ok=True)
        # The channel on the command line wins; otherwise the one used last
        # time, so it does not have to be given again every run.
        remembered = cfg.load_channel(config_path)
        try:
            if args.port:
                device = b.X5Bridge.open(
                    args.port,
                    recv_port=args.recv_port,
                    # --midi-channel is now --device-channel, with the old spelling
                    # still accepted: the number has always been this unit's own
                    # global channel rather than the channel a program change goes
                    # out on, and the spec says those must not share a word.
                    channel=(
                        (args.device_channel - 1)
                        if args.device_channel
                        else (remembered if remembered is not None else 0)
                    ),
                )
            else:
                # connect(), not autodetect(): with a port on file this is a
                # single Identity Request to it, not a sweep of every port
                # on the machine on every launch. --scan forces the sweep,
                # which is what is needed after the unit moves to a port
                # USB re-enumeration has renumbered.
                device = b.X5Bridge.connect(
                    config_path=config_path,
                    channel=(args.device_channel - 1) if args.device_channel else None,
                    scan=args.scan,
                    on_try=lambda n: print(f"  probing {n}...", file=sys.stderr),
                )
        except Exception as exc:
            sys.exit(f"error: {exc}")

        live_path = args.live_names or livenames.default_path()
        if args.live_names is None:
            livenames.migrate_legacy()

        # Remember whatever channel is actually in use -- which after a
        # connect() is the one the unit reported, not the one asked for.
        # Only when it differs: the remembered path has just been asked to
        # trust this file, and rewriting it unchanged on every launch is
        # the kind of mutation that makes a cache hard to reason about.
        in_use = getattr(device, "channel", 0)
        if remembered != in_use:
            try:
                cfg.save_channel(in_use, config_path)
            except OSError:
                pass

    from x5.favorites import Favorites

    try:
        store = Favorites(args.favorites)
    except Exception as exc:
        # _migrate refuses a database written by a newer build, which is the
        # right refusal, and sqlite3 raises on a file that is not a database
        # at all. Every other startup failure here leaves by sys.exit; these
        # two used to print a traceback.
        raise SystemExit(f"error: {exc}")
    app = X5dedApp(
        device,
        catalog=cat.load(args.catalog),
        favorites=store,
        config_path=config_path,
        live_path=live_path,
        allow_write=getattr(args, "allow_write", False),
    )
    try:
        app.run()
    finally:
        store.close()
        with close_when_idle(device, gate=app._busy_gate):
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
