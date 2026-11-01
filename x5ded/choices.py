# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""A choice list with one owner for row navigation.

The shared vinsynlib ChoiceScreen handles up/down in an ``on_key`` message
handler while the focused DataTable also handles them. Both run, so the
cursor and the ``[x]`` marker drift apart. This screen lets the DataTable own
navigation and updates the marker from RowHighlighted instead.
"""

from __future__ import annotations

from typing import Any, ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import ModalScreen
from textual.widgets import DataTable, Label

from vinsynlib.ui.protocol import AppProtocol

__all__ = ["ChoiceScreen"]


class ChoiceScreen(ModalScreen[int | None]):
    """A modal list where enter returns the focused row's index."""

    BINDINGS: ClassVar[list[Any]] = [
        Binding("escape", "cancel", "Cancel"),
        Binding("enter", "confirm", "Confirm", priority=True),
    ]

    def __init__(
        self,
        title: str,
        choices: list[str],
        current: int = 0,
        *,
        status_message: str = "",
        id: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(id=id, **kwargs)
        self._title = title
        self._choices = choices
        self._current = max(0, min(current, len(choices) - 1)) if choices else 0
        self._status_message = status_message
        self._table: DataTable[Any] | None = None
        self._row_keys: list[Any] = []
        self._marker_col: Any = None

    def compose(self) -> ComposeResult:
        yield Label(self._title, id="choice-title")
        table: DataTable[Any] = DataTable(id="choice-table", cursor_type="row")
        self._marker_col = table.add_column("marker", key="marker", width=4)
        table.add_column("choice", key="choice")
        for index, choice in enumerate(self._choices):
            marker = "[x]" if index == self._current else "[ ]"
            self._row_keys.append(table.add_row(marker, choice, key=str(index)))
        self._table = table
        yield table

    def on_mount(self) -> None:
        if self._table is not None:
            self._table.move_cursor(row=self._current)
            self._table.focus()
        if self._status_message:
            self._notify(self._status_message)

    def on_data_table_row_highlighted(self, event: Any) -> None:
        table = getattr(event, "data_table", None)
        if self._table is not None and table is self._table:
            self._current = self._table.cursor_row
            self._refresh_marker()

    def action_confirm(self) -> None:
        if self._choices:
            self.dismiss(self._current)
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def _refresh_marker(self) -> None:
        if self._table is None or self._marker_col is None:
            return
        for index, row_key in enumerate(self._row_keys):
            marker = "[x]" if index == self._current else "[ ]"
            self._table.update_cell(row_key, self._marker_col, marker)

    def _notify(self, message: str) -> None:
        app = self.app
        if isinstance(app, AppProtocol):
            app.notify_status(message)
