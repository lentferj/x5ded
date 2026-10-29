# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""The build line that names which x5ded and vinsynlib are running."""

from __future__ import annotations

import pytest

from vinsynlib.build import Build
from x5ded import buildinfo
from x5ded.app import build_parser as app_build_parser
from x5ded.buildinfo import build_line
from x5ded.cli import build_parser as cli_build_parser


def test_build_line_names_both_components() -> None:
    line = build_line()
    assert "x5ded" in line
    assert "vinsynlib" in line


def test_build_line_says_built_from() -> None:
    assert "built from" in build_line()


def test_app_help_contains_build_line() -> None:
    assert "built from" in app_build_parser().format_help()


def test_cli_help_contains_build_line() -> None:
    assert "built from" in cli_build_parser().format_help()


def test_version_exits_zero_app(capsys: pytest.CaptureFixture[str]) -> None:
    parser = app_build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["--version"])
    assert exc.value.code == 0
    captured = capsys.readouterr()
    assert captured.out.strip() != ""


def test_version_exits_zero_cli(capsys: pytest.CaptureFixture[str]) -> None:
    parser = cli_build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["--version"])
    assert exc.value.code == 0
    captured = capsys.readouterr()
    assert captured.out.strip() != ""


def test_unknown_version_does_not_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(name: str, *, origin: str | None = None) -> Build:
        return Build(version=None, commit=None, tag=None)

    monkeypatch.setattr(buildinfo, "build_of", fake)
    assert "an unknown version" in build_line()
