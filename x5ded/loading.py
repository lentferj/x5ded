# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""An indeterminate progress window for a slow combination read."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import ProgressBar, Static

__all__ = ["LoadingScreen"]


class LoadingScreen(ModalScreen[None]):
    """Show that a bank read is in flight; the app dismisses it."""

    DEFAULT_CSS = """
    LoadingScreen { align: center middle; }
    LoadingScreen > Vertical {
        width: 70%; height: auto; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    LoadingScreen .title { text-style: bold; margin-bottom: 1; }
    LoadingScreen .line { margin-bottom: 1; }
    """

    def __init__(self, line: str) -> None:
        super().__init__()
        self._line = line

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("[b]Reading the unit[/b]", classes="title")
            yield Static(self._line, id="loading-line", classes="line")
            yield ProgressBar(total=None, show_eta=False)
