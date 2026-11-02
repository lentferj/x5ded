# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""A modal picker for choosing a Bank A or Bank G program.

Bank A rows show the catalog name; Bank G rows show the GM standard name
(:mod:`x5.gm`) when the catalog has nothing. The picker owns no device and
never writes: Enter dismisses with ``(bank_id, program_change)``.
"""

from __future__ import annotations

from typing import Any, ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import DataTable, Static

from vinsynlib.favorites import rating_cell
from vinsynlib.ui.modals import RatingFilter, RatingFilterScreen
from x5 import gm

__all__ = ["SoundPickerScreen"]


class SoundPickerScreen(ModalScreen[tuple[str, int] | None]):
    """Pick one program. Dismisses with ``(bank_id, program_change)``."""

    BINDINGS: ClassVar[list[Any]] = [
        Binding("enter", "confirm", "Confirm", priority=True),
        Binding("escape", "cancel", "Cancel"),
        Binding("q", "cancel", "Cancel"),
        Binding("f", "toggle_favorite", "Favourite"),
        Binding("F", "toggle_favourites_view", "Favourites only"),
        Binding("V", "rating_filter", "Rating filter"),
    ]

    DEFAULT_CSS = """
    SoundPickerScreen { align: center middle; }
    SoundPickerScreen > Vertical {
        width: 90%; height: 80%; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    SoundPickerScreen DataTable { height: 1fr; }
    SoundPickerScreen .status { height: auto; padding: 0 1; }
    SoundPickerScreen .status.refused {
        background: $error; color: $text; text-style: bold;
    }
    """

    def __init__(  # noqa: PLR0913
        self,
        slots: list[Any],
        *,
        catalog: Any = None,
        favorites: Any = None,
        current: int = 0,
        current_bank: str = "A",
        slots_g: list[Any] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._slots: list[Any] = list(slots)
        self._slots_g: list[Any] = list(slots_g) if slots_g else []
        self.catalog = catalog
        self.favorites = favorites
        self.rating_filter: RatingFilter | None = None
        self._favourites_only: bool = False
        self.view_mode: str = "all"
        self._current_pc: int = current
        self._current_bank: str = current_bank
        self._table: DataTable[Any] | None = None
        self._status: Static | None = None
        #: Visible slots, in table order but without header rows.
        self._current: list[Any] = []
        #: One entry per table row; None marks a section header.
        self._row_entries: list[Any | None] = []
        self._filling: bool = False

    def compose(self) -> ComposeResult:
        with Vertical():
            table: DataTable[Any] = DataTable(id="slot-table", cursor_type="row")
            self._table = table
            table.add_column("marker", key="marker")
            table.add_column("slot", key="slot")
            table.add_column("name", key="name")
            table.add_column("rating", key="rating")
            table.add_column("PC", key="pc")
            yield table
            self._status = Static("", id="status", classes="status")
            yield self._status

    def on_mount(self) -> None:
        self._refresh(keep_program=(self._current_bank, self._current_pc))
        if self._table is not None:
            self._table.focus()

    def _base_entries(self) -> list[Any]:
        if self._favourites_only and self.favorites is not None:
            return [
                slot
                for slot in (*self._slots, *self._slots_g)
                if slot.number in self.favorites.keys_for_bank(slot.bank_id)
            ]
        return [*self._slots, *self._slots_g]

    def _by_rating(self, entries: list[Any]) -> list[Any]:
        if self.rating_filter is None:
            return list(entries)
        out: list[Any] = []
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

    def _visible(self) -> list[Any]:
        return self._by_rating(self._base_entries())

    def _favourite_keys(self, bank_id: str) -> set[int]:
        if self.favorites is None:
            return set()
        return self.favorites.keys_for_bank(bank_id)

    def _rating_of(self, slot: Any) -> int:
        if self.favorites is None:
            return 0
        fav = self.favorites.get(slot.bank_id, slot.number)
        return fav.rating if fav is not None else 0

    def _name_of(self, slot: Any) -> str:
        if self.catalog is not None:
            name = self.catalog.display_name(slot.bank_id, slot.program_change)
            if name:
                return name
        if slot.bank_id == "G":
            return gm.name(slot.bank_id, slot.program_change) or ""
        return ""

    def _add_slot_row(self, table: DataTable[Any], slot: Any) -> None:
        marker = "♥" if slot.number in self._favourite_keys(slot.bank_id) else ""
        table.add_row(
            marker,
            slot.display,
            self._name_of(slot),
            rating_cell(self._rating_of(slot)),
            str(slot.program_change),
            key=slot.key,
        )
        self._row_entries.append(slot)

    def _add_header_row(self, table: DataTable[Any], text: str, key: str) -> None:
        table.add_row(text, "", "", "", "", key=key)
        self._row_entries.append(None)

    def _keep_target(self) -> tuple[str, int] | None:
        table = self._table
        row = table.cursor_row if table is not None else None
        if row is None or not (0 <= row < len(self._row_entries)):
            return None
        entry = self._row_entries[row]
        if entry is None:
            return None
        return (entry.bank_id, entry.program_change)

    def _grouped(self) -> list[tuple[str, list[Any]]]:
        groups: dict[str, list[Any]] = {}
        for slot in self._visible():
            groups.setdefault(slot.bank_id, []).append(slot)
        return [
            (bank_id, groups[bank_id]) for bank_id in ("A", "G") if bank_id in groups
        ]

    def _refresh(self, keep_program: tuple[str, int] | int | None = None) -> None:
        table = self._table
        if table is None:
            return
        if keep_program is None:
            keep_program = self._keep_target()
        elif isinstance(keep_program, int):
            keep_program = ("A", keep_program)

        self._filling = True
        try:
            table.clear()
            grouped = self._grouped()
            both = len(grouped) > 1
            self._current = [slot for _, entries in grouped for slot in entries]
            self._row_entries = []
            for bank_id, entries in grouped:
                if both:
                    label = (
                        "Bank A (A00-A99)"
                        if bank_id == "A"
                        else "Bank G (GM, G001-G136)"
                    )
                    self._add_header_row(table, label, f"header-{bank_id}")
                for slot in entries:
                    self._add_slot_row(table, slot)
        finally:
            self._filling = False

        if not self._current:
            return
        self._move_cursor(table, keep_program)

    def _move_cursor(self, table: DataTable[Any], keep: tuple[str, int] | None) -> None:
        target_row = 0
        if keep is not None:
            for index, entry in enumerate(self._row_entries):
                if (
                    entry is not None
                    and entry.bank_id == keep[0]
                    and entry.program_change == keep[1]
                ):
                    target_row = index
                    break
        self._filling = True
        try:
            table.move_cursor(row=target_row)
        finally:
            self._filling = False
        try:
            table.focus()
        except Exception:
            pass

    def _entry_at_cursor(self) -> Any | None:
        table = self._table
        row = table.cursor_row if table is not None else None
        if row is None or not (0 <= row < len(self._row_entries)):
            return None
        return self._row_entries[row]

    def action_confirm(self) -> None:
        slot = self._entry_at_cursor()
        if slot is None:
            return
        self.dismiss((slot.bank_id, slot.program_change))

    def action_cancel(self) -> None:
        self.dismiss(None)

    def action_toggle_favorite(self) -> None:
        if self.favorites is None:
            self._say("no favourites database", refused=True)
            return
        slot = self._entry_at_cursor()
        if slot is None:
            return
        name = self._name_of(slot)
        now = self.favorites.toggle(slot.bank_id, slot.number, name=name)
        self._say(f"{'favourited' if now else 'unfavourited'} {name}")
        self._refresh(keep_program=(slot.bank_id, slot.program_change))

    def action_toggle_favourites_view(self) -> None:
        if self.favorites is None:
            self._say("no favourites database", refused=True)
            return
        self._favourites_only = not self._favourites_only
        self.view_mode = "favourites" if self._favourites_only else "all"
        self._say("favourites only" if self._favourites_only else "all programs")
        self._refresh()

    # Aliases for callers/tests that use app-style names.
    action_cycle_favorites = action_toggle_favourites_view
    action_toggle_favorites = action_toggle_favourites_view
    action_toggle_favourites = action_toggle_favourites_view
    action_toggle_favourite = action_toggle_favorite

    def action_rating_filter(self) -> None:
        if self.favorites is None:
            self._say("no favourites database", refused=True)
            return
        current = self.rating_filter or RatingFilter(stars=0, at_least=False)

        def apply(value: RatingFilter | None) -> None:
            if value is None:
                return
            if value.stars == 0 and value.at_least:
                self.rating_filter = None
                self._say("rating filter cleared")
            else:
                self.rating_filter = value
                if value.at_least:
                    self._say(f"rating filter: at least {value.stars} star(s)")
                else:
                    self._say(f"rating filter: exactly {value.stars} star(s)")
            self._refresh()

        self.app.push_screen(RatingFilterScreen(current), apply)

    def _say(self, message: str, *, refused: bool = False) -> None:
        status = self._status
        if status is None:
            try:
                status = self.query_one("#status", Static)
            except Exception:
                status = None
        if status is None:
            return
        prefix = "[b]refused[/b] · " if refused else ""
        status.update(prefix + message)
        try:
            if refused:
                status.add_class("refused")
            else:
                status.remove_class("refused")
        except Exception:
            pass

    @property
    def table(self) -> DataTable[Any] | None:
        return self._table

    @property
    def status(self) -> Static | None:
        return self._status

    def on_data_table_row_highlighted(self, event: Any) -> None:
        if self._filling:
            return
        return
