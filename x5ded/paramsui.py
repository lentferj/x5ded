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

from .gate import EditGate

__all__ = ["ParamsScreen"]


class ParamsScreen(ModalScreen[int | None]):
    """List the verified parameters; enter returns the selected number."""

    BINDINGS: ClassVar[list[Binding]] = [  # type: ignore[assignment]
        Binding("escape", "cancel", "Cancel"),
        Binding("q", "cancel", "Cancel"),
        Binding("w", "toggle_gate", "Write gate"),
    ]

    DEFAULT_CSS = """
    ParamsScreen { align: center middle; }
    ParamsScreen > Vertical {
        width: 80; height: 80%; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    ParamsScreen .title { margin-bottom: 1; }
    ParamsScreen .hint { margin-bottom: 1; color: $text-secondary; }
    ParamsScreen .status { height: auto; padding: 0 1; }
    ParamsScreen .status.refused {
        background: $error; color: $text; text-style: bold;
    }
    ParamsScreen DataTable { height: 1fr; }
    """

    def __init__(
        self,
        rows: list[tuple[int, str, str, str]],
        *,
        title: str = "Program parameters",
        gate: EditGate | None = None,
    ) -> None:
        super().__init__()
        self.rows = rows
        self.title_text = title
        self._gate = gate

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(f"[b]{self.title_text}[/b]", classes="title")
            yield Static("enter: edit · w: write gate · esc: close", classes="hint")
            table: DataTable[Any] = DataTable(id="params-table", cursor_type="row")
            table.add_column("#", key="num")
            table.add_column("name", key="name")
            table.add_column("value", key="value")
            table.add_column("range", key="range")
            for number, name, value, value_range in self.rows:
                table.add_row(str(number), name, value, value_range, key=str(number))
            yield table
            yield Static("", id="params-status", classes="status")

    def on_mount(self) -> None:
        # A screen dismissed while its compose is still settling can reach
        # this with the table already gone; focus is not worth a crash.
        table = self.query("#params-table")
        if len(table):
            table.first(DataTable).focus()
        if self._gate is not None:
            self._say(self._gate.describe())

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        value = event.row_key.value
        if value is None:
            return
        if self._gate is not None and not self._gate.armed:
            self._say("write gate is locked; press w to arm it")
            return
        self.dismiss(int(value))

    def action_toggle_gate(self) -> None:
        if self._gate is None:
            return
        self._gate.toggle()
        self._say(self._gate.describe())

    def _say(self, message: str) -> None:
        try:
            status = self.query_one("#params-status", Static)
        except Exception:
            return
        status.update(message)
        try:
            if message.startswith("write gate"):
                status.add_class("refused")
            else:
                status.remove_class("refused")
        except Exception:
            pass

    def action_cancel(self) -> None:
        self.dismiss(None)
