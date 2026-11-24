# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
"""Transfer UI helpers: a small keyboard-only file picker."""

from __future__ import annotations

import os
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import DataTable, Label, Static

from .gate import EditGate

__all__ = ["FilePickerScreen", "InitBankScreen"]

IMPORT_KINDS = (".syx", ".sqs")


class FilePickerScreen(ModalScreen[str | None]):
    DEFAULT_CSS = """
    FilePickerScreen { align: center middle; }
    FilePickerScreen > Vertical {
        width: 84; height: 90%; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    FilePickerScreen #picker-title { margin-bottom: 1; }
    FilePickerScreen DataTable { height: 1fr; }
    FilePickerScreen .note { height: auto; color: $text-muted; padding-top: 1; }
    FilePickerScreen #picker-status { height: auto; color: $text; padding-top: 1; }
    """

    BINDINGS: ClassVar[list] = [
        Binding("escape", "cancel", "Cancel"),
        Binding("enter", "choose", "Choose", priority=True),
        Binding("backspace", "parent", "Parent directory"),
        Binding("~", "home", "Home"),
        Binding("/", "filter", "Filter"),
    ]

    def __init__(self, *, path: str | None = None, status_message: str = "") -> None:
        super().__init__()
        self._asked = path
        self._path = path if path is not None else os.path.expanduser("~")
        self._filter = ""
        self._filtering = False
        self._rows: list[tuple[bool, str]] = []
        self._cursor = 0
        self._notice = status_message

    @property
    def folder(self) -> str:
        return self._path

    def compose(self) -> ComposeResult:
        with Vertical(id="picker-dialog"):
            yield Label("", id="picker-title")
            table: DataTable = DataTable(id="picker-table", cursor_type="row")
            table.add_column("name", key="name")
            yield table
            yield Static("", id="picker-status")
            yield Static(
                "[dim]up/down move . enter choose . backspace up . "
                "~ home . / filter . esc cancel[/dim]",
                id="picker-note",
                classes="note",
            )

    def on_mount(self) -> None:
        if self._asked is None:
            self._path = os.path.expanduser("~")
        self._populate()
        self.query_one("#picker-table", DataTable).focus()

    def on_data_table_row_highlighted(self, event) -> None:
        if getattr(event.data_table, "id", None) != "picker-table":
            return
        self._cursor = event.cursor_row

    def on_key(self, event) -> None:
        if self._filtering and event.is_printable:
            self._filter += event.character or event.key
            self._populate()
            return
        if event.key == "q":
            self.action_cancel()
            return
        if not self._filtering and event.is_printable and event.key.isalpha():
            letter = event.key.casefold()
            table = self.query_one("#picker-table", DataTable)
            for index, (_, name) in enumerate(self._rows):
                if name.casefold().startswith(letter):
                    table.move_cursor(row=index)
                    break

    def _populate(self) -> None:
        table = self.query_one("#picker-table", DataTable)
        table.clear()
        self._rows = self._listing()
        for is_dir, name in self._rows:
            table.add_row(f"{name}/" if is_dir else name, key=name)
        self._cursor = 0
        if self._rows:
            table.move_cursor(row=0)
        self._refresh()

    def _listing(self) -> list[tuple[bool, str]]:
        try:
            names = os.listdir(self._path)
        except OSError:
            return []
        needle = self._filter.casefold()
        rows: list[tuple[bool, str]] = []
        for name in sorted(names):
            if needle and needle not in name.casefold():
                continue
            full = os.path.join(self._path, name)
            is_dir = os.path.isdir(full)
            if is_dir or name.lower().endswith(IMPORT_KINDS):
                rows.append((is_dir, name))
        return rows

    def _refresh(self) -> None:
        self.query_one("#picker-title", Label).update(f"[b]Import: {self._path}[/b]")
        self.query_one("#picker-status", Static).update(self._status())

    def _status(self) -> str:
        if self._notice:
            return self._notice
        if not self._rows:
            return "[dim]no import files in this folder[/dim]"
        return (
            "[dim]up/down move . enter choose . backspace up . "
            "~ home . / filter . esc cancel[/dim]"
        )

    def action_cancel(self) -> None:
        self.dismiss(None)

    def action_choose(self) -> None:
        if not self._rows:
            self._notice = "nothing to choose in this folder"
            self._refresh()
            return
        is_dir, name = self._rows[self._cursor]
        if is_dir:
            self._path = os.path.join(self._path, name)
            self._filtering = False
            self._filter = ""
            self._populate()
            return
        chosen = os.path.join(self._path, name)
        self.dismiss(chosen)

    def action_parent(self) -> None:
        if self._filtering:
            self._filter = self._filter[:-1]
            if not self._filter:
                self._filtering = False
            self._populate()
            return
        parent = os.path.dirname(self._path)
        if parent == self._path:
            self._notice = "already at the top of the folder tree"
            self._refresh()
            return
        self._path = parent
        self._filtering = False
        self._filter = ""
        self._populate()

    def action_home(self) -> None:
        self._path = os.path.expanduser("~")
        self._filtering = False
        self._filter = ""
        self._populate()

    def action_filter(self) -> None:
        self._filtering = True
        self._filter = ""
        self._populate()


