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

"""The empty-catalog offer and a scan's progress: two screens and no MIDI.

Split out of :mod:`x5ded.app` so the browser itself stays readable, and the
widgets can be tested without a device. The app owns the worker and the wire;
these two screens only ask a question and report what they are told, so the
rule that the main thread does not touch a port holds by construction.

The offer's wording is deliberately **not** the sibling rxved's or p2ked's.
It reflects the hardware: the X5D has a dump for Bank A and the combinations
(both user banks), but Bank G is General MIDI and has no dump, so it is
skipped. The text says so, because a generic sentence would be a lie about
this synth.
"""

from __future__ import annotations

import contextlib
import threading
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.screen import ModalScreen
from textual.widgets import Button, Static

__all__ = ["SCAN_OFFER", "ScanOffer", "ScanOfferScreen", "ScanScreen"]

#: The offer's three answers. Plain strings rather than an enum: they cross
#: a screen boundary as a value, and there is nothing to serialise.
ScanOffer = str  # "scan" | "later" | "never"

#: What the offer says. It has to be honest about the hardware, so it names
#: the user banks it reads silently and the read-only bank it skips. Kept here
#: rather than in the app so the sentence a person actually reads lives beside
#: the screen that shows it -- and so a test can assert the claim rather than
#: trust a call site to repeat it.
SCAN_OFFER = (
    "There is no name catalog yet, so the programs show as numbers.\n\n"
    "Scanning reads the names back from the unit. Bank A and the Combinations "
    "are read silently, one bulk message each: nothing is selected and nothing "
    "sounds. Bank G is read-only General MIDI and has no dump, so it is "
    "skipped. This changes nothing on the unit."
)


class ScanOfferScreen(ModalScreen[ScanOffer]):
    """Offer to build the name catalog when there is none at all.

    Three answers rather than a yes/no, because "not now" and "never ask
    again" are different, and only one of them should stop the question
    coming back. ``y`` scans, ``n`` and escape defer, ``d`` dismisses it for
    good; the three buttons say the same. Escape and ``n`` both mean
    "later" and never "never" -- a reflex dismissal must not change a
    preference.

    It displays the prompt it is handed and nothing else. Whether the answer
    starts a scan, is remembered, or is ignored is the app's to decide, which
    is what keeps this file free of MIDI.
    """

    DEFAULT_CSS = """
    ScanOfferScreen { align: center middle; }
    ScanOfferScreen > Vertical {
        width: 72; height: auto; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    ScanOfferScreen .prompt { margin-bottom: 1; }
    ScanOfferScreen > Vertical > Horizontal {
        height: auto; align: center middle;
    }
    ScanOfferScreen Button { margin: 0 1; }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("y", "scan", "Scan"),
        Binding("n", "later", "Not now"),
        Binding("d", "never", "Don't ask again"),
        # Escape leans the same way as `n`. It is the nearest key to hand and
        # the one most likely pressed without reading, so it must be the
        # reversible answer; `d` is the one that has to be meant.
        Binding("escape", "later", "Not now"),
    ]  # type: ignore[assignment]

    def __init__(self, prompt: str = SCAN_OFFER) -> None:
        super().__init__()
        self.prompt_text = prompt

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(self.prompt_text, classes="prompt")
            with Horizontal():
                yield Button("Scan", variant="primary", id="scan")
                yield Button("Not now", id="later")
                yield Button("Don't ask again", id="never")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        # The ids are the answers, so a press needs no lookup table. An id
        # of None should not happen, and "later" is the safe reading of it.
        self.dismiss(event.button.id or "later")

    def action_scan(self) -> None:
        self.dismiss("scan")

    def action_later(self) -> None:
        self.dismiss("later")

    def action_never(self) -> None:
        self.dismiss("never")


class ScanScreen(ModalScreen[None]):
    """Progress for a scan, with a Cancel button.

    The worker lives in the app; this only shows what it reports and raises
    a flag when the user cancels. The flag is read between banks -- a read in
    flight is not interrupted -- so cancelling is honest about stopping at
    the next boundary rather than mid-message, and a half-read bank is never
    left that way.

    Progress can arrive before this screen has composed: the worker is
    started and then the screen pushed, and the gap is real. ``set_progress``
    therefore keeps the latest line itself and treats a missing widget as
    "not mounted yet" rather than an error, so the first report is shown once
    the screen does compose instead of crashing the scan.
    """

    DEFAULT_CSS = """
    ScanScreen { align: center middle; }
    ScanScreen > Vertical {
        width: 72; height: auto; border: thick $accent;
        background: $surface; padding: 1 2;
    }
    ScanScreen .title { margin-bottom: 1; }
    ScanScreen > Vertical > Horizontal {
        height: auto; align: center middle;
    }
    ScanScreen Button { margin: 0 1; }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "cancel", "Cancel"),
        Binding("q", "cancel", "Cancel"),
    ]  # type: ignore[assignment]

    def __init__(self, cancel: threading.Event) -> None:
        super().__init__()
        self._cancel = cancel
        self._cancelled = False
        #: The latest line, kept here as well as on screen: the worker can
        #: report progress before this screen has composed, and a query for a
        #: widget that is not there yet must not raise.
        self._line = "starting…"

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("[b]Scanning the X5D[/b]", classes="title")
            yield Static(self._line, id="scan-line")
            with Horizontal():
                yield Button("Cancel", id="cancel")

    def set_progress(self, line: str) -> None:
        """Main thread. What the worker wants shown. Safe before mount."""
        self._line = line
        with contextlib.suppress(NoMatches):
            self.query_one("#scan-line", Static).update(line)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.action_cancel()

    def action_cancel(self) -> None:
        """Raise the flag; the scan stops at the next bank boundary."""
        if self._cancelled:
            return
        self._cancelled = True
        self._cancel.set()
        self.set_progress("cancelling — stopping after this bank…")
        with contextlib.suppress(NoMatches):
            self.query_one("#cancel", Button).disabled = True

    @property
    def cancelled(self) -> bool:
        """Whether Cancel has been pressed, for the worker to report."""
        return self._cancelled
