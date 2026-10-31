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

"""The program-parameter list: a modal table and no MIDI."""

from __future__ import annotations

from typing import Any, ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import DataTable, Static

__all__ = ["ParamsScreen"]


class ParamsScreen(ModalScreen[int | None]):
    """List the verified parameters; enter returns the selected number."""

    BINDINGS: ClassVar[list[Binding]] = [  # type: ignore[assignment]
        Binding("escape", "cancel", "Cancel"),
        Binding("q", "cancel", "Cancel"),
    ]

    DEFAULT_CSS = """
    ParamsScreen { align: center middle; }
    ParamsScreen > Vertical {
        width: 80; height: 80%; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    ParamsScreen .title { margin-bottom: 1; }
    ParamsScreen .hint { margin-bottom: 1; color: $text-secondary; }
    ParamsScreen DataTable { height: 1fr; }
    """

    def __init__(
        self,
        rows: list[tuple[int, str, str, str]],
        *,
        title: str = "Program parameters",
    ) -> None:
        super().__init__()
        self.rows = rows
        self.title_text = title

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(f"[b]{self.title_text}[/b]", classes="title")
            yield Static("enter: edit · esc: close", classes="hint")
            table: DataTable[Any] = DataTable(id="params-table", cursor_type="row")
            table.add_column("#", key="num")
            table.add_column("name", key="name")
            table.add_column("value", key="value")
            table.add_column("range", key="range")
            for number, name, value, value_range in self.rows:
                table.add_row(str(number), name, value, value_range, key=str(number))
            yield table

    def on_mount(self) -> None:
        self.query_one("#params-table", DataTable).focus()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        value = event.row_key.value
        if value is None:
            return
        self.dismiss(int(value))

    def action_cancel(self) -> None:
        self.dismiss(None)
