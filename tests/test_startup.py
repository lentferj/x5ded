# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""The startup progress screen."""

from __future__ import annotations

from textual.app import App, ComposeResult
from textual.widgets import ProgressBar, Static

from x5ded.startup import StartupScreen


class _Host(App):
    def compose(self) -> ComposeResult:
        yield Static("")


async def test_progress_is_kept_before_mount_and_updated_after() -> None:
    screen = StartupScreen(total=2)
    screen.set_progress(1, "Reading Bank A…")
    async with _Host().run_test() as pilot:
        await pilot.app.push_screen(screen)
        await pilot.pause()
        line = screen.query_one("#startup-line", Static)
        bar = screen.query_one("#startup-progress", ProgressBar)
        assert "Bank A" in str(line.content)
        assert bar.progress == 1
        screen.set_progress(2, "Read Combinations")
        await pilot.pause()
        assert "Combinations" in str(line.content)
        assert bar.progress == 2
