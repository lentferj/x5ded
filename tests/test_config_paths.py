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

"""The suite must not write the application's config into the checkout.

``config.DEFAULT_PATH`` is now the per-platform path ``~/.config/x5ded/config.toml``
(or equivalent on Windows/macOS). That is the right default for the application
-- it is a disposable per-tool cache of which port answered last, which is
outside the checkout rather than in it, as distinct from the favourites store,
which is the user's own work and lives in the platform data directory. It is
the wrong thing for a test, which would drop the file into whatever directory
pytest was started from.

Being outside the checkout is what makes this worth a test rather than a habit:
the file never appears in ``git status``, so the only evidence is somebody
noticing it sitting next to the source. One was, dated during a test run.

Both checks below were this file's own AST walk, copied into each project in
the family. They are now one call into :mod:`vinsynlib.devchecks`, so a fix
to the walk is a fix in all nine rather than in whichever one noticed.
"""

import ast
import os
from pathlib import Path

from vinsynlib import devchecks


def _here() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def _config_saves():
    for name, tree in devchecks.iter_test_sources(_here()):
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr.startswith("save_")
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "config"
            ):
                yield name, node


def test_every_config_save_in_the_suite_names_its_file():
    offenders = devchecks.config_saves_without_path(_here())
    assert not offenders, (
        f"{offenders} save to config.DEFAULT_PATH, which is relative to the "
        f"working directory. Pass a tmp_path."
    )


def test_the_check_has_something_to_check():
    """Guard against the search passing because it matched nothing.

    Counts every ``config.save_*`` in the suite, offending or not:
    :func:`devchecks.config_saves_without_path` returns only the offenders, so
    "none" from it means nothing at all on its own.
    """
    assert list(_config_saves()), "no config.save_* calls found; the check is vacuous"


def test_this_project_imports_no_sibling():
    """A sibling project's package is not installed beside this one.

    emorphed had a function importing ``nano.config`` -- nanosyned's package
    -- which worked in the project it was copied from and raised ImportError
    the moment ``--config`` was used there.
    """
    root = os.path.dirname(_here())
    offenders = []
    for pkg in ("x5", "x5ded"):
        directory = os.path.join(root, pkg)
        for name in sorted(os.listdir(directory)):
            if name.endswith(".py"):
                offenders += devchecks.foreign_imports(
                    os.path.join(directory, name),
                    own=("x5", "x5ded", "vinsynlib"),
                )
    assert not offenders, offenders


def test_default_path_is_absolute_and_ends_with_x5ded_config_toml():
    """DEFAULT_PATH should be absolute and end with x5ded/config.toml."""
    from x5 import config as cfg

    expected_tail = os.path.join("x5ded", "config.toml")
    assert os.path.isabs(cfg.DEFAULT_PATH), (
        f"DEFAULT_PATH is not absolute: {cfg.DEFAULT_PATH}"
    )
    assert cfg.DEFAULT_PATH.endswith(expected_tail), (
        f"DEFAULT_PATH does not end with {expected_tail}: {cfg.DEFAULT_PATH}"
    )


def test_app_help_mentions_per_tool_default():
    """x5ded --help should mention the per-tool default and not say ./config.toml."""
    from x5ded.app import build_parser

    parser = build_parser()
    help_text = parser.format_help()
    expected = os.path.join("x5ded", "config.toml")
    assert expected in help_text, (
        f"Help text does not mention per-tool default {expected}: {help_text}"
    )
    assert "./config.toml" not in help_text, (
        f"Help text incorrectly mentions ./config.toml: {help_text}"
    )


def test_cli_help_mentions_per_tool_default():
    """x5cli --help should mention the per-tool default and not say ./config.toml."""
    from x5ded.cli import build_parser

    parser = build_parser()
    help_text = parser.format_help()
    expected = os.path.join("x5ded", "config.toml")
    assert expected in help_text, (
        f"Help text does not mention per-tool default {expected}: {help_text}"
    )
    assert "./config.toml" not in help_text, (
        f"Help text incorrectly mentions ./config.toml: {help_text}"
    )


def test_migrate_legacy_config(tmp_path, monkeypatch):
    """migrate_legacy_config copies a legacy ./config.toml into the target."""
    from x5 import config as cfg

    monkeypatch.chdir(tmp_path)
    legacy_path = tmp_path / "config.toml"
    legacy_path.write_text('# x5ded\nport = "test"\n')

    test_target = tmp_path / "target_config.toml"
    result = cfg.migrate_legacy_config(
        "x5ded", legacy=str(legacy_path), target=str(test_target)
    )
    assert result is not None, "migrate_legacy_config should have returned a path"
    assert Path(result) == test_target, f"Expected {test_target}, got {result}"

    assert legacy_path.exists(), "Legacy file should still exist"
    assert test_target.exists(), "Target should have been created"
    assert legacy_path.read_text() == '# x5ded\nport = "test"\n'

    result2 = cfg.migrate_legacy_config(
        "x5ded", legacy=str(legacy_path), target=str(test_target)
    )
    assert result2 is None, (
        "migrate_legacy_config should return None when target already exists"
    )


def test_apply_config_help_names_the_tool_default():
    """The shared helper sets the --config help to this tool's real path."""
    import argparse

    from x5 import config as cfg

    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    cfg.apply_config_help(parser, "x5ded")
    action = next(a for a in parser._actions if a.dest == "config")
    assert action.help == cfg.config_help("x5ded")


def test_explicit_config_wins_over_default():
    """An explicit --config argument should win over the default."""
    from x5ded.cli import build_parser

    parser = build_parser()

    # Test with --config argument
    args = parser.parse_args(["--config", "/custom/path/config.toml", "banks"])
    assert args.config == "/custom/path/config.toml"

    # Test without --config argument
    args = parser.parse_args(["banks"])
    assert args.config is None
