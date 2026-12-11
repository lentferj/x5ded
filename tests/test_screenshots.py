# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Headless screenshot helpers and a smoke run."""

from __future__ import annotations

import pytest

from tools import capture_screenshots as cs


def test_screen_names_helper() -> None:
    assert cs.screen_names() == [
        "browser",
        "favourites-bank",
        "search",
        "rating-filter",
        "scan-offer",
        "device",
        "params",
        "combination",
        "multi",
        "fx",
        "library",
        "write-confirm",
        "init-bank",
        "import-mapping",
        "help",
    ]


def test_filename_helpers() -> None:
    assert cs.svg_filename("browser") == "browser.svg"
    assert cs.png_filename("browser") == "browser.png"


def test_screenshot_path(tmp_path) -> None:
    assert cs.screenshot_path(tmp_path, "browser") == tmp_path / "browser.svg"


def test_cairosvg_availability_is_bool() -> None:
    assert isinstance(cs.cairosvg_available(), bool)


@pytest.mark.asyncio
async def test_smoke_writes_svg(tmp_path) -> None:
    app = cs.make_app(cs.invented_catalog())
    output = cs.Output(
        directory=tmp_path,
        width=80,
        svg_only=cs.cairosvg_available() is False,
    )
    async with app.run_test(size=(120, 40)) as pilot:
        await cs.shot_browser(app, pilot)
        await cs.capture(app, pilot, "browser", output)
    assert (tmp_path / "browser.svg").exists()
    assert (tmp_path / "browser.svg").stat().st_size > 0
    if cs.cairosvg_available():
        assert (tmp_path / "browser.png").exists()
