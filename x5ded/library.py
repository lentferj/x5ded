# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# x5ded is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 2 of the License, or (at your option) any later
# version.

"""A modal browser over the sysex library.

**The screen owns no device and starts no worker.**  It reads and writes
the store it is handed, on the main thread, and hands any device work back
to the app through the seams it is given.  It never imports
:mod:`x5ded.app`: the dependency runs one way only, and the objects it
needs arrive through its constructor.

**Names are never rewritten.**  The table shows :meth:`SyxLibrary.display_names`
output, which adds a ``#n`` suffix at render time only, for names that
occur more than once among the rows shown.  The real name is what reaches
any later send.

**Cursor movement is silent.**  Nothing is sent, read or written while the
highlight moves; the detail line follows the cursor and that is all.
"""

from __future__ import annotations

import contextlib
import os
import time
from collections.abc import Callable
from typing import Any, ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.markup import escape as markup_escape
from textual.screen import ModalScreen
from textual.widgets import DataTable, Static

from vinsynlib.favorites import rating_cell
from vinsynlib.ui.confirm import ConfirmScreen as _BaseConfirmScreen
from vinsynlib.ui.modals import ChoiceScreen, RatingFilter, RatingFilterScreen
from x5 import messages as m
from x5 import sysex, syxdb
from x5ded.gate import EditGate

__all__ = [
    "LibraryBrowser",
    "LibraryBrowserScreen",
    "LibraryScreen",
    "SyxLibraryScreen",
]


def _literal(text: Any) -> str:
    """``text`` as markup that renders as exactly itself.

    Names, tags, notes, paths and regex errors all pass through here before
    they reach a Textual widget, so a square bracket in a stored name
    cannot be read as markup.  The framework escaper also handles the
    backslashes that would otherwise turn into escapes themselves.
    """
    return markup_escape(str(text))


def _coerce_library(value: Any) -> syxdb.SyxLibrary:
    """Coerce a store, a path, or ``None`` into a :class:`SyxLibrary`.

    A value exposing ``list_records`` is taken as-is (duck-typed, never
    by ``isinstance``).  ``None`` opens the default store.  Anything else
    must be ``os.fspath``-able; a non-path is refused with a named
    ``ValueError`` rather than being ``str()``-coerced into a file name.
    """
    list_records = getattr(value, "list_records", None)
    if callable(list_records):
        return value  # type: ignore[return-value]
    if value is None:
        return syxdb.SyxLibrary()
    try:
        path = os.fspath(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"library must be a store, a path, or None, not {value!r}"
        ) from exc
    return syxdb.SyxLibrary(path)


class ConfirmScreen(_BaseConfirmScreen):
    """One duplicate question where ``q``/``esc`` can abort the whole run.

    ``y`` inserts and ``n`` discards the incoming record.  ``q`` and
    ``escape`` instead set :attr:`stopped` and close with ``False``; the
    caller then offers to keep the rows this run has already inserted or
    revert them.
    """

    BINDINGS: ClassVar[list[Any]] = [
        Binding("y", "confirm", "Insert"),
        Binding("n", "cancel", "Discard"),
        Binding("escape", "stop", "Stop import"),
        Binding("q", "stop", "Stop import"),
    ]

    stopped: bool = False

    def action_stop(self) -> None:
        self.stopped = True
        self.dismiss(False)


class _PromptScreen(ModalScreen[str | None]):
    """One line of text, with ``escape`` to cancel."""

    DEFAULT_CSS = """
    _PromptScreen { align: center middle; }
    _PromptScreen > Vertical {
        width: 70; height: auto; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    """

    BINDINGS: ClassVar[list[Any]] = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, prompt: str, current: str = "") -> None:
        super().__init__()
        self._prompt = prompt
        self._current = current

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(self._prompt)
            from textual.widgets import Input

            yield Input(value=self._current, id="value")

    def on_mount(self) -> None:
        from textual.widgets import Input

        field = self.query_one("#value", Input)
        field.focus()
        field.cursor_position = len(field.value)

    def on_input_submitted(self, event) -> None:

        self.dismiss(event.value)

    def action_cancel(self) -> None:
        self.dismiss(None)


