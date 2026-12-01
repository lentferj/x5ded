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

"""The local settings cache: which port answered, and which channel.

Now a binding of :class:`vinsynlib.config.bind` rather than a seventh copy
of :class:`vinsynlib.config.Settings`. The behaviour, including the traps it
is written around, is the family's and lives in one place:

* A TOML boolean is not a channel. ``isinstance(True, int)`` is true, so a
  hand-edited ``channel = true`` used to come back as ``True``, pass every
  range check, and then ``0xC0 | True`` is MIDI channel 2 -- a wrong channel
  being not an error anywhere.
* Everything written is escaped. A port name is whatever ALSA reports, and a
  quote in one produces a file that is not TOML, which the writer then
  refuses to overwrite: a cache that never heals.
* Only :class:`OSError` is swallowed -- a read-only directory or a full disk,
  where forgetting a preference beats refusing to run.

What is added here is the name. One string decides what the one warning
message says, and it has to be right: several of these programs can be open
in one session, and a user who is told a file could not be parsed has to be
able to tell which one is unhappy.

The cache is per-user/per-tool, not per-checkout: its location is the
platform directory for the tool ``x5ded``, not the working directory.
"""

from __future__ import annotations

import argparse

from vinsynlib.config import (
    Settings,
    bind,
    config_dir,
    config_help,
    default_config_path,
    migrate_legacy_config,
)

DEFAULT_PATH = default_config_path("x5ded")

__all__ = [
    "DEFAULT_PATH",
    "apply_config_help",
    "bind",
    "config_dir",
    "config_help",
    "load_channel",
    "load_device_id",
    "load_last_port",
    "load_scan_offer_dismissed",
    "load_ui_str",
    "migrate_legacy_config",
    "save_channel",
    "save_device_id",
    "save_last_port",
    "save_scan_offer_dismissed",
    "save_ui_state",
    "settings",
    "update",
]

_settings = bind("x5ded", DEFAULT_PATH)


def settings() -> Settings:
    """The one bound settings object this app owns.

    The shared library screen persists its ui-state through a caller-supplied
    :class:`~vinsynlib.config.Settings`, and that object must be the same one
    that owns the rest of this app's config file. Returning the module's single
    binding keeps the owner stamp honest; building a second one would write the
    same path under a different owner.
    """
    return _settings


#: Module-level aliases, so every existing call site reads the same as it did
#: before: ``config.load_channel(path)``. The library takes the path as an
#: optional first argument exactly as these did, so nothing here wraps.
load_channel = _settings.load_channel
save_channel = _settings.save_channel
load_last_port = _settings.load_port
save_last_port = _settings.save_port
load_device_id = _settings.load_device_id
save_device_id = _settings.save_device_id

#: The one general-purpose setter, under the name it had here rather than the
#: private ``_update``. tests/test_connect.py writes a remembered port into a
#: temporary cache to exercise X5Bridge.connect(), and it needs to write a key
#: this module has no named accessor for. Private meant "do not call"; it is
#: called, so it is spelled in public.
update = _settings.update


def apply_config_help(parser: argparse.ArgumentParser, tool: str = "x5ded") -> None:
    """Set the help text for the --config argument in the parser.

    This is used to ensure the help text mentions the per-tool default path
    rather than always being ./config.toml.
    """
    for action in parser._actions:
        if action.dest == "config":
            action.help = config_help(tool)
            break


def load_scan_offer_dismissed(path: str | None = None) -> bool:
    """Whether the user chose "don't ask again" for the scan offer."""
    return bool(_settings.load_ui_bool("scan.offer_dismissed", path, default=False))


def save_scan_offer_dismissed(value: bool, path: str | None = None) -> None:
    """Remember the scan offer's "don't ask again" answer."""
    _settings.save_ui_state("scan.offer_dismissed", value, path)


def load_ui_str(
    key: str, path: str | None = None, *, default: str | None = None
) -> str | None:
    """Read one namespaced UI-state string from the config cache."""
    return _settings.load_ui_str(key, path, default=default)


def save_ui_state(
    key: str, value: str | int | float | bool | None, path: str | None = None
) -> None:
    """Write one namespaced UI-state scalar, or forget it with ``None``."""
    _settings.save_ui_state(key, value, path)