class InitBankScreen(ModalScreen[bool | None]):
    """Confirm initialising Bank A, with the write gate in the same window."""

    DEFAULT_CSS = """
    InitBankScreen { align: center middle; }
    InitBankScreen > Vertical {
        width: 76%; height: auto; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    InitBankScreen .title { text-style: bold; margin-bottom: 1; }
    InitBankScreen .body { margin-bottom: 1; }
    InitBankScreen .gate { text-style: bold; margin-bottom: 1; }
    InitBankScreen .status { height: auto; color: $text; margin-bottom: 1; }
    InitBankScreen .note { color: $text-muted; }
    """

    BINDINGS: ClassVar[list] = [
        Binding("escape", "cancel", "Cancel"),
        Binding("q", "cancel", "Cancel"),
        Binding("w", "toggle_gate", "Write gate"),
        Binding("ctrl+s", "confirm", "Init", priority=True),
        Binding("y", "confirm", "Init"),
    ]

    def __init__(self, *, gate: EditGate, bank: str = "A") -> None:
        super().__init__()
        self._gate = gate
        self._bank = bank
        self._notice = ""

    @property
    def _is_combination(self) -> bool:
        return self._bank == "C"

    @property
    def _title(self) -> str:
        return (
            "Initialise Combination bank"
            if self._is_combination
            else "Initialise Bank A"
        )

    @property
    def _body(self) -> str:
        if self._is_combination:
            return (
                "All 100 Combinations will be replaced with an Init Combi "
                "template, renamed Init Combi. Only the 10-byte name is "
                "changed. The Combination bank is backed up first."
            )
        return (
            "All 100 Bank A programs will be replaced with an Init Voice "
            "template, renamed Init Voice. Only the 10-byte name is changed. "
            "The Bank A bank is backed up first. Combinations that use these "
            "programs will be reported before the write."
        )

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(f"[b]{self._title}[/b]", classes="title")
            yield Static(self._body, classes="body")
            yield Static("", id="init-gate", classes="gate")
            yield Static("", id="init-status", classes="status")
            yield Static(
                "[dim]w gate · ctrl+s or y init · esc / q cancel[/dim]",
                classes="note",
            )

    def on_mount(self) -> None:
        self._refresh()

    def _refresh(self) -> None:
        state = "ARMED" if self._gate.armed else "locked"
        suffix = "" if self._gate.armed else " — press w to arm it"
        self.query_one("#init-gate", Static).update(f"Write gate: {state}{suffix}")
        if self._notice:
            self.query_one("#init-status", Static).update(self._notice)
        else:
            self.query_one("#init-status", Static).update(
                "[dim]No template is read and nothing is sent until you confirm.[/dim]"
            )

    def action_toggle_gate(self) -> None:
        self._gate.toggle()
        self._refresh()

    def action_confirm(self) -> None:
        if not self._gate.armed:
            self._notice = "write gate is locked; press w to arm it"
            self._refresh()
            return
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(None)