class LibraryScreen(ModalScreen[None]):
    """A modal browser over the sysex library."""

    DEFAULT_CSS = """
    LibraryScreen { align: center middle; }
    LibraryScreen > Vertical#library-dialog {
        width: 100%; height: 90%; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    LibraryScreen DataTable { height: 1fr; }
    LibraryScreen .detail { height: auto; padding: 0 1; border-top: solid $panel; }
    LibraryScreen .status { height: auto; color: $text; padding: 0 1; }
    LibraryScreen .status.refused {
        background: $error; color: $text; text-style: bold;
    }
    """

    BINDINGS: ClassVar[list[Any]] = [
        Binding("f", "toggle_favourite", "Favourite"),
        Binding("asterisk", "set_rating", "Rating"),
        Binding("t", "edit_tags", "Tags"),
        Binding("n", "edit_note", "Note"),
        Binding("slash", "search", "Search"),
        Binding("V", "rating_filter", "Rating filter"),
        Binding("v", "cycle_view", "View"),
        Binding("s", "sort_cycle", "Sort"),
        Binding("w", "toggle_write_gate", "Write gate"),
        Binding("I", "import_file", "Import file"),
        Binding("E", "erase", "Erase"),
        Binding("escape", "close", "Close"),
        Binding("q", "close", "Close"),
    ]

    def __init__(  # noqa: PLR0913
        self,
        library: Any = None,
        *,
        favorites: Any = None,
        write_gate: Any = None,
        ui_state_path: Any = None,
        device: Any = None,
        exchange: Any = None,
        busy_gate: Any = None,
        is_busy: Callable[[], bool] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._library = _coerce_library(library)
        self._favorites = favorites
        self._write_gate = write_gate
        self._ui_state_path = ui_state_path
        self._device = device
        self._exchange = exchange
        self._busy_gate = busy_gate
        self._is_busy = is_busy
        self._rows: list[Any] = []
        self._display: dict[int, str] = {}
        self._search: str | None = None
        self._view_index = 0  # 0 all, 1 favourites, 2 non-favourites
        self._favourite_mode = "all"
        self._rating_filter: RatingFilter | None = None
        self._sort = "id"
        self._sort_cycle = ("id", "name", "rating", "added")

        # Duplicate-policy table for file import (and later capture).
        self._DUPE_TEXT: dict[str, str] = {
            "full": "100% duplicate (sound and FX identical)",
            "fx-only": "same sound, FX settings differ",
        }
        self._POLICY_CHOICES: tuple[str, ...] = (
            "bypass duplicate checking",
            "auto-discard 100% matches",
            "auto-discard also fx-only-differing",
            "decide per hit (default)",
        )
        self._POLICIES: tuple[str, ...] = (
            "bypass",
            "discard-full",
            "discard-sound",
            "per-hit",
        )

        # Chain state for long interactive runs.
        self._import_token: object | None = None
        self._chain_token: object | None = None
        self._chain_live: bool = False

    # --- accessors ---------------------------------------------------------

    @property
    def library(self) -> syxdb.SyxLibrary:
        return self._library

    @property
    def write_gate(self) -> Any:
        return self._write_gate

    # --- layout -----------------------------------------------------------

    def compose(self) -> ComposeResult:
        with Vertical(id="library-dialog"):
            yield Static("", id="library-title")
            table: DataTable = DataTable(id="library-table", cursor_type="row")
            table.add_column("id", key="id")
            table.add_column("kind", key="kind")
            table.add_column("name", key="name")
            table.add_column("rating", key="rating")
            table.add_column("fav", key="fav")
            table.add_column("source", key="source")
            table.add_column("added", key="added")
            yield table
            yield Static("", id="library-detail", classes="detail")
            yield Static("", id="library-status", classes="status")

    def on_mount(self) -> None:
        self._refill_keeping_place()
        table = self.query_one("#library-table", DataTable)
        table.focus()

    # --- data -------------------------------------------------------------

    def _visible_rows(self) -> list[Any]:
        favourites_value: bool | None = None
        if self._view_index == 1:
            favourites_value = True
        elif self._view_index == 2:
            favourites_value = False
        rating_equal: int | None = None
        rating_at_least: int | None = None
        flt = self._rating_filter
        if flt is not None and flt.stars > 0:
            if flt.at_least:
                rating_at_least = flt.stars
            else:
                rating_equal = flt.stars
        return self._library.list_records(
            search=self._search,
            favourites=favourites_value,
            rating_equal=rating_equal,
            rating_at_least=rating_at_least,
            order=self._sort,
        )

    def _refill_keeping_place(self) -> None:
        table = self.query_one("#library-table", DataTable)
        cursor_id = self._cursor_id()
        old_row = table.cursor_row if table.row_count else 0
        old_count = table.row_count
        old_scroll = table.scroll_y

        try:
            rows = self._visible_rows()
        except ValueError as exc:
            self._set_status(_literal(exc), refused=True)
            self._rows = []
            self._refresh_title()
            return

        self._rows = rows
        self._display = self._library.display_names(rows)

        table.clear()
        for record in rows:
            name = self._display.get(record.id, record.name)
            fav = "♥" if record.favourite else ""
            stars = rating_cell(record.rating)
            added = (
                time.strftime("%Y-%m-%d", time.localtime(record.imported_at))
                if record.imported_at
                else ""
            )
            table.add_row(
                str(record.id),
                _literal(record.kind),
                _literal(name),
                stars,
                fav,
                _literal(record.source_kind or "-"),
                added,
                key=str(record.id),
            )

        target_row = old_row
        if cursor_id is not None:
            for index, record in enumerate(rows):
                if record.id == cursor_id:
                    target_row = index
                    break
        if rows:
            table.move_cursor(row=min(target_row, len(rows) - 1))
            if old_count == len(rows) and target_row == old_row:
                with contextlib.suppress(Exception):
                    table.scroll_to(y=old_scroll, animate=False, force=True)
        self._update_detail()
        self._refresh_title()

    def _cursor_record(self) -> Any:
        table = self.query_one("#library-table", DataTable)
        row = table.cursor_row
        if not self._rows or row is None or row < 0 or row >= len(self._rows):
            return None
        return self._rows[row]

    def _cursor_id(self) -> int | None:
        record = self._cursor_record()
        return None if record is None else record.id

    def _focused_row(self) -> Any:
        return self._cursor_record()

    def _set_status(self, message: str, *, refused: bool = False) -> None:
        status = self.query_one("#library-status", Static)
        status.update(message)
        if refused:
            status.add_class("refused")
        else:
            status.remove_class("refused")

    def _say(self, message: str, *, refused: bool = False) -> None:
        self._set_status(message, refused=refused)

    def _set_detail(self, text: str) -> None:
        detail = self.query_one("#library-detail", Static)
        detail.update(text)

    def _update_detail(self) -> None:
        row = self._cursor_record()
        if row is None:
            self._set_detail("no record selected")
            return
        added = time.strftime("%Y-%m-%d %H:%M", time.localtime(row.imported_at))
        source = _literal(row.source_kind or "-")
        if row.source_label:
            source += f" {_literal(row.source_label)}"
        if row.source_slot is not None:
            source += f" slot {row.source_slot}"
        if row.source_path:
            source += f" {_literal(row.source_path)}"
        text = (
            f"{_literal(row.name)}  ·  sound {row.sound_digest[:16]}  ·  "
            f"full {row.full_digest[:16]}  ·  source {source}  ·  "
            f"added {added}  ·  rating {row.rating}  ·  "
            f"tags {_literal(row.tags or '-')}  ·  "
            f"note {_literal(row.note or '-')}"
        )
        self._set_detail(text)

    def _refresh_title(self) -> None:
        parts = [f"{len(self._rows)} row(s)"]
        if self._view_index == 1:
            parts.append("favourites only")
        elif self._view_index == 2:
            parts.append("non-favourites only")
        else:
            parts.append("all records")
        if self._search:
            parts.append(f"search {_literal(self._search)}")
        flt = self._rating_filter
        if flt is not None and flt.stars > 0:
            parts.append(f"rating {'≥' if flt.at_least else '='} {flt.stars}")
        parts.append(f"sort {self._sort}")
        self.query_one("#library-title", Static).update(
            "[b]Sysex library[/b] — " + " · ".join(parts)
        )

    # --- keys -------------------------------------------------------------

    def on_data_table_row_highlighted(self, event) -> None:
        if getattr(event.data_table, "id", None) != "library-table":
            return
        self._update_detail()

    def action_toggle_favourite(self) -> None:
        row = self._cursor_record()
        if row is None:
            self._say("no record selected", refused=True)
            return
        value = self._library.toggle_favourite(row.id)
        self._refill_keeping_place()
        self._say("favourite on" if value else "favourite off")

    def action_set_rating(self) -> None:
        row = self._cursor_record()
        if row is None:
            self._say("no record selected", refused=True)
            return

        def done(value: int | None) -> None:
            if value is None:
                return
            try:
                self._library.set_rating(row.id, value)
            except (ValueError, KeyError) as exc:
                self._say(_literal(exc), refused=True)
                return
            self._refill_keeping_place()
            self._say(f"rating set to {value}")

        from vinsynlib.ui.modals import ChoiceScreen

        self.app.push_screen(
            ChoiceScreen(
                "Rating (0-5)",
                ["0 (none)", "1 ★", "2 ★★", "3 ★★★", "4 ★★★★", "5 ★★★★★"],
                current=row.rating,
            ),
            done,
        )

    def action_edit_tags(self) -> None:
        row = self._cursor_record()
        if row is None:
            self._say("no record selected", refused=True)
            return

        def done(text: str | None) -> None:
            if text is None:
                return
            self._library.set_tags(row.id, text)
            self._refill_keeping_place()
            self._say("tags updated")

        self.app.push_screen(_PromptScreen("Tags (comma separated):", row.tags), done)

    def action_edit_note(self) -> None:
        row = self._cursor_record()
        if row is None:
            self._say("no record selected", refused=True)
            return

        def done(text: str | None) -> None:
            if text is None:
                return
            self._library.set_note(row.id, text)
            self._refill_keeping_place()
            self._say("note updated")

        self.app.push_screen(_PromptScreen("Note:", row.note), done)

    def action_search(self) -> None:
        def done(text: str | None) -> None:
            if text is None:
                return
            needle = text.strip() if isinstance(text, str) else text
            if not needle:
                self._search = None
                self._refill_keeping_place()
                self._say("search cleared")
                return
            try:
                self._library.list_records(search=needle)
            except ValueError as exc:
                self._say(_literal(exc), refused=True)
                return
            self._search = needle
            self._refill_keeping_place()
            self._say(f"search: {_literal(needle)}")

        current = self._search if self._search is not None else ""
        self.app.push_screen(_PromptScreen("Search by name (regex):", current), done)

    def action_rating_filter(self) -> None:
        current = self._rating_filter or RatingFilter(stars=0, at_least=True)

        def done(value: RatingFilter | None) -> None:
            if value is None:
                return
            if value.stars == 0:
                self._rating_filter = None
            else:
                self._rating_filter = value
            self._refill_keeping_place()
            if self._rating_filter is None:
                self._say("rating filter cleared")
            else:
                how = "at least" if self._rating_filter.at_least else "exactly"
                self._say(f"rating filter: {how} {self._rating_filter.stars} star(s)")

        self.app.push_screen(RatingFilterScreen(current), done)

    def action_cycle_view(self) -> None:
        self._view_index = (self._view_index + 1) % 3
        self._favourite_mode = ("all", "favs", "non-favs")[self._view_index]
        self._refill_keeping_place()
        label = ("all records", "favourites only", "non-favourites only")[
            self._view_index
        ]
        self._say(f"view: {label}")

    def action_sort_cycle(self) -> None:
        idx = self._sort_cycle.index(self._sort)
        self._sort = self._sort_cycle[(idx + 1) % len(self._sort_cycle)]
        self._refill_keeping_place()
        self._say(f"sort: {self._sort}")

    # --- file import chain -------------------------------------------------

    def _chain_is_live(self) -> bool:
        return self._import_token is not None

    @property
    def chain_live(self) -> bool:
        return self._chain_live

    def action_import(self) -> None:
        """Import records from a file into the library (``I``)."""
        if self._chain_is_live():
            self._say("busy — a chain is live", refused=True)
            return
        if self._capture_busy():
            self._say("busy", refused=True)
            return

        import_folder = getattr(self.app, "_import_folder", None)

        def on_picked(path: str | None) -> None:
            if not path:
                return
            try:
                source = sysex.read_library(path)
            except Exception as exc:
                self._set_status(
                    f"could not read {_literal(path)}: {_literal(exc)}", refused=True
                )
                return
            self._choose_policy(lambda policy: self._start_import(path, source, policy))

        from x5ded.transferui import FilePickerScreen

        if import_folder is not None:
            self.app.push_screen(FilePickerScreen(path=str(import_folder)), on_picked)
        else:
            self.app.push_screen(FilePickerScreen(), on_picked)

    action_import_file = action_import

    def _choose_policy(self, chosen: Any) -> None:
        def answered(index: int | None) -> None:
            if index is not None:
                chosen(self._POLICIES[index])

        self.app.push_screen(
            ChoiceScreen("Duplicate policy", list(self._POLICY_CHOICES), current=3),
            answered,
        )

    def _start_import(self, path: Any, source: Any, policy: str) -> None:
        source_kind = "sqs" if str(path).lower().endswith(".sqs") else "syx"
        items: list[tuple[int, str, bytes, str, Any]] = []
        for bank in getattr(source, "banks", ()):
            records = list(getattr(bank, "records", ()))
            try:
                records = sorted(
                    records,
                    key=lambda r: (
                        r.slot is None,
                        0 if r.slot is None else r.slot,
                    ),
                )
            except Exception:
                pass
            for lr in records:
                slot = 0 if getattr(lr, "slot", None) is None else lr.slot
                name = m.decode_name(lr.record[: m.NAME_LEN])
                kind = lr.kind

                def make_insert(lr=lr, bank=bank, kind=kind) -> Any:
                    def insert() -> int:
                        return self.library.insert_record(
                            lr.record,
                            kind=kind,
                            source_kind=source_kind,
                            source_path=str(path),
                            source_slot=getattr(lr, "slot", None),
                            source_label=getattr(bank, "label", ""),
                        )

                    return insert

                items.append((slot, name, lr.record, kind, make_insert()))

        token = object()
        self._import_token = token
        self._chain_token = token
        self._chain_live = True
        self._run_inserts(items, policy, token)

    def _run_inserts(  # noqa: C901, PLR0915
        self, items: list[Any], policy: str, token: object
    ) -> None:
        inserted = 0
        skipped_full = 0
        skipped_fx = 0
        warnings = 0
        inserted_ids: list[int] = []

        def remember(insert: Any) -> None:
            nonlocal inserted
            row_id = insert()
            if row_id is not None:
                inserted_ids.append(int(row_id))
            inserted += 1

        def finish_normal() -> None:
            nonlocal inserted
            self._refill_keeping_place()
            self._set_status(
                f"inserted {inserted}, skipped {skipped_full + skipped_fx}, "
                f"warnings {warnings}"
            )
            self._import_token = None
            self._chain_token = None
            self._chain_live = False

        def finish_stopped(reverted: bool) -> None:
            nonlocal inserted
            count = len(inserted_ids)
            if reverted:
                for row_id in inserted_ids:
                    with contextlib.suppress(Exception):
                        self.library.discard(row_id)
                inserted = 0
            self._refill_keeping_place()
            if reverted:
                self._set_status(f"stopped: reverted {count} inserted row(s)")
            else:
                self._set_status(f"stopped: kept {inserted} inserted row(s)")
            self._import_token = None
            self._chain_token = None
            self._chain_live = False

        def ask_stop(resume: Any) -> None:
            if token is not self._import_token:
                return
            if not inserted_ids:
                finish_stopped(False)
                return
            choices = [
                f"keep the {len(inserted_ids)} row(s) already inserted",
                f"revert the {len(inserted_ids)} row(s) this run inserted",
            ]

            def answered(index: int | None) -> None:
                if token is not self._import_token:
                    return
                if index is None:
                    resume()
                elif index == 0:
                    finish_stopped(False)
                else:
                    finish_stopped(True)

            self.app.push_screen(
                ChoiceScreen("Stop this import?", choices, current=0), answered
            )

        def _skip_match(matches: list[Any], pol: str) -> Any:
            if pol == "discard-sound":
                for match in matches:
                    if match.tier in ("full", "fx-only"):
                        return match
                return None
            if pol == "discard-full":
                return next((match for match in matches if match.tier == "full"), None)
            return None

        def advance(i: int) -> None:  # noqa: C901
            nonlocal inserted, skipped_full, skipped_fx, warnings
            if token is not self._import_token:
                return
            if i >= len(items):
                finish_normal()
                return

            slot, name, record, kind, insert = items[i]
            matches = (
                [] if policy == "bypass" else self.library.find_matches(record, kind)
            )

            if policy in ("discard-full", "discard-sound"):
                skipped = _skip_match(matches, policy)
                if skipped is not None:
                    if skipped.tier == "full":
                        skipped_full += 1
                    else:
                        skipped_fx += 1
                    advance(i + 1)
                    return
                remember(insert)
                advance(i + 1)
                return

            if not matches:
                remember(insert)
                advance(i + 1)
                return

            def ask_match(mi: int) -> None:
                nonlocal inserted, skipped_full, skipped_fx, warnings
                if token is not self._import_token:
                    return
                if mi >= len(matches):
                    remember(insert)
                    advance(i + 1)
                    return
                match = matches[mi]

                def on_answer(answer: bool | None) -> None:
                    nonlocal inserted, skipped_full, skipped_fx, warnings
                    if getattr(screen, "stopped", False):
                        ask_stop(lambda: ask_match(mi))
                        return
                    if answer:
                        ask_match(mi + 1)
                        return
                    if match.tier == "full":
                        skipped_full += 1
                    else:
                        skipped_fx += 1
                    advance(i + 1)

                screen = ConfirmScreen(
                    f"{self._dup_prompt(slot, name, match)} · q/esc stops the import",
                    confirm="Insert",
                    cancel="Discard",
                )
                self.app.push_screen(screen, on_answer)

            ask_match(0)

        advance(0)

    def _dup_prompt(self, slot: int, name: str, match: Any) -> str:
        tier_text = self._DUPE_TEXT.get(match.tier, match.tier)
        if match.tier == "full" and getattr(match, "names_differ", False):
            tier_text += "; names differ"
        return (
            f"slot {slot:03d} "
            f'"{_literal(name)}" matches row '
            f'{match.row.id} "{_literal(match.row.name)}": '
            f"{tier_text}"
        )

    def _skip_match(self, matches: list[Any], policy: str) -> Any:
        if policy == "discard-sound":
            for match in matches:
                if match.tier in ("full", "fx-only"):
                    return match
            return None
        if policy == "discard-full":
            return next((match for match in matches if match.tier == "full"), None)
        return None

    def action_toggle_write_gate(self) -> None:
        gate = self._write_gate
        if not isinstance(gate, EditGate):
            self._say("this screen has no write gate to toggle", refused=True)
            return
        gate.toggle()
        with contextlib.suppress(Exception):
            status = self.query_one("#library-status", Static)
            status.set_class(False, "refused")
        self._say(gate.describe())

    def action_erase(self) -> None:
        if self._chain_is_live():
            self._say("busy — a chain is live", refused=True)
            return
        row = self._cursor_record()
        if row is None:
            self._say("no record selected", refused=True)
            return

        def done(confirmed: bool | None) -> None:
            if not confirmed:
                return
            try:
                self._library.discard(row.id)
            except (ValueError, KeyError) as exc:
                self._say(_literal(exc), refused=True)
                return
            self._refill_keeping_place()
            self._say(f"erased record {row.id}")

        self.app.push_screen(
            ConfirmScreen(
                f"Erase library record {row.id} ({_literal(row.name)})?",
                danger=True,
            ),
            lambda result: done(bool(result) if result is not None else False),
        )

    def action_close(self) -> None:
        if self._chain_is_live():
            self._say("busy — a chain is live", refused=True)
            return
        if self._search is not None:
            self._search = None
            self._refill_keeping_place()
            self._say("search cleared")
            return
        if self._rating_filter is not None:
            self._rating_filter = None
            self._refill_keeping_place()
            self._say("rating filter cleared")
            return
        if self._view_index != 0:
            self._view_index = 0
            self._favourite_mode = "all"
            self._refill_keeping_place()
            self._say("view: all records")
            return
        self.dismiss(None)

    def on_unmount(self) -> None:
        self._import_token = None
        self._chain_token = None
        self._chain_live = False

    # --- aliases ----------------------------------------------------------

    def _refresh(self) -> None:
        self._refill_keeping_place()

    # _capture_busy not needed for T8 but kept as a seam for later tasks.
    def _capture_busy(self) -> bool:
        check = self._is_busy
        if callable(check):
            try:
                if check():
                    return True
            except Exception:
                return True
        if self._exchange is not None and self._exchange.locked():
            return True
        gate = self._busy_gate
        return gate is not None and (gate.check() is not None or gate.is_busy())

    # Aliases for callers/tests that name the screen differently.


LibraryBrowserScreen = LibraryScreen
SyxLibraryScreen = LibraryScreen
LibraryBrowser = LibraryScreen
