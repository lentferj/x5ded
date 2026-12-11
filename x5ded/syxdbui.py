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

"""The sysex library browser: the shared screen, constructed for this app.

The browser itself is :class:`vinsynlib.ui.library.LibraryScreen`; what lives
here is the construction the app's ``L`` key asks for. Every project-specific
piece arrives at the shared screen as a constructor seam: the store, the
favourites surface, the write gate, the device adapters of
:mod:`x5ded.syxdblib`, and the two ui-state toggles' file. The screen is pushed
by the app and dismissed by itself, so the dependency still runs one way only.

The ui-state toggles live in the app's own config file: the screen is handed the
app's config path and the app's own :class:`~vinsynlib.config.Settings` object,
so the toggles it persists carry this app's owner stamp and the screen's
``library.*`` keys sit beside the app's other remembered keys in one file with
one owner. The factory never builds a second settings object and never falls
back to the library's default.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from vinsynlib.ui.library import LibraryScreen as _SharedLibraryScreen
from vinsynlib.ui.library import SourceRow
from x5 import config as cfg
from x5 import dumps, sysex, syxdb
from x5 import messages as m
from x5ded.syxdblib import X5CaptureSource, X5Previewer, X5Sender
from x5ded.transferui import FilePickerScreen

__all__ = ["LibraryScreen", "build_library_screen"]

# Re-export the shared screen under its own name so the app can name it
# without reaching through this construction module's internals.
LibraryScreen = _SharedLibraryScreen


def _autoplay_reader(config_path: str | None) -> Callable[[], bool]:
    """The previewer's view of the screen's auto-play toggle.

    The screen persists the toggle on every flip, so the config file is the one
    channel the adapter can read the decision from at call time. Without a path
    there is no channel to read, so autoplay stays off rather than guessing.
    """

    def autoplay() -> bool:
        if config_path is None:
            return False
        return cfg.settings().load_ui_bool("library.autoplay", config_path) is True

    return autoplay


def _row_note(record: Any, match: Any | None = None) -> str:
    """The record's digest prefixes, for the detail line and duplicate prompts.

    The shared detail already shows the identity, provenance and annotations; the
    local screen also named the two digests. A store row carries them as
    attributes. A duplicate prompt may hand in the incoming record as raw bytes;
    the kind comes from the match when present, otherwise it is inferred from the
    record width (164 program, 136 combination). Any other width still returns
    the empty string rather than guessing.
    """
    sound = getattr(record, "sound_digest", None)
    full = getattr(record, "full_digest", None)
    if (sound is None or full is None) and isinstance(record, (bytes, bytearray)):
        kind = getattr(getattr(match, "row", None), "kind", None)
        if kind not in (syxdb.PROGRAM, syxdb.COMBINATION):
            width = len(record)
            if width == dumps.PROGRAM_RECORD:
                kind = syxdb.PROGRAM
            elif width == dumps.COMBINATION_RECORD:
                kind = syxdb.COMBINATION
            else:
                kind = None
        if kind in (syxdb.PROGRAM, syxdb.COMBINATION):
            raw = bytes(record)
            sound = syxdb.sound_digest(raw, kind)
            full = syxdb.full_digest(raw)
    if sound is None or full is None:
        return ""
    return f"sound {str(sound)[:16]} · full {str(full)[:16]}"


def _import_source(app: Any) -> Callable[[], None]:
    """Push-based import source: opens the picker, delivers via ``stage_import``.

    The picker remembers its own folder in the app's config, so the source opens
    it with no path and no app-side folder state. The callback stages the rows,
    a read error, or a bare dismissal; a screen that no longer exposes
    ``stage_import`` (a chain torn down while the picker was up) is a no-op, not
    a crash.
    """

    def source() -> None:
        def picked(path: str | None) -> None:
            screen = getattr(app, "screen", None)
            stage = getattr(screen, "stage_import", None)
            if not callable(stage):
                return
            if not path:
                stage()
                return
            try:
                library = sysex.read_library(path)
            except (OSError, ValueError) as exc:
                stage(error=f"{path}: {exc}")
                return
            source_kind = "sqs" if str(path).lower().endswith(".sqs") else "syx"
            rows: list[SourceRow] = []
            for bank in getattr(library, "banks", ()) or ():
                for rec in getattr(bank, "records", ()) or ():
                    record = bytes(rec.record)
                    rows.append(
                        SourceRow(
                            name=m.decode_name(record[: m.NAME_LEN]),
                            record=record,
                            kind=rec.kind,
                            slot=rec.slot,
                            source_kind=source_kind,
                            source_path=str(path),
                            source_label=getattr(bank, "label", "") or "",
                        )
                    )
            stage(rows)

        app.push_screen(FilePickerScreen(), picked)

    return source


def _coerce_store(value: Any) -> syxdb.SyxLibrary | Any:
    """Resolve the app's library seam to a store the screen can use.

    ``None`` means the app's own bound default store. A value that already
    behaves like a store (it exposes a callable ``list_records``) is passed
    through unchanged, duck-typed the way the family does. Anything else
    that is path-like is opened through :class:`x5.syxdb.SyxLibrary`, so the
    X5 codec travels with it; the shared screen's own coercion would open a
    codec-less store, and inserts would fail. A value that is neither a
    store nor a path is refused with the same kind of :class:`ValueError`
    the shared coercion raises, naming the value's type rather than turning
    it into a file name.
    """
    if value is None:
        return syxdb.SyxLibrary()
    if callable(getattr(value, "list_records", None)):
        return value
    try:
        path = os.fspath(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"library must be a store or a path, not "
            f"{type(value).__name__}; pass a store or an os.PathLike path"
        ) from exc
    return syxdb.SyxLibrary(path)


def build_library_screen(app: Any) -> LibraryScreen:
    """Construct the shared library screen with this app's seams.

    The store comes from the app when one is injected and is otherwise the
    bound default store. A path is opened through the bound store so the X5
    codec travels with it; a store is passed through unchanged. A value that
    is neither a store nor a path is refused rather than coerced into a file
    name.
    """
    library = _coerce_store(getattr(app, "library", None))

    config_path = getattr(app, "_config_path", None)
    # The app's own workers guard MIDI with `_lock`; the adapters hold that
    # same mutex around their device calls, with `_exchange` the session claim.
    device_lock = getattr(app, "_lock", None)
    capture_source = X5CaptureSource(
        getattr(app, "device", None),
        exchange=getattr(app, "_exchange", None),
        busy_gate=getattr(app, "_busy_gate", None),
        is_busy=lambda: bool(getattr(app, "_busy", False)),
        favorites=getattr(app, "favorites", None),
        lock=device_lock,
    )
    previewer = X5Previewer(
        getattr(app, "device", None),
        exchange=getattr(app, "_exchange", None),
        busy_gate=getattr(app, "_busy_gate", None),
        write_gate=getattr(app, "_write_gate", None),
        is_busy=lambda: bool(getattr(app, "_busy", False)),
        autoplay=_autoplay_reader(config_path),
        lock=device_lock,
    )
    send = getattr(app, "library_send", None)
    if not callable(send):

        def send(bank: Any) -> None:
            raise RuntimeError("library_send not wired")

    sender = X5Sender(send, write_gate=getattr(app, "_write_gate", None))

    return _SharedLibraryScreen(
        library,
        favorites=getattr(app, "favorites", None),
        write_gate=getattr(app, "_write_gate", None),
        send_handler=sender.send,
        previewer=previewer,
        capture_source=capture_source,
        import_source=_import_source(app),
        ui_state_path=config_path,
        ui_state_settings=cfg.settings(),
        row_note=_row_note,
    )
