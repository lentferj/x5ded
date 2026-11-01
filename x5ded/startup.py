# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Progress for the blocking startup name read."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import ProgressBar, Static

__all__ = ["StartupScreen"]


class StartupScreen(ModalScreen[None]):
    """A modal progress meter for the initial Bank A/Combination read.

    The worker is in the app. This screen only reports what it is told and
    keeps the latest line before mount, so a fast first reply cannot race the
    widget into existence.
    """

    DEFAULT_CSS = """
    StartupScreen { align: center middle; }
    StartupScreen > Vertical {
        width: 64; height: auto; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    StartupScreen .title { margin-bottom: 1; text-style: bold; }
    StartupScreen .line { margin-bottom: 1; }
    StartupScreen ProgressBar { width: 100%; }
    """

    def __init__(self, total: int = 2) -> None:
        super().__init__()
        self._total = max(total, 1)
        self._done = 0
        self._line = "Preparing to read the unit…"

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("[b]Reading the X5D[/b]", classes="title")
            yield Static(self._line, id="startup-line", classes="line")
            yield ProgressBar(
                total=self._total,
                show_eta=False,
                id="startup-progress",
            )

    def on_mount(self) -> None:
        self._apply()

    def set_progress(self, done: int, line: str) -> None:
        """Main thread. Safe before mount."""
        self._done = max(0, min(done, self._total))
        self._line = line
        self._apply()

    def _apply(self) -> None:
        try:
            line = self.query_one("#startup-line", Static)
            bar = self.query_one("#startup-progress", ProgressBar)
        except Exception:
            return
        line.update(self._line)
        bar.update(progress=self._done, total=self._total)
