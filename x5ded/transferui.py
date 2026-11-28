# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
"""Transfer UI helpers: a small keyboard-only file picker."""

from __future__ import annotations

import os
from typing import Any, ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import DataTable, Label, ProgressBar, Static

from x5 import config as cfg
from x5 import messages as m
from x5 import sysex

from .gate import EditGate

__all__ = [
    "FilePickerScreen",
    "ImportMappingScreen",
    "InitBankScreen",
    "TransferProgressScreen",
]

IMPORT_KINDS = (".syx", ".sqs")


class FilePickerScreen(ModalScreen[str | None]):
    """The keyboard file picker the import flows share.

    ``enter`` descends a directory and chooses a file; ``backspace`` goes
    up a level (or the last character off a filter); ``~`` goes home;
    ``/`` narrows the listing; ``esc`` and ``q`` close with nothing chosen.
    The first row is ``..`` whenever the folder has a parent, and choosing
    it goes up, so the way back is visible and not only a key binding.
    """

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

    @property
    def _ui_state_path(self) -> str | None:
        """The injected config path, or None in tests and demo runs."""
        return getattr(self.app, "_config_path", None)

    def _start_path(self) -> str:
        if self._asked is not None:
            return self._asked
        remembered = cfg.load_ui_str("import.folder", self._ui_state_path)
        home = os.path.expanduser("~")
        if not remembered:
            return home
        if os.path.isdir(remembered) and os.access(remembered, os.R_OK):
            return remembered
        self._notice = f"{remembered} is gone or unreadable; showing your home folder"
        return home

    def _save_folder(self) -> None:
        path = self._ui_state_path
        if path is None:
            return
        cfg.save_ui_state("import.folder", self._path, path)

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
        self._path = self._start_path()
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
            # ``..`` is a navigation row, not a folder name: no slash.
            shown = name if name == ".." else (f"{name}/" if is_dir else name)
            table.add_row(shown, key=name)
        # ``..`` is first so it reads as the way up, but the cursor starts on
        # the first real entry: opening a one-file folder and pressing enter
        # still chooses that file. A folder with nothing but ``..`` focuses it.
        self._cursor = 1 if len(self._rows) > 1 and self._rows[0][1] == ".." else 0
        if self._rows:
            table.move_cursor(row=self._cursor)
        self._refresh()

    def _listing(self) -> list[tuple[bool, str]]:
        try:
            names = os.listdir(self._path)
        except OSError:
            return []
        needle = self._filter.casefold()
        rows: list[tuple[bool, str]] = []
        parent = os.path.dirname(self._path)
        if not needle and parent and parent != self._path:
            # A visible way up for a keyboard browser; backspace does the
            # same thing, but the row is what a file picker is expected to
            # show. Filtering hides it: it is not a name to search for.
            rows.append((True, ".."))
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
        if not self._rows or (len(self._rows) == 1 and self._rows[0][1] == ".."):
            return "[dim]no import files in this folder[/dim]"
        return (
            "[dim]up/down move . enter choose . backspace up . "
            "~ home . / filter . esc cancel[/dim]"
        )

    def action_cancel(self) -> None:
        self._save_folder()
        self.dismiss(None)

    def action_choose(self) -> None:
        if not self._rows:
            self._notice = "nothing to choose in this folder"
            self._refresh()
            return
        is_dir, name = self._rows[self._cursor]
        if is_dir:
            if name == "..":
                self.action_parent()
                return
            self._path = os.path.join(self._path, name)
            self._filtering = False
            self._filter = ""
            self._save_folder()
            self._populate()
            return
        chosen = os.path.join(self._path, name)
        self._save_folder()
        self.dismiss(chosen)

    def action_parent(self) -> None:
        if self._filtering:
            self._filter = self._filter[:-1]
            if not self._filter:
                self._filtering = False
            self._populate()
            return
        parent = os.path.dirname(self._path)
        if not parent or parent == self._path:
            self._notice = "already at the top of the folder tree"
            self._refresh()
            return
        self._path = parent
        self._filtering = False
        self._filter = ""
        self._save_folder()
        self._populate()

    def action_home(self) -> None:
        self._path = os.path.expanduser("~")
        self._filtering = False
        self._filter = ""
        self._save_folder()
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


