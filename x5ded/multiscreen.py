# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""The 16-part Multi editor: collapsed summaries, expandable parts."""

from __future__ import annotations

from typing import Any, ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import DataTable, Static

from x5 import multi_change

from .gate import EditGate

__all__ = ["MultiScreen"]

_FIELDS = {
    "level": 16,
    "pan": 32,
    "send-c": 48,
    "send-d": 64,
    "transpose": 80,
    "detune": 96,
    "pitch-bend": 112,
}


class MultiScreen(ModalScreen[int | None]):
    """A collapsed part list; Enter returns the selected field number.

    The screen owns no device and never writes. The application re-reads the
    body before a write, so this is only a view of the bytes it was given.
    """

    BINDINGS: ClassVar[list[Any]] = [
        Binding("escape", "cancel", "Cancel"),
        Binding("q", "cancel", "Cancel"),
        Binding("c", "toggle_all", "Collapse/expand all"),
        Binding("w", "toggle_gate", "Write gate"),
    ]

    DEFAULT_CSS = """
    MultiScreen { align: center middle; }
    MultiScreen > Vertical {
        width: 96%; height: 85%; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    MultiScreen .title { margin-bottom: 1; }
    MultiScreen .hint { margin-bottom: 1; color: $text-secondary; }
    MultiScreen .status { height: auto; color: $text; padding: 0 1; }
    MultiScreen .status.refused {
        background: $error; color: $text; text-style: bold;
    }
    MultiScreen DataTable { height: 1fr; }
    """

    def __init__(self, body: bytes, *, gate: EditGate) -> None:
        super().__init__()
        if len(body) != 208:
            raise ValueError(f"Multi body must be 208 bytes, got {len(body)}")
        self.body = bytes(body)
        self._gate = gate
        self._expanded: set[int] = set()
        self._table: DataTable[Any] | None = None

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("[b]Multi parameters[/b]", classes="title")
            yield Static(
                "enter: expand/collapse a part or edit a field · "
                "c: collapse/expand all · w: write gate · esc: close",
                classes="hint",
            )
            table: DataTable[Any] = DataTable(id="multi-table", cursor_type="row")
            table.add_column("#", key="num")
            table.add_column("name", key="name")
            table.add_column("value", key="value")
            table.add_column("range", key="range")
            self._table = table
            yield table
            yield Static("", id="multi-status", classes="status")

    def on_mount(self) -> None:
        self._rebuild()
        if self._table is not None:
            self._table.focus()
        self._say(self._gate.describe())

    def _part_fields(self, part: int) -> list[int]:
        return [
            16 + (part - 1),
            32 + (part - 1),
            48 + (part - 1),
            64 + (part - 1),
            80 + (part - 1),
            96 + (part - 1),
            112 + (part - 1),
            200 + (part - 1),
            300 + (part - 1),
            400 + (part - 1),
        ]

    def _summary(self, part: int) -> str:
        values = []
        for key in ("level", "pan", "transpose", "detune"):
            number = _FIELDS[key] + part - 1
            value = multi_change.get_value(self.body, number)
            values.append(f"{key} {value if value is not None else '?'}")
        # Add channel and switch from byte 11
        channel_number = 200 + part - 1
        channel = multi_change.get_value(self.body, channel_number)
        channel_text = f"ch {channel}" if channel is not None else "ch ?"
        switch_number = 300 + part - 1
        switch = multi_change.get_value(self.body, switch_number)
        switch_text = "ON" if switch == 0 else "OFF" if switch == 1 else "?"
        values.extend([channel_text, switch_text])
        program = multi_change.get_value(self.body, 400 + part - 1)
        values.append(f"prog {program}" if program is not None else "prog ?")
        return " · ".join(values)

    def _rebuild(self, keep: str | None = None) -> None:
        table = self._table
        if table is None:
            return
        table.clear()
        for part in range(1, 17):
            expanded = part in self._expanded
            table.add_row(
                f"PART {part}",
                self._summary(part),
                "expanded" if expanded else "collapsed",
                "10 fields · enter to collapse"
                if expanded
                else "10 fields · enter to expand",
                key=f"part{part}",
            )
            if not expanded:
                continue
            for number in self._part_fields(part):
                change = multi_change.MULTI_PARAM_CHANGES[number]
                value = multi_change.get_value(self.body, number)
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
        if key.startswith("part"):
            part = int(key[4:])
            if part in self._expanded:
                self._expanded.remove(part)
            else:
                self._expanded.add(part)
            self._rebuild(keep=key)
        elif key.startswith("field"):
            self.dismiss(int(key[5:]))

    def _say(self, message: str) -> None:
        try:
            self.query_one("#multi-status", Static).update(message)
        except Exception:
            pass

    def action_toggle_all(self) -> None:
        if len(self._expanded) == 16:
            self._expanded.clear()
        else:
            self._expanded = set(range(1, 17))
        self._rebuild()

    def action_toggle_gate(self) -> None:
        self._gate.toggle()
        if self._gate.armed:
            self._say("write gate ARMED")
        else:
            self._say("write gate locked")

    def action_cancel(self) -> None:
        self.dismiss(None)
