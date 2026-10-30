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
# WARRANTY; without even the implied warranty of MERCHANTABILITY or
# FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for
# more details.

"""Write confirmation screen: arm-then-fire for the write path."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Static

__all__ = ["WriteConfirmScreen", "WritePlan", "describe_plan"]


@dataclass
class WritePlan:
    kind: str
    target: str
    summary: str
    backup_path: str


def describe_plan(plan: WritePlan) -> str:
    """Build the body text for display and test assertions."""
    return (
        f"Kind: {plan.kind}\n"
        f"Target: {plan.target}\n"
        f"Summary: {plan.summary}\n"
        f"Backup: {plan.backup_path}"
    )


class WriteConfirmScreen(ModalScreen[bool]):
    """Arm-then-fire confirmation for writing changes to the unit."""

    DEFAULT_CSS = """
    WriteConfirmScreen { align: center middle; }
    WriteConfirmScreen > Vertical {
        width: 72; height: auto; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    WriteConfirmScreen .title { margin-bottom: 1; }
    WriteConfirmScreen .body { margin-bottom: 1; }
    WriteConfirmScreen > Vertical > Horizontal {
        height: auto; align: center middle;
    }
    WriteConfirmScreen Button { margin: 0 1; }
    """

    BINDINGS: ClassVar[list[Binding]] = [  # type: ignore[assignment]
        Binding("y", "confirm", "Confirm"),
        Binding("n", "cancel", "Cancel"),
        Binding("escape", "cancel", "Cancel"),
        Binding("q", "cancel", "Cancel"),
    ]

    def __init__(self, plan: WritePlan) -> None:
        super().__init__()
        self.plan = plan

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("[b]Confirm write[/b]", classes="title")
            yield Static(describe_plan(self.plan), classes="body")
            yield Static(
                "This changes the unit. Press y to write, n or escape to cancel.",
                classes="note",
            )
            with Horizontal():
                yield Button("Write", variant="primary", id="confirm")
                yield Button("Cancel", id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "confirm":
            self.dismiss(True)
        else:
            self.dismiss(False)

    def action_confirm(self) -> None:
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)