class ImportMappingScreen(ModalScreen[list[tuple[int, int]] | None]):
    """Assign source records to destination slots, then import in one plan.

    Left is the source bank; right is the destination bank (Bank A for
    programs, Bank C for combinations). ``a`` assigns the source under the
    cursor to the target under the cursor, ``u`` removes the target's
    assignment, ``tab`` switches panes, and ``i`` returns the source/target
    pairs.
    """

    DEFAULT_CSS = """
    ImportMappingScreen { align: center middle; }
    ImportMappingScreen > Vertical {
        width: 96%; height: 88%; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    ImportMappingScreen .title { margin-bottom: 1; }
    ImportMappingScreen .hint { margin-bottom: 1; color: $text-secondary; }
    ImportMappingScreen Horizontal { height: 1fr; }
    ImportMappingScreen DataTable { width: 1fr; height: 1fr; }
    ImportMappingScreen #mapping-target { border-left: solid $panel; }
    ImportMappingScreen .status { height: auto; color: $text; padding: 0 1; }
    ImportMappingScreen .status.refused {
        background: $error; color: $text; text-style: bold;
    }
    """

    BINDINGS: ClassVar[list] = [
        Binding("escape", "cancel", "Cancel"),
        Binding("q", "cancel", "Cancel"),
        Binding("tab", "switch_pane", "Switch pane"),
        Binding("a", "assign", "Assign"),
        Binding("space", "assign", "Assign"),
        Binding("u", "unassign", "Unassign"),
        Binding("i", "import_plan", "Import"),
    ]

    def __init__(
        self,
        source: sysex.SourceBank,
        targets: list[bytes],
        *,
        title: str = "Assign import targets",
    ) -> None:
        super().__init__()
        self.source = source
        self.targets = [bytes(record) for record in targets]
        self.assignments: dict[int, int] = {}
        self._title = title
        self._source_table: DataTable | None = None
        self._target_table: DataTable | None = None

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(f"[b]{self._title}[/b]", classes="title")
            yield Static(
                "source left · target right · tab switches pane · "
                "a assigns · u unassigns · i imports · esc cancels",
                classes="hint",
            )
            with Horizontal():
                source: DataTable[Any] = DataTable(
                    id="mapping-source", cursor_type="row"
                )
                source.add_column("#", key="index")
                source.add_column("source", key="name")
                source.add_column("target", key="target")
                self._source_table = source
                yield source
                target: DataTable[Any] = DataTable(
                    id="mapping-target", cursor_type="row"
                )
                target.add_column("target", key="slot")
                target.add_column("current", key="name")
                target.add_column("source", key="source")
                self._target_table = target
                yield target
            yield Static("", id="mapping-status", classes="status")

    def on_mount(self) -> None:
        self._rebuild()
        if self._source_table is not None:
            self._source_table.focus()
        self._say(f"{len(self.assignments)} assigned")

    def source_name(self, index: int) -> str:
        return m.decode_name(self.source.records[index].record[: m.NAME_LEN])

    def target_name(self, target: int) -> str:
        return m.decode_name(self.targets[target][: m.NAME_LEN])

    def assigned_source(self, target: int) -> int | None:
        for source, assigned in self.assignments.items():
            if assigned == target:
                return source
        return None

    def _rebuild(self) -> None:
        source = self._source_table
        target = self._target_table
        if source is None or target is None:
            return
        source_row = source.cursor_row
        target_row = target.cursor_row
        source.clear()
        target.clear()
        for index in range(len(self.source.records)):
            assigned = self.assignments.get(index)
            source.add_row(
                str(index),
                self.source_name(index),
                f"{self._bank_id()}{assigned:02d}" if assigned is not None else "",
                key=f"s{index}",
            )
        for slot in range(len(self.targets)):
            assigned = self.assigned_source(slot)
            target.add_row(
                f"{self._bank_id()}{slot:02d}",
                self.target_name(slot),
                (
                    f"{assigned}: {self.source_name(assigned)}"
                    if assigned is not None
                    else ""
                ),
                key=f"t{slot}",
            )
        try:
            if source.row_count:
                source.move_cursor(row=min(source_row, source.row_count - 1))
            if target.row_count:
                target.move_cursor(row=min(target_row, target.row_count - 1))
        except Exception:
            pass

    def _bank_id(self) -> str:
        return "A" if self.source.kind == "program" else "C"

    def assign(self, source_index: int, target: int) -> None:
        if not 0 <= source_index < len(self.source.records):
            self._say("invalid source", refused=True)
            return
        if not 0 <= target < len(self.targets):
            self._say("invalid target", refused=True)
            return
        old_source = self.assigned_source(target)
        if old_source is not None:
            self.assignments.pop(old_source, None)
        self.assignments[source_index] = target
        self._rebuild()
        self._say(f"assigned source {source_index} to {self._bank_id()}{target:02d}")

    def action_assign(self) -> None:
        source = self._source_table
        target = self._target_table
        if (
            source is None
            or target is None
            or not source.row_count
            or not target.row_count
        ):
            return
        self.assign(source.cursor_row, target.cursor_row)

    def action_unassign(self) -> None:
        target = self._target_table
        if target is None or not target.row_count:
            return
        slot = target.cursor_row
        old_source = self.assigned_source(slot)
        if old_source is None:
            self._say("target has no assignment", refused=True)
            return
        self.assignments.pop(old_source, None)
        self._rebuild()
        self._say(f"unassigned {self._bank_id()}{slot:02d}")

    def action_switch_pane(self) -> None:
        source = self._source_table
        target = self._target_table
        if source is None or target is None:
            return
        if source.has_focus:
            target.focus()
        else:
            source.focus()

    def action_import_plan(self) -> None:
        if not self.assignments:
            self._say("assign at least one source to a target first", refused=True)
            return
        self.dismiss(sorted(self.assignments.items()))

    def action_cancel(self) -> None:
        self.dismiss(None)

    def _say(self, message: str, *, refused: bool = False) -> None:
        try:
            status = self.query_one("#mapping-status", Static)
        except Exception:
            return
        status.update(message)
        if refused:
            status.add_class("refused")
        else:
            status.remove_class("refused")


