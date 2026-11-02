# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""The eight-Timbre Combination editor: collapsed summaries, expandable Timbre."""

from __future__ import annotations

from typing import Any, ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.coordinate import Coordinate
from textual.screen import ModalScreen
from textual.widgets import DataTable, Static

from x5 import combination_change

from .gate import EditGate

__all__ = ["CombinationScreen"]

_FIELDS = {
    "program": 0,
    "level": 8,
    "pan": 104,
    "channel": 16,
    "key-top": 24,
    "key-bottom": 32,
    "vel-top": 40,
    "vel-bottom": 48,
}


class CombinationScreen(ModalScreen[int | None]):
    """Collapsed Timbre list; Enter returns the selected parameter number."""

    BINDINGS: ClassVar[list[Any]] = [
        Binding("escape", "cancel", "Cancel"),
        Binding("q", "cancel", "Cancel"),
        Binding("c", "toggle_all", "Collapse/expand all"),
        Binding("w", "toggle_gate", "Write gate"),
    ]

    DEFAULT_CSS = """
    CombinationScreen { align: center middle; }
    CombinationScreen > Vertical {
        width: 96%; height: 85%; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    CombinationScreen .title { margin-bottom: 1; }
    CombinationScreen .hint { margin-bottom: 1; color: $text-secondary; }
    CombinationScreen .status { height: auto; color: $text; padding: 0 1; }
    CombinationScreen .status.refused {
        background: $error; color: $text; text-style: bold;
    }
    CombinationScreen DataTable { height: 1fr; }
    """

    def __init__(self, record: bytes, *, gate: EditGate, name: str = "") -> None:
        super().__init__()
        if len(record) != 136:
            raise ValueError(f"combination record must be 136 bytes, got {len(record)}")
        self.record = bytes(record)
        self._gate = gate
        self.combo_name = name
        self._expanded: set[int] = set()
        self._table: DataTable[Any] | None = None

    def compose(self) -> ComposeResult:
        with Vertical():
            title = (
                f"Combination: {self.combo_name}"
                if self.combo_name
                else "Combination timbres"
            )
            yield Static(f"[b]{title}[/b]", classes="title")
            yield Static(
                "enter: expand/collapse a timbre or edit a field · "
                "c: collapse/expand all · w: write gate · esc: close",
                classes="hint",
            )
            table: DataTable[Any] = DataTable(id="combination-table", cursor_type="row")
            table.add_column("#", key="num")
            table.add_column("name", key="name")
            table.add_column("value", key="value")
            table.add_column("range", key="range")
            self._table = table
            yield table
            yield Static("", id="combination-status", classes="status")

    def on_mount(self) -> None:
        self._rebuild()
        if self._table is not None:
            self._table.focus()
        self._say(self._gate.describe())

    def _timbre_fields(self, timbre: int) -> list[int]:
        return [
            0 + timbre,
            8 + timbre,
            104 + timbre,
            16 + timbre,
            24 + timbre,
            32 + timbre,
            40 + timbre,
            48 + timbre,
        ]

    def _summary(self, timbre: int) -> str:
        values = []
        for key in ("channel", "program", "level", "pan"):
            number = _FIELDS[key] + timbre
            value = combination_change.get_value(self.record, number)
            values.append(f"{key} {value if value is not None else '?'}")
        key_top = combination_change.get_value(self.record, 24 + timbre)
        key_bottom = combination_change.get_value(self.record, 32 + timbre)
        vel_top = combination_change.get_value(self.record, 40 + timbre)
        vel_bottom = combination_change.get_value(self.record, 48 + timbre)
        values.append(f"key {key_bottom}/{key_top} · vel {vel_bottom}/{vel_top}")
        return " · ".join(values)

    def _rebuild(self, keep: str | None = None) -> None:
        table = self._table
        if table is None:
            return
        table.clear()
        for timbre in range(8):
            expanded = timbre in self._expanded
            table.add_row(
                f"TIMBRE {timbre + 1}",
                self._summary(timbre),
                "expanded" if expanded else "collapsed",
                "8 fields · enter to collapse"
                if expanded
                else "8 fields · enter to expand",
                key=f"timbre{timbre}",
            )
            if not expanded:
                continue
            for number in self._timbre_fields(timbre):
                change = combination_change.COMBINATION_PARAM_CHANGES[number]
                value = combination_change.get_value(self.record, number)
                table.add_row(
                    str(number),
                    change.name,
                    "read-only" if value is None else str(value),
                    f"{change.minimum}-{change.maximum}",
                    key=f"field{number}",
                )
        if keep is not None:
            try:
                table.move_cursor(row=table.get_row_index(keep))
            except Exception:
                pass

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        key = event.row_key.value
        if key is None:
            return
        key = str(key)
        if key.startswith("field") and not self._gate.armed:
            self._say("write gate is locked; press w to arm it")
            return
        if key.startswith("timbre"):
            timbre = int(key[6:])
            if timbre in self._expanded:
                self._expanded.remove(timbre)
            else:
                self._expanded.add(timbre)
            self._rebuild(keep=key)
        elif key.startswith("field"):
            self.dismiss(int(key[5:]))

    def _say(self, message: str) -> None:
        try:
            status = self.query_one("#combination-status", Static)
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

    def action_toggle_all(self) -> None:
        keep = None
        table = self._table
        if table is not None and 0 <= table.cursor_row < table.row_count:
            key = table.coordinate_to_cell_key(
                Coordinate(0, table.cursor_row)
            ).row_key.value
            if key is not None:
                keep = str(key)
        if len(self._expanded) == 8:
            self._expanded.clear()
        else:
            self._expanded = set(range(8))
        self._rebuild(keep=keep)

    def action_toggle_gate(self) -> None:
        self._gate.toggle()
        self._say(self._gate.describe())

    def action_cancel(self) -> None:
        self.dismiss(None)
