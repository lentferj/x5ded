#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""Capture ``docs/screenshots`` from the browser in demo mode.

Drives the Textual app headlessly through ``App.run_test``, exports each
screen with ``App.export_screenshot`` and converts the SVG to PNG when the
optional ``cairosvg`` converter is installed. No MIDI port is opened and no
live-names file is written: the device is the demo and ``live_path`` is None.
"""

from __future__ import annotations

import argparse
import asyncio
import html
import re
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    from cairosvg import svg2png  # type: ignore[import-not-found,import-untyped]
except ImportError:  # pragma: no cover - environment check
    svg2png = None  # type: ignore[assignment]

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from vinsynlib.ui.library import LibraryScreen  # noqa: E402
from vinsynlib.ui.modals import (  # noqa: E402
    RatingFilter,
    RatingFilterScreen,
    SearchScreen,
)
from vinsynlib.ui.report import ReportScreen  # noqa: E402
from x5 import catalog as cat  # noqa: E402
from x5 import dumps, sysex, syxdb  # noqa: E402
from x5 import favorites as fav  # noqa: E402
from x5 import messages as m  # noqa: E402
from x5ded.app import X5dedApp  # noqa: E402
from x5ded.combinationscreen import CombinationScreen  # noqa: E402
from x5ded.demo import DemoDevice, demo_name  # noqa: E402
from x5ded.multiscreen import MultiScreen  # noqa: E402
from x5ded.paramsui import ParamsScreen  # noqa: E402
from x5ded.scan import SCAN_OFFER, ScanOfferScreen  # noqa: E402
from x5ded.transferui import ImportMappingScreen, InitBankScreen  # noqa: E402
from x5ded.writeui import WriteConfirmScreen, WritePlan  # noqa: E402

DEFAULT_OUT = REPO_ROOT / "docs" / "screenshots"
SCREEN_W = 820
SCREEN_NAMES = [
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

#: Terminal size per shot. The Multi table and the library need the width, and
#: Multi needs the rows or its per-part report crowds the table out.
SCREEN_SIZES: dict[str, tuple[int, int]] = {
    "multi": (132, 46),
    "library": (132, 42),
    "params": (120, 42),
    "combination": (120, 42),
    "fx": (120, 42),
}


def screen_names() -> list[str]:
    """The screens this tool captures, in order."""
    return list(SCREEN_NAMES)


def cairosvg_available() -> bool:
    """Whether the optional PNG converter is importable."""
    return svg2png is not None


def svg_filename(name: str) -> str:
    """Filename for a screen's SVG export."""
    return f"{name}.svg"


def png_filename(name: str) -> str:
    """Filename for a screen's PNG export."""
    return f"{name}.png"


def screenshot_path(directory: Any, name: str) -> Path:
    """Path to a screen's SVG export inside ``directory``."""
    return Path(directory) / svg_filename(name)


@dataclass(frozen=True)
class Output:
    """Where a shot goes and how wide its PNG is."""

    directory: Path
    width: int
    svg_only: bool


def fix_svg(svg: str) -> str:
    """Terminal font, no remote fonts, no window chrome."""
    svg = svg.replace(
        "font-family: Fira Code, monospace",
        'font-family: "DejaVu Sans Mono", monospace',
    )
    svg = re.sub(r"@font-face\s*\{[^}]+\}", "", svg)
    svg = re.sub(r"<circle[^>]*/>", "", svg)
    svg = re.sub(r"<circle[^>]*>.*?</circle>", "", svg)
    svg = re.sub(r'<text[^>]*class="[^"]*-title"[^>]*>.*?</text>', "", svg)
    return svg


def screen_text(svg: str) -> str:
    """The visible text of a shot."""
    text = re.sub(r"<style.*?</style>", "", svg, flags=re.S)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = text.replace("\xa0", " ")
    lines = [line.rstrip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line.strip())


def invented_catalog() -> cat.Catalog:
    """A small catalog of invented names."""
    return cat.Catalog(
        [
            cat.Entry("A", 0, "Book Name"),
            cat.Entry("A", 1, "Rusted Pad"),
            cat.Entry("A", 2, "Amber Keys"),
        ],
        source="demo (invented names)",
    )


def invented_favourites() -> fav.Favorites:
    """Two favourite slots in memory, so the favourites view has content."""
    store = fav.Favorites(":memory:")
    store.add("A", 0, name="Book Name", rating=5, tags="demo")
    store.add("A", 2, name="Amber Keys", rating=3)
    return store


def invented_library() -> syxdb.SyxLibrary:
    """Three program rows in memory, named from the demo's invented pool."""
    store = syxdb.SyxLibrary(":memory:")
    for index, name in enumerate(demo_name("A", slot) for slot in range(3)):
        record = bytearray(dumps.PROGRAM_RECORD)
        record[: m.NAME_LEN] = bytes(m.encode_name(name))
        record[m.NAME_LEN] = 0x80 | index
        store.insert_record(
            bytes(record),
            kind=syxdb.PROGRAM,
            source_kind="demo",
            source_label="demo A",
            source_slot=index,
        )
    return store