class TransferProgressScreen(ModalScreen[None]):
    """A determinate progress window for a multi-record transfer."""

    DEFAULT_CSS = """
    TransferProgressScreen { align: center middle; }
    TransferProgressScreen > Vertical {
        width: 76%; height: auto; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    TransferProgressScreen .title { text-style: bold; margin-bottom: 1; }
    TransferProgressScreen .line { margin-bottom: 1; }
    TransferProgressScreen .status { height: auto; color: $text-muted; }
    """

    def __init__(self, title: str, total: int) -> None:
        super().__init__()
        self._title = title
        self._total = max(total, 1)
        self._done = 0
        self._line = ""

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(f"[b]{self._title}[/b]", classes="title")
            yield Static(self._line, id="transfer-line", classes="line")
            yield ProgressBar(total=self._total, show_eta=False)
            yield Static(f"0/{self._total}", id="transfer-count", classes="status")

    def set_progress(self, done: int, total: int, line: str = "") -> None:
        self._done = min(done, total)
        self._total = max(total, 1)
        if line:
            self._line = line
        try:
            self.query_one("#transfer-line", Static).update(self._line)
            self.query_one("#transfer-count", Static).update(
                f"{self._done}/{self._total}"
            )
            self.query_one(ProgressBar).update(total=self._total, progress=self._done)
        except Exception:
            pass
