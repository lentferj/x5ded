# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""The eight-Timbre Combination editor: collapsed summaries, expandable Timbre."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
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
        Binding("plus", "bump(1)", "+1", show=False),
        Binding("equals_sign", "bump(1)", "+1", show=False),
        Binding("minus", "bump(-1)", "-1", show=False),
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

    def __init__(
        self,
        record: bytes,
        *,
        gate: EditGate,
        name: str = "",
        catalog: Any = None,
        on_bump: Callable[[int, int], bool] | None = None,
    ) -> None:
        super().__init__()
        if len(record) != 136:
            raise ValueError(f"combination record must be 136 bytes, got {len(record)}")
        self.record = bytearray(record)
        self._gate = gate
        self.combo_name = name
        self.catalog = catalog
        self._on_bump = on_bump
        self._expanded: set[int] = set()
        self._table: DataTable[Any] | None = None
        self._row_keys: list[str] = []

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
            table.add_column("ch", key="channel")
            table.add_column("program", key="program")
            table.add_column("level", key="level")
            table.add_column("pan", key="pan")
            table.add_column("key", key="key")
            table.add_column("vel", key="velocity")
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

    def _program_display(self, value: int) -> str:
        return combination_change.program_label(value, self.catalog)

    def _summary(self, timbre: int) -> str:
        values = []
        for key in ("channel", "program", "level", "pan"):
            number = _FIELDS[key] + timbre
            value = combination_change.get_value(self.record, number)
            if key == "program" and value is not None:
                text: Any = self._program_display(value)
            else:
                text = value if value is not None else "?"
            values.append(f"{key} {text}")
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
        self._row_keys = []
        table.add_row(
            "ALL",
            "1-16",
            "MIDI CHANNEL (all timbres)",
            "",
            "",
            "",
            "",
            key="all-channel",
        )
        self._row_keys.append("all-channel")
        for timbre in range(8):
            expanded = timbre in self._expanded
            pnum = timbre
            pval = combination_change.get_value(self.record, pnum)
            ptext = self._program_display(pval) if pval is not None else "?"
            table.add_row(
                f"TIMBRE {timbre + 1}",
                str(combination_change.get_value(self.record, 16 + timbre) or "?"),
                ptext,
                str(combination_change.get_value(self.record, 8 + timbre)),
                str(combination_change.get_value(self.record, 104 + timbre)),
                f"{combination_change.get_value(self.record, 32 + timbre)}/"
                f"{combination_change.get_value(self.record, 24 + timbre)}",
                f"{combination_change.get_value(self.record, 48 + timbre)}/"
                f"{combination_change.get_value(self.record, 40 + timbre)}",
                key=f"timbre{timbre}",
            )
            self._row_keys.append(f"timbre{timbre}")
            if not expanded:
                continue
            rows = (
                ("program", pnum, 2),
                ("channel", 16 + timbre, 1),
                ("level", 8 + timbre, 3),
                ("pan", 104 + timbre, 4),
                ("key top", 24 + timbre, 5),
                ("key bottom", 32 + timbre, 5),
                ("vel top", 40 + timbre, 6),
                ("vel bottom", 48 + timbre, 6),
            )
            for label, number, column in rows:
                value = combination_change.get_value(self.record, number)
                if number <= 7 and value is not None:
                    display = self._program_display(value)
                else:
                    display = "?" if value is None else str(value)
                cells = ["", "", "", "", "", "", ""]
                cells[0] = f"  {label}"
                cells[column] = display
                table.add_row(*cells, key=f"field{number}")
                self._row_keys.append(f"field{number}")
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
        if (key.startswith("field") or key == "all-channel") and not self._gate.armed:
            self._say("write gate is locked; press w to arm it")
            return
        if key == "all-channel":
            self.dismiss(-2)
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
        if table is not None and 0 <= table.cursor_row < len(self._row_keys):
            keep = self._row_keys[table.cursor_row]
        if len(self._expanded) == 8:
            self._expanded.clear()
        else:
            self._expanded = set(range(8))
        self._rebuild(keep=keep)

    def _bump_target(self, delta: int) -> tuple[int, int] | None:
        table = self._table
        row = table.cursor_row if table is not None else None
        if row is None or not (0 <= row < len(self._row_keys)):
            return None
        key = self._row_keys[row]
        if not key.startswith("field"):
            self._say("collapsed — expand the timbre first")
            return None
        if not self._gate.armed:
            self._say("write gate is locked; press w to arm it")
            return None
        number = int(key[5:])
        change = combination_change.COMBINATION_PARAM_CHANGES[number]
        current = combination_change.get_value(self.record, number)
        if current is None:
            self._say("this field is read-only")
            return None
        if 0 <= number <= 7 and combination_change.program_bank(current) is None:
            self._say("program is OFF/unknown; not editable")
            return None
        value = max(change.minimum, min(change.maximum, current + delta))
        return None if value == current else (number, value)

    def action_bump(self, delta: int) -> None:
        target = self._bump_target(delta)
        if target is None:
            return
        number, value = target
        if self._on_bump is not None:
            self._on_bump(number, value)
            return
        combination_change.set_value(self.record, number, value)
        self._rebuild(keep=f"field{number}")

    def apply_bump(self, number: int, value: int) -> None:
        change = combination_change.COMBINATION_PARAM_CHANGES[number]
        value = max(change.minimum, min(change.maximum, value))
        combination_change.set_value(self.record, number, value)
        self._rebuild(keep=f"field{number}")

    def action_toggle_gate(self) -> None:
        self._gate.toggle()
        self._say(self._gate.describe())

    def action_cancel(self) -> None:
        self.dismiss(None)