def make_app(
    catalog: cat.Catalog,
    *,
    favorites: Any = None,
    library: Any = None,
) -> X5dedApp:
    """One fresh browser over the demo, with no MIDI port and no cache."""
    return X5dedApp(
        DemoDevice(),
        catalog=catalog,
        favorites=favorites,
        library=library,
        live_path=None,
    )


async def wait_for_text(
    app: X5dedApp, pilot: Any, marker: str, tries: int = 200
) -> None:
    """Poll the visible text until it contains ``marker``."""
    for _ in range(tries):
        if marker.lower() in screen_text(app.export_screenshot()).lower():
            return
        await pilot.pause()
    raise AssertionError(f"never saw {marker!r} on screen")


async def wait_for_screen(
    app: X5dedApp, pilot: Any, cls: type, tries: int = 200
) -> None:
    """Poll until the top screen is an instance of ``cls``."""
    for _ in range(tries):
        if isinstance(app.screen, cls):
            return
        await pilot.pause()
    raise AssertionError(
        f"top screen is {type(app.screen).__name__}, not {cls.__name__}"
    )


async def capture(app: X5dedApp, pilot: Any, name: str, output: Output) -> str:
    """Export, fix, write the SVG and (if possible) the PNG."""
    await pilot.pause()
    svg = fix_svg(app.export_screenshot())
    out_svg = output.directory / svg_filename(name)
    out_svg.write_text(svg, encoding="utf-8")
    if output.svg_only or svg2png is None:
        print(f"  {svg_filename(name)} ({out_svg.stat().st_size // 1024} KB)")
    else:
        out_png = output.directory / png_filename(name)
        svg2png(
            bytestring=svg.encode(),
            write_to=str(out_png),
            output_width=output.width,
        )
        print(f"  {png_filename(name)} ({out_png.stat().st_size // 1024} KB)")
    return svg


def check(name: str, svg: str, markers: list[str]) -> None:
    """Every marker must be present in the shot."""
    text = screen_text(svg).lower()
    missing = [marker for marker in markers if marker.lower() not in text]
    if missing:
        raise AssertionError(
            f"{name}: marker(s) {missing} not in shot text:\n{text[:900]}"
        )
    print(f"  markers ok: {markers}")


async def shot_browser(app: X5dedApp, pilot: Any) -> None:
    """The two-pane browser."""
    await pilot.pause()
    await wait_for_text(app, pilot, "Book Name")


async def shot_search(app: X5dedApp, pilot: Any) -> None:
    """The search screen."""
    await pilot.press("slash")
    await wait_for_screen(app, pilot, SearchScreen)


async def shot_rating_filter(app: X5dedApp, pilot: Any) -> None:
    """The rating filter screen."""
    app.push_screen(RatingFilterScreen(RatingFilter(stars=0, at_least=False)))
    await wait_for_screen(app, pilot, RatingFilterScreen)


async def shot_scan_offer(app: X5dedApp, pilot: Any) -> None:
    """The scan offer screen."""
    app.push_screen(ScanOfferScreen(SCAN_OFFER))
    await wait_for_screen(app, pilot, ScanOfferScreen)


async def shot_help(app: X5dedApp, pilot: Any) -> None:
    """The help screen."""
    app.action_help()
    await wait_for_screen(app, pilot, ReportScreen)


async def shot_favourites_bank(app: X5dedApp, pilot: Any) -> None:
    """The favourites view for the current bank."""
    await wait_for_text(app, pilot, "Book Name")
    await pilot.press("F")
    await wait_for_text(app, pilot, "favourites in this bank")


async def shot_device(app: X5dedApp, pilot: Any) -> None:
    """The device report."""
    app.action_device_info()
    await wait_for_screen(app, pilot, ReportScreen)
    await wait_for_text(app, pilot, "global channel")


async def shot_params(app: X5dedApp, pilot: Any) -> None:
    """The program-parameter list."""
    await wait_for_text(app, pilot, "Book Name")
    app.action_params()
    await wait_for_screen(app, pilot, ParamsScreen)


async def shot_combination(app: X5dedApp, pilot: Any) -> None:
    """The eight-Timbre Combination editor."""
    await wait_for_text(app, pilot, "Book Name")
    app._fill("C")
    await pilot.pause()
    app.action_combination()
    await wait_for_screen(app, pilot, CombinationScreen)


async def shot_multi(app: X5dedApp, pilot: Any) -> None:
    """The live Multi editor."""
    app.action_multi()
    await wait_for_screen(app, pilot, MultiScreen)


async def shot_fx(app: X5dedApp, pilot: Any) -> None:
    """The FX parameter list."""
    await wait_for_text(app, pilot, "Book Name")
    app.action_fx()
    await wait_for_screen(app, pilot, ParamsScreen)


