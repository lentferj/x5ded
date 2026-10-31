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

"""Program parameter editor: displays verified parameters for a slot."""

from __future__ import annotations

from typing import Any, ClassVar

from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import DataTable, Static

__all__ = ["ParamsScreen"]


class ParamsScreen(ModalScreen[dict[str, Any]]):
    """List verified parameters for the slot under the cursor."""

    BINDINGS: ClassVar[list[Binding]] = [  # type: ignore[assignment]
        Binding("escape", "cancel", "Cancel"),
        Binding("q", "cancel", "Cancel"),
    ]

    def __init__(self, rows: list[tuple[int, str, str, str]], app_ref: Any) -> None:
        super().__init__()
        self.rows = rows
        self.app_ref = app_ref

    def compose(self):
        with Vertical():
            yield Static("[b]Program parameters[/b]", classes="title")
            yield Static("enter: edit · esc: close", classes="hint")
            table = DataTable()
            table.add_column("#", key="num")
            table.add_column("name", key="name")
            table.add_column("value", key="value")
            table.add_column("range", key="range")
            for row in self.rows:
                table.add_row(*row, key=str(row[0]))
            yield table

    DEFAULT_CSS = """
    ParamsScreen { align: center middle; }
    ParamsScreen > Vertical {
        width: 80; height: auto; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    ParamsScreen .title { margin-bottom: 1; }
    ParamsScreen .hint { margin-bottom: 1; color: $text-subtle; }
    DataTable { height: 1fr; }
    """

    def on_data_table_row_selected(self, event):
        param_number = int(event.row_key.value)
        self.app_ref.app._handle_parameter_selection(param_number, self.rows)
