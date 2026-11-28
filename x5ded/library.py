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
from functools import partial
from typing import Any, ClassVar

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.markup import escape as markup_escape
from textual.screen import ModalScreen
from textual.widgets import DataTable, Static

from vinsynlib.favorites import rating_cell
from vinsynlib.ui.confirm import ConfirmScreen as _BaseConfirmScreen
from vinsynlib.ui.modals import ChoiceScreen, RatingFilter, RatingFilterScreen
from x5 import config as cfg
from x5 import messages as m
from x5 import sysex, syxdb
from x5ded.gate import EditGate
from x5ded.loading import LoadingScreen

# x5ded's config module does not expose the boolean reader; the ui-state
# store has one, so make it reachable under the same name the rest of the
# family uses.
if not hasattr(cfg, "load_ui_bool"):
    try:
        cfg.load_ui_bool = cfg._settings.load_ui_bool  # type: ignore[attr-defined]
    except Exception:  # pragma: no cover
        pass
if not hasattr(cfg, "load_ui_state"):
    try:
        cfg.load_ui_state = cfg._settings.load_ui_state  # type: ignore[attr-defined]
    except Exception:  # pragma: no cover
        pass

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
        Binding("l", "preview", "Preview"),
        Binding("a", "toggle_auto_preview", "Auto-preview"),
        Binding("p", "toggle_auto_play", "Auto-play"),
        Binding("i", "send", "Send to unit"),
        Binding("c", "capture", "Capture from unit"),
        Binding("D", "dedupe", "Dedupe"),
        Binding("E", "erase", "Erase"),
        Binding("escape", "close", "Close"),
        Binding("q", "close", "Close"),
    ]

    def __init__(  # noqa: PLR0913, PLR0915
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
        send_handler: Any = None,
    ) -> None:
        super().__init__()
        self._library = _coerce_library(library)
        self._favorites = favorites
        self._write_gate = write_gate
        self._ui_state_path = ui_state_path
        self._device = device
        self._exchange = exchange
        self._busy_gate = busy_gate
        self._is_busy = is_busy
        self._send_handler = send_handler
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
        self._capture_token: object | None = None
        self._capture_policy: str = "per-hit"
        self._chain_token: object | None = None
        self._chain_live: bool = False
        # Dedupe chain state.
        self._dedupe_token: object | None = None
        self._dedupe_active: bool = False
        self._dedupe_groups: list[Any] = []
        self._dedupe_index: int = 0
        self._dedupe_kept: int = 0
        self._dedupe_discarded: int = 0

        # Preview + audition state.
        self._auto_preview: bool = False
        self._auto_play: bool = False
        self._preview_token: object | None = None
        self._preview_in_flight: bool = False
        self._preview_timer: Any = None
        self._preview_anchor_id: int | None = None
        self._preview_anchor_pending: bool = False

        # Persisted toggles: load them with an explicit path, never default.
        if self._ui_state_path:
            try:
                settings = getattr(cfg, "_settings", None)
                if settings is not None and hasattr(settings, "load_ui_bool"):
                    value = settings.load_ui_bool(
                        "library.autopreview", self._ui_state_path, default=False
                    )
                    if isinstance(value, bool):
                        self._auto_preview = value
                    value = settings.load_ui_bool(
                        "library.autoplay", self._ui_state_path, default=False
                    )
                    if isinstance(value, bool):
                        self._auto_play = value
            except Exception:
                pass

    # --- accessors ---------------------------------------------------------

    @property
    def library(self) -> syxdb.SyxLibrary:
        return self._library

    @property
    def write_gate(self) -> Any:
        return self._write_gate

    @property
    def send_handler(self) -> Any:
        return self._send_handler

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
        self._cancel_preview_timer()
        self._preview_anchor_pending = True
        self._preview_anchor_id = self._cursor_id()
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

    def on_data_table_row_highlighted(self, event) -> None:  # noqa: PLR0911
        if getattr(event.data_table, "id", None) != "library-table":
            return
        self._update_detail()

        # A table rebuild is not a cursor move: the refill re-highlights the
        # row it kept, which must not fire auto-preview (pressing f would
        # otherwise make a sound).
        self._cancel_preview_timer()
        if self._preview_anchor_pending:
            self._preview_anchor_pending = False
            if self._cursor_id() == self._preview_anchor_id:
                return

        if not self._auto_preview:
            return
        try:
            if self.app.screen is not self:
                return
        except Exception:
            return
        if self._chain_is_live() or self._capture_busy() or self._preview_in_flight:
            return
        gate = self._write_gate
        if not isinstance(gate, EditGate) or not gate.armed:
            return
        if self._cursor_record() is None:
            return
        self._preview_timer = self.set_timer(0.5, self._fire_auto_preview)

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

    def _choose_policy(self, chosen: Any, on_cancel: Any = None) -> None:
        def answered(index: int | None) -> None:
            if index is not None:
                chosen(self._POLICIES[index])
            elif callable(on_cancel):
                on_cancel()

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
        self, items: list[Any], policy: str, token: object, suffix: str = ""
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
                f"warnings {warnings}{suffix}"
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
                self._set_status(f"stopped: reverted {count} inserted row(s){suffix}")
            else:
                self._set_status(f"stopped: kept {inserted} inserted row(s){suffix}")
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

    # --- device capture ----------------------------------------------------

    def action_capture(self) -> None:
        """Capture Banks A and C into the library (``c``).

        The policy screen comes first. The busy check is repeated when it
        closes, because a device action may have started while the user was
        choosing. Bank G has no dump request and is never asked for.
        """
        if self._chain_is_live():
            self._say("busy — a chain is live", refused=True)
            return
        if self._device is None or self._exchange is None:
            self._say("capture needs a device", refused=True)
            return
        if self._capture_busy():
            self._say("busy — capture refused: the device is busy", refused=True)
            return
        self._say("choose a duplicate policy for device capture")
        self._choose_policy(self._start_capture, lambda: self._say("capture cancelled"))

    def _start_capture(self, policy: str) -> None:
        """Claim the exchange on the main thread, then spawn the reader.

        Both banks are read in one sweep, A then C; a refused dump is named
        and the other bank is still inserted. The token is shared with the
        insert chain, so a stale callback and a second ``c`` are both refused.
        """
        if self._chain_is_live() or self._capture_busy():
            self._say(
                "busy — capture refused: a device action started while "
                "you were choosing",
                refused=True,
            )
            return
        exchange = self._exchange
        if exchange is None or not exchange.acquire(blocking=False):
            self._say("busy — capture refused: the exchange is held", refused=True)
            return
        token = object()
        self._capture_token = token
        self._capture_policy = policy
        self._import_token = token
        self._chain_token = token
        self._chain_live = True
        self.app.push_screen(LoadingScreen("Reading Banks A and C..."))
        self._capture_worker(token)

    @work(thread=True)
    def _capture_worker(self, token: object) -> None:
        """**MIDI only.** Read the two whole banks; the main thread stores them.

        The exchange was claimed before this worker existed; this is where it
        is freed. Nothing here looks at the library, the favourites or the
        busy state: readings and failures go back through ``call_from_thread``.
        """
        readings: list[tuple[str, list[bytes]]] = []
        failures: list[str] = []
        gate = self._busy_gate
        context = gate if gate is not None else contextlib.nullcontext()
        try:
            with context:
                for bank_id in ("A", "C"):
                    try:
                        dump = self._device.read_bank_dump(bank_id)
                        records = [bytes(record) for record in dump.records]
                    except Exception as exc:
                        # A refused dump leaves no invented bytes behind.
                        # The banks are independent, so keep reading.
                        failures.append(f"device {bank_id}: {exc}")
                        continue
                    readings.append((bank_id, records))
        finally:
            self._exchange.release()
        self.app.call_from_thread(self._capture_done, token, readings, failures)

    def _capture_annotations(
        self, readings: list[tuple[str, list[bytes]]]
    ) -> dict[tuple[str, int], Any]:
        """The injected favourites for these slots, read on this thread.

        Bank A and C slots are numbered from zero, which is the key the
        favourites store uses too. A screen with no injected store reads
        nothing, so a demo capture never opens the user's real favourites.
        """
        store = self._favorites
        if store is None:
            return {}
        found: dict[tuple[str, int], Any] = {}
        for bank_id, records in readings:
            try:
                slots = list(store.keys_for_bank(bank_id))
            except Exception:  # a broken injected store is not a device error
                continue
            for slot in slots:
                if not 0 <= slot < len(records):
                    continue
                try:
                    entry = store.get(bank_id, slot)
                except Exception:
                    entry = None
                if entry is not None:
                    found[(bank_id, slot)] = entry
        return found

    def _insert_captured(
        self, record: bytes, kind: str, bank_id: str, slot: int, entry: Any
    ) -> int:
        """Store one captured slot, copying its favourite annotations once.

        The copy is a snapshot: a later change in either store does not
        follow the other, and a duplicate skipped by the policy leaves its
        surviving row untouched.
        """
        return self.library.insert_record(
            record,
            kind=kind,
            source_kind="device",
            source_path="",
            source_slot=slot,
            source_label=f"device {bank_id}",
            favourite=entry is not None,
            rating=0 if entry is None else entry.rating,
            tags="" if entry is None else entry.tags,
            note="" if entry is None else entry.note,
        )

    def _capture_done(
        self,
        token: object,
        readings: list[tuple[str, list[bytes]]],
        failures: list[str],
    ) -> None:
        """On the main thread: copy the annotations, then run the inserts."""
        if isinstance(self.app.screen, LoadingScreen):
            self.app.pop_screen()
        if token is not self._capture_token:
            return
        annotations = self._capture_annotations(readings)
        items: list[Any] = []
        for bank_id, records in readings:
            kind = "program" if bank_id == "A" else "combination"
            for slot, record in enumerate(records):
                name = m.decode_name(record[: m.NAME_LEN])
                entry = annotations.get((bank_id, slot))
                insert = partial(
                    self._insert_captured, record, kind, bank_id, slot, entry
                )
                items.append((slot, name, record, kind, insert))
        suffix = ""
        if failures:
            named = "; ".join(_literal(failure) for failure in failures)
            suffix = f"; failed: {named}"
        self._run_inserts(items, self._capture_policy, token, suffix)

    def action_dedupe(self) -> None:
        """Dedupe stored content (``D``): scan, report, walk groups."""
        if self._chain_is_live():
            self._say("busy — a chain is live", refused=True)
            return
        try:
            groups = self._library.duplicate_groups()
        except Exception as exc:
            self._say(_literal(exc), refused=True)
            return
        if not groups:
            self._say("no duplicates")
            return

        # Report every group before walking them.
        report_lines: list[str] = []
        for group in groups:
            pairs = group.with_tiers()
            group_rows = [group.best] + [row for row, _ in pairs[1:]]
            group_names = self._library.display_names(group_rows)
            best_name = group_names.get(group.best.id, group.best.name)
            report_lines.append(f"group: {group.kind} sound digest {group.digest[:12]}")
            stars = rating_cell(group.best.rating)
            fav = "♥" if group.best.favourite else ""
            report_lines.append(
                f"  best {group.best.id} {_literal(best_name)} {stars} {fav}".rstrip()
            )
            for row, tier in pairs[1:]:
                text = self._DUPE_TEXT.get(tier, tier)
                if tier == "full" and row.name != group.best.name:
                    text += "; names differ"
                row_name = group_names.get(row.id, row.name)
                report_lines.append(f"  {row.id} {_literal(row_name)} {text}")
        self._set_status("\n".join(report_lines))

        token = object()
        self._dedupe_token = token
        self._dedupe_active = True
        self._import_token = token
        self._chain_token = token
        self._chain_live = True
        self._dedupe_groups = list(groups)
        self._dedupe_index = 0
        self._dedupe_kept = 0
        self._dedupe_discarded = 0
        self._process_dedupe_group(token)

    def _process_dedupe_group(self, token: object) -> None:  # noqa: C901
        if token is not self._dedupe_token:
            return
        groups = self._dedupe_groups
        if self._dedupe_index >= len(groups):
            self._finish_dedupe(token)
            return
        group = groups[self._dedupe_index]
        pairs = group.with_tiers()
        best = group.best
        names = self._library.display_names([best] + [row for row, _ in pairs[1:]])
        best_name = names.get(best.id, best.name)
        count = len(group.others)
        prompt_lines = [f"best row {best.id} ({_literal(best_name)})"]
        for row, tier in pairs[1:]:
            text = self._DUPE_TEXT.get(tier, tier)
            if tier == "full" and row.name != best.name:
                text += "; names differ"
            row_name = names.get(row.id, row.name)
            prompt_lines.append(f"  row {row.id} ({_literal(row_name)}): {text}")
        prompt = (
            f"Keep row {best.id} '{_literal(best_name)}', "
            f"discard {count} duplicate(s)?\n" + "\n".join(prompt_lines)
        )

        def decided(result: bool | None) -> None:
            if token is not self._dedupe_token:
                return
            if result is True:
                for row, _tier in pairs[1:]:
                    try:
                        self._library.discard(row.id, merge_into=best.id)
                    except (ValueError, KeyError):
                        continue
                    self._dedupe_discarded += 1
                self._dedupe_kept += 1
                self._dedupe_index += 1
                self._process_dedupe_group(token)
            elif result is False:
                self._dedupe_kept += 1 + len(group.others)
                self._dedupe_index += 1
                self._process_dedupe_group(token)
            else:
                # Treat a cancelled popup as skipping the group.
                self._dedupe_kept += 1 + len(group.others)
                self._dedupe_index += 1
                self._process_dedupe_group(token)

        self.app.push_screen(ConfirmScreen(prompt, confirm="Yes", cancel="No"), decided)

    def _finish_dedupe(self, token: object, *, stopped: bool = False) -> None:
        if token is not self._dedupe_token:
            return
        processed = self._dedupe_index
        total_groups = len(self._dedupe_groups)
        kept = self._dedupe_kept
        discarded = self._dedupe_discarded
        self._chain_live = False
        self._chain_token = None
        self._import_token = None
        self._dedupe_token = None
        self._dedupe_active = False
        self._dedupe_groups = []
        self._dedupe_index = 0
        self._dedupe_kept = 0
        self._dedupe_discarded = 0
        self._refill_keeping_place()
        prefix = "dedupe stopped: " if stopped else "dedupe: "
        suffix = " (report only)" if discarded == 0 else ""
        message = (
            f"{prefix}groups {processed} of {total_groups}, "
            f"discarded {discarded}, kept {kept} "
            f"(groups seen {total_groups}, groups resolved {processed}, "
            f"rows discarded {discarded}, rows kept {kept}){suffix}"
        )
        self._say(message)

    def action_send(self) -> None:
        """Send the filtered/selected rows to the unit (``i``).

        The rows on screen become a :class:`x5.sysex.SourceBank` and flow
        through the app's existing ``_prepare_import_plan`` →
        ``WriteConfirmScreen`` → ``_import_worker`` path: gate, destination
        backup, read-back verify, undo entries and the names update are all
        the import path's.  No second writer is introduced and the store is
        not touched.
        """
        if self._chain_is_live():
            self._say("busy — a chain is live", refused=True)
            return
        if self._capture_busy():
            self._say("busy", refused=True)
            return
        if not self._rows:
            self._say("nothing to send", refused=True)
            return
        gate = self._write_gate
        if not isinstance(gate, EditGate) or not gate.armed:
            message = (
                gate.refuse("the send")
                if isinstance(gate, EditGate)
                else "write gate locked — press w to arm it"
            )
            self._say(message, refused=True)
            return
        bank = self._build_send_source_bank()
        if bank is None:
            return
        handler = self._resolve_send_handler()
        if handler is None:
            self._say("send is not wired", refused=True)
            return
        self.dismiss(None)
        try:
            handler(bank)
        except TypeError:
            try:
                handler(self, bank)
            except Exception as exc:
                with contextlib.suppress(Exception):
                    self.app.notify_status(f"send: {exc}", refused=True)  # type: ignore[attr-defined]
        except Exception as exc:
            with contextlib.suppress(Exception):
                self.app.notify_status(f"send: {exc}", refused=True)  # type: ignore[attr-defined]

    action_send_selection = action_send

    def _build_send_source_bank(self) -> Any:
        rows = sorted(self._rows, key=lambda row: getattr(row, "id", 0))
        if not rows:
            self._say("nothing to send", refused=True)
            return None
        kinds = {getattr(row, "kind", None) for row in rows}
        if len(kinds) != 1:
            self._say("send needs a single record kind", refused=True)
            return None
        kind = next(iter(kinds))
        if kind not in ("program", "combination"):
            self._say("nothing to send", refused=True)
            return None
        function = (
            m.Function.PROGRAM_DUMP
            if kind == "program"
            else m.Function.COMBINATION_PARAMETER_DUMP
        )
        records: list[Any] = []
        for ordinal, row in enumerate(rows):
            slot = getattr(row, "source_slot", None)
            if (
                isinstance(slot, bool)
                or not isinstance(slot, int)
                or not (0 <= slot <= 99)
            ):
                slot = ordinal
            records.append(
                sysex.LibraryRecord(
                    function=function,
                    kind=kind,
                    slot=slot,
                    record=bytes(row.record),
                    source=(
                        getattr(row, "source_label", "") or getattr(row, "name", "")
                    ),
                )
            )
        return sysex.SourceBank(
            index=0, kind=kind, label="library selection", records=tuple(records)
        )

    def _resolve_send_handler(self) -> Any:
        """The injected hand-off, or ``None`` when the screen was built bare."""
        return self._send_handler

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
            if self._dedupe_token is not None:
                self._say("busy — a chain is live; dedupe in progress", refused=True)
            else:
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

    def _cancel_preview_timer(self) -> None:
        if self._preview_timer is not None:
            with contextlib.suppress(Exception):
                self._preview_timer.stop()
            self._preview_timer = None

    def _fire_auto_preview(self) -> None:
        self._preview_timer = None
        try:
            if self.app.screen is not self:
                return
        except Exception:
            return
        if not self._auto_preview:
            return
        if self._chain_is_live() or self._capture_busy() or self._preview_in_flight:
            return
        gate = self._write_gate
        if not isinstance(gate, EditGate) or not gate.armed:
            return
        row = self._cursor_record()
        if row is None:
            return
        self._start_preview(row, autoplay=self._auto_play)

    def _start_preview(self, row: Any, *, autoplay: bool) -> None:
        gate = self._write_gate
        if not isinstance(gate, EditGate) or not gate.armed:
            message = (
                gate.refuse("the preview")
                if isinstance(gate, EditGate)
                else "write gate locked — press w to arm it"
            )
            self._say(message, refused=True)
            return
        if self._chain_is_live():
            self._say("preview: busy — a chain is live", refused=True)
            return
        if self._capture_busy() or self._preview_in_flight:
            self._say("preview: busy", refused=True)
            return
        exchange = self._exchange
        if exchange is not None and not exchange.acquire(blocking=False):
            self._say("preview: busy", refused=True)
            return
        if row is None:
            self._say("preview: no record", refused=True)
            if exchange is not None:
                exchange.release()
            return
        device = self._device
        if device is None:
            self._say("preview: no device", refused=True)
            if exchange is not None:
                exchange.release()
            return
        token = object()
        self._preview_token = token
        self._preview_in_flight = True
        self._say("loading preview into the edit buffer…")
        self._preview_worker(token, row, bool(autoplay))

    @work(thread=True)
    def _preview_worker(self, token: object, row: Any, autoplay: bool) -> None:  # noqa: C901, PLR0912
        failure: BaseException | None = None
        readback: bytes | None = None
        autoplay_failure: BaseException | None = None
        raw = bytes(getattr(row, "record", b""))
        kind = getattr(row, "kind", None)
        device = self._device
        try:
            gate = self._busy_gate
            context = gate if gate is not None else contextlib.nullcontext()
            with context:
                if device is None:
                    raise RuntimeError("no device")
                if kind == "program":
                    device.load_program_edit_buffer(raw)
                elif kind == "combination":
                    device.load_combination_edit_buffer(raw)
                else:
                    raise RuntimeError(f"unknown record kind {kind!r}")

                if kind == "combination":
                    try:
                        readback = bytes(device.current_combination())
                    except Exception:
                        readback = None
                else:
                    try:
                        rb = device.current_program()
                        readback = bytes(rb)
                    except Exception:
                        readback = None

                if autoplay:
                    # The load itself is already acknowledged or raised; the
                    # read-back is a separate report. The audition plays the
                    # edit buffer, which is what the unit is still in.
                    if hasattr(device, "audition_notes"):
                        device.audition_notes()
                    else:
                        autoplay_failure = RuntimeError("this device has no note path")
        except Exception as exc:
            failure = exc
        finally:
            with contextlib.suppress(Exception):
                if device is not None:
                    if kind == "program":
                        device.switch_mode(m.Mode.PROGRAM)
                    else:
                        device.switch_mode(m.Mode.COMBINATION)
            if self._exchange is not None:
                self._exchange.release()
        if token is not self._preview_token:
            return
        self.app.call_from_thread(
            self._preview_done,
            token,
            raw,
            readback,
            failure,
            bool(autoplay),
            autoplay_failure,
        )

    def _preview_done(  # noqa: PLR0913, PLR0917
        self,
        token: object,
        raw: bytes,
        readback: bytes | None,
        failure: BaseException | None,
        autoplay: bool,
        autoplay_failure: BaseException | None,
    ) -> None:
        if token is not self._preview_token:
            return
        self._preview_in_flight = False
        self._preview_token = None
        if failure is not None:
            self._say(f"preview: {_literal(failure)}", refused=True)
            return
        if readback is None:
            message = "preview mismatch: no read-back available"
        elif len(readback) != len(raw):
            message = (
                f"preview mismatch: length differs "
                f"(sent {len(raw)}, read {len(readback)})"
            )
        elif bytes(readback) == bytes(raw):
            message = "preview: loaded/verified"
        else:
            offsets = [str(i) for i in range(len(raw)) if raw[i] != readback[i]]
            message = "preview mismatch: differing offset(s) " + ", ".join(offsets)
        if autoplay:
            if autoplay_failure is not None:
                message += f"; autoplay failed: {_literal(autoplay_failure)}"
            elif message.startswith("preview: loaded/verified") or message.startswith(
                "preview verified"
            ):
                message += "; notes played"
            elif message.startswith("preview mismatch"):
                pass
        refused = not (
            message.startswith("preview: loaded/verified")
            or message.startswith("preview verified")
        )
        self._say(message, refused=refused)

    def action_preview(self) -> None:
        row = self._cursor_record()
        self._start_preview(row, autoplay=self._auto_play)

    action_load_preview = action_preview

    def action_toggle_auto_preview(self) -> None:
        self._auto_preview = not self._auto_preview
        self._save_preview_options()
        gate = self._write_gate
        locked = not isinstance(gate, EditGate) or not gate.armed
        missing = gate is None
        if self._auto_preview:
            if missing:
                self._say("auto-preview on; no write gate", refused=True)
            elif locked:
                self._say(
                    "auto-preview on; write gate is locked (press w)", refused=True
                )
            else:
                self._say("auto-preview on")
        else:
            self._say("auto-preview off")

    def action_toggle_auto_play(self) -> None:
        self._auto_play = not self._auto_play
        self._save_preview_options()
        self._say("auto-play on" if self._auto_play else "auto-play off")

    def _save_preview_options(self) -> None:
        path = self._ui_state_path
        if not path:
            return
        try:
            cfg.save_ui_state("library.autopreview", self._auto_preview, path)
            cfg.save_ui_state("library.autoplay", self._auto_play, path)
        except Exception:
            pass

    def action_close(self) -> None:
        if self._chain_is_live():
            if self._dedupe_token is not None:
                self._say("busy — a chain is live; dedupe in progress", refused=True)
            else:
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
        self._cancel_preview_timer()
        self._import_token = None
        self._capture_token = None
        self._dedupe_token = None
        self._dedupe_active = False
        self._chain_token = None
        self._chain_live = False
        self._preview_token = None
        self._preview_in_flight = False

    # --- aliases ----------------------------------------------------------

    def _refresh(self) -> None:
        self._refill_keeping_place()

    # The device-busy seam: checked when ``c`` is pressed and again when the
    # policy screen closes, with the app's own _busy callback first.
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