async def shot_library(app: X5dedApp, pilot: Any) -> None:
    """The sysex library browser."""
    app.action_open_library()
    await wait_for_screen(app, pilot, LibraryScreen)
    await wait_for_text(app, pilot, "Sysex library")


async def shot_write_confirm(app: X5dedApp, pilot: Any) -> None:
    """The write confirmation, before the gate fires."""
    plan = WritePlan(
        kind="import",
        target="Bank A (100 programs)",
        summary="3 step(s), 3 overwrite(s)",
        backup_path="auto",
    )
    app.push_screen(WriteConfirmScreen(plan))
    await wait_for_screen(app, pilot, WriteConfirmScreen)


async def shot_init_bank(app: X5dedApp, pilot: Any) -> None:
    """The Init Bank confirmation with its own gate."""
    app.push_screen(InitBankScreen(gate=app._write_gate, bank="A"))
    await wait_for_screen(app, pilot, InitBankScreen)


async def shot_import_mapping(app: X5dedApp, pilot: Any) -> None:
    """The source-to-slot mapping screen for an import."""
    demo = DemoDevice()
    targets = [bytes(record) for record in demo.read_bank_dump("A").records]
    records = []
    for slot in range(3):
        record = bytearray(dumps.PROGRAM_RECORD)
        record[: m.NAME_LEN] = bytes(m.encode_name(demo_name("A", slot)))
        records.append(
            sysex.LibraryRecord(
                function=m.Function.PROGRAM_DUMP,
                kind="program",
                slot=slot,
                record=bytes(record),
                source="demo.syx",
            )
        )
    bank = sysex.SourceBank(
        index=0, kind="program", label="demo.syx", records=tuple(records)
    )
    app.push_screen(ImportMappingScreen(bank, targets, title="Assign programs"))
    await wait_for_screen(app, pilot, ImportMappingScreen)


MARKERS: dict[str, list[str]] = {
    "browser": ["Book Name"],
    "favourites-bank": ["favourites in this bank"],
    "search": ["Search"],
    "rating-filter": ["Rating filter"],
    "scan-offer": ["no name catalog yet"],
    "device": ["global channel"],
    "params": ["parameters"],
    "combination": ["Combination"],
    "multi": ["Multi parameters"],
    "fx": ["FX"],
    "library": ["Sysex library"],
    "write-confirm": ["Confirm write"],
    "init-bank": ["Initialise"],
    "import-mapping": ["Assign"],
    "help": ["Two panes"],
}

SHOT_FUNCTIONS: dict[str, Callable[[X5dedApp, Any], Awaitable[None]]] = {
    "browser": shot_browser,
    "favourites-bank": shot_favourites_bank,
    "search": shot_search,
    "rating-filter": shot_rating_filter,
    "scan-offer": shot_scan_offer,
    "device": shot_device,
    "params": shot_params,
    "combination": shot_combination,
    "multi": shot_multi,
    "fx": shot_fx,
    "library": shot_library,
    "write-confirm": shot_write_confirm,
    "init-bank": shot_init_bank,
    "import-mapping": shot_import_mapping,
    "help": shot_help,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="capture screenshots")
    parser.add_argument(
        "--out",
        "--output-dir",
        dest="out",
        default=str(DEFAULT_OUT),
        metavar="DIR",
        help=f"where the shots go (default: {DEFAULT_OUT})",
    )
    png_group = parser.add_mutually_exclusive_group()
    png_group.add_argument(
        "--png",
        dest="png",
        action="store_true",
        default=None,
        help="write PNGs (default when cairosvg is available)",
    )
    png_group.add_argument(
        "--no-png",
        dest="png",
        action="store_false",
        default=None,
        help="skip PNG conversion",
    )
    parser.add_argument(
        "--list",
        dest="list_screens",
        action="store_true",
        help="print the screen names and exit",
    )
    parser.add_argument(
        "--width",
        type=int,
        default=SCREEN_W,
        metavar="PX",
        help=f"PNG width in pixels (default: {SCREEN_W})",
    )
    return parser


async def run(args: argparse.Namespace) -> int:
    if args.list_screens:
        for name in screen_names():
            print(name)
        return 0

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    png = args.png
    if png is None:
        png = cairosvg_available()
    output = Output(out_dir, args.width, not (png and cairosvg_available()))

    for name in screen_names():
        favorites = invented_favourites() if name == "favourites-bank" else None
        library = invented_library() if name == "library" else None
        app = make_app(invented_catalog(), favorites=favorites, library=library)
        print(f"--- {name} ---")
        async with app.run_test(size=SCREEN_SIZES.get(name, (120, 40))) as pilot:
            await SHOT_FUNCTIONS[name](app, pilot)
            svg = await capture(app, pilot, name, output)
        check(name, svg, MARKERS[name])
        print(screen_text(svg)[:900])
        print()

    print(f"Done. Screenshots in {out_dir}")
    if svg2png is None:
        print("PNG needs the optional cairosvg converter; SVGs written.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.width < 1:
        raise SystemExit("error: --width must be at least 1")
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
