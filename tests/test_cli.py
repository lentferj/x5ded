# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Command-line description of the family's exit codes."""

from __future__ import annotations

import pytest

from vinsynlib import spec
from x5ded.app import build_parser as app_build_parser
from x5ded.cli import build_parser as cli_build_parser


def test_cli_help_contains_exit_codes() -> None:
    help_text = cli_build_parser().format_help()
    for token in ("exit codes", "0", "1", "2", "built from"):
        assert token in help_text


def test_app_help_contains_exit_codes() -> None:
    help_text = app_build_parser().format_help()
    for token in ("exit codes", "0", "1", "2", "built from"):
        assert token in help_text


def test_cli_epilog_numbers_from_spec() -> None:
    parser = cli_build_parser()
    epilog = parser.epilog or ""
    assert str(spec.EXIT_OK) in epilog
    assert str(spec.EXIT_ERROR) in epilog
    assert str(spec.EXIT_USAGE) in epilog


def test_app_epilog_numbers_from_spec() -> None:
    parser = app_build_parser()
    epilog = parser.epilog or ""
    assert str(spec.EXIT_OK) in epilog
    assert str(spec.EXIT_ERROR) in epilog
    assert str(spec.EXIT_USAGE) in epilog


def test_cli_offline_command_parses() -> None:
    parser = cli_build_parser()
    args = parser.parse_args(["banks"])
    assert args.command == "banks"


def test_cli_bad_command_exits_2() -> None:
    parser = cli_build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["not-a-command"])
    assert exc.value.code == 2
