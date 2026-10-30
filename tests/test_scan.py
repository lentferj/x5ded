# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.

"""The scan screens and the silent A/C scan, with no hardware."""

from __future__ import annotations

import argparse
import threading
import types

import pytest

from x5 import catalog as cat
from x5 import config as cfg
from x5 import livenames
from x5ded.app import X5dedApp
from x5ded.demo import DemoDevice
from x5ded.scan import ScanOfferScreen, ScanScreen


class ScanDevice(DemoDevice):
    """A demo device that remembers which banks were asked for."""

    def __init__(self) -> None:
        super().__init__()
        self.reads: list[str] = []

    def read_bank_names(self, bank_id: str, *, timeout=None):
        self.reads.append(bank_id)
        return super().read_bank_names(bank_id, timeout=timeout)


class BlockingDevice(ScanDevice):
    """Blocks the first read until the test releases it."""

    def __init__(self) -> None:
        super().__init__()
        self.entered = threading.Event()
        self.release = threading.Event()

    def read_bank_names(self, bank_id: str, *, timeout=None):
        self.reads.append(bank_id)
        if len(self.reads) == 1:
            self.entered.set()
            self.release.wait(5)
        return DemoDevice.read_bank_names(self, bank_id, timeout=timeout)


def _answer(screen: ScanOfferScreen, action: str) -> list[str]:
    seen: list[str] = []
    screen.dismiss = seen.append  # type: ignore[method-assign]
    getattr(screen, action)()
    return seen


class TestScanOfferScreen:
    def test_scan_answer(self):
        assert _answer(ScanOfferScreen(), "action_scan") == ["scan"]

    def test_later_answer(self):
        assert _answer(ScanOfferScreen(), "action_later") == ["later"]

    def test_never_answer(self):
        assert _answer(ScanOfferScreen(), "action_never") == ["never"]

    def test_buttons_carry_the_three_answers(self):
        for button_id, expected in (
            ("scan", "scan"),
            ("later", "later"),
            ("never", "never"),
        ):
            screen = ScanOfferScreen()
            seen: list[str] = []
            screen.dismiss = seen.append  # type: ignore[method-assign]
            event = types.SimpleNamespace(button=types.SimpleNamespace(id=button_id))
            screen.on_button_pressed(event)
            assert seen == [expected]


class TestScanScreen:
    def test_progress_before_mount_is_kept(self):
        screen = ScanScreen(threading.Event())
        screen.set_progress("scanned A")
        assert screen._line == "scanned A"

    def test_cancel_sets_the_event(self):
        event = threading.Event()
        screen = ScanScreen(event)
        screen.action_cancel()
        assert screen.cancelled
        assert event.is_set()

    def test_cancel_is_idempotent(self):
        event = threading.Event()
        screen = ScanScreen(event)
        screen.action_cancel()
        screen.action_cancel()
        assert screen.cancelled
        assert event.is_set()


@pytest.fixture
def app(tmp_path):
    return X5dedApp(
        ScanDevice(),
        catalog=cat.empty(),
        live_path=str(tmp_path / "live-names.json"),
    )


class TestScanDevice:
    async def test_scan_reads_a_and_c_but_not_g(self, app):
        app._read_all_banks = lambda: None  # type: ignore[method-assign]
        async with app.run_test() as pilot:
            await pilot.pause()
            app.action_scan_device()
            for _ in range(30):
                await pilot.pause()
                if not app._scanning:
                    break
            assert app.device.reads == ["A", "C"]
            assert "G" not in app.device.reads
            assert app.catalog.has_live("A")
            assert app.catalog.has_live("C")
            assert app.device.selected_log == []

    async def test_demo_is_refused_and_reads_nothing(self, tmp_path):
        device = ScanDevice()
        app = X5dedApp(device, catalog=cat.empty(), live_path=None)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.action_scan_device()
            await pilot.pause()
            status = str(app.query_one("#status").content)
            assert "demo" in status.lower()
            assert "invents" in status.lower()
            assert device.reads == []
            assert not (tmp_path / "live-names.json").exists()

    async def test_cancel_stops_between_banks(self, tmp_path):
        device = BlockingDevice()
        app = X5dedApp(
            device,
            catalog=cat.empty(),
            live_path=str(tmp_path / "live-names.json"),
        )
        app._read_all_banks = lambda: None  # type: ignore[method-assign]
        async with app.run_test() as pilot:
            await pilot.pause()
            app.action_scan_device()
            for _ in range(50):
                await pilot.pause()
                if device.entered.is_set():
                    break
            assert device.entered.is_set()
            app.action_scan_device()  # the second S is the stop
            device.release.set()
            for _ in range(30):
                await pilot.pause()
                if not app._scanning:
                    break
            assert device.reads == ["A"]
            assert not app._scanning


class TestScanOffer:
    async def test_no_offer_when_the_catalog_has_names(self, tmp_path):
        app = X5dedApp(
            ScanDevice(),
            catalog=cat.Catalog([cat.Entry("A", 0, "Book Name")]),
            live_path=str(tmp_path / "live-names.json"),
        )
        async with app.run_test() as pilot:
            await pilot.pause()
            app._maybe_offer_scan()
            await pilot.pause()
            assert not isinstance(app.screen, ScanOfferScreen)

    async def test_offer_when_there_is_nothing(self, tmp_path):
        app = X5dedApp(
            ScanDevice(),
            catalog=cat.empty(),
            live_path=str(tmp_path / "live-names.json"),
        )
        # No startup read: the offer is for the case where the unit did not
        # answer and there is nothing cached either.
        app._read_all_banks = lambda: None  # type: ignore[method-assign]
        async with app.run_test() as pilot:
            await pilot.pause()
            app._maybe_offer_scan()
            await pilot.pause()
            assert isinstance(app.screen, ScanOfferScreen)

    async def test_never_is_remembered(self, tmp_path):
        config_path = str(tmp_path / "config.toml")
        app = X5dedApp(
            ScanDevice(),
            catalog=cat.empty(),
            config_path=config_path,
            live_path=str(tmp_path / "live-names.json"),
        )
        async with app.run_test() as pilot:
            await pilot.pause()
            app._scan_offer_answered("never")
            await pilot.pause()
            assert app._scan_offer_dismissed
        assert cfg.load_scan_offer_dismissed(config_path) is True


class TestScanConfig:
    def test_round_trip(self, tmp_path):
        path = str(tmp_path / "config.toml")
        assert cfg.load_scan_offer_dismissed(path) is False
        cfg.save_scan_offer_dismissed(True, path)
        assert cfg.load_scan_offer_dismissed(path) is True


class TestCliScan:
    def test_it_reads_a_and_c_and_writes_the_cache(self, capsys, tmp_path):
        from x5ded.cli import _cmd_scan

        device = ScanDevice()
        path = tmp_path / "live-names.json"
        args = argparse.Namespace(
            catalog=str(tmp_path / "missing.json"),
            live_names=str(path),
            demo=False,
        )
        _cmd_scan(device, args)
        out = capsys.readouterr().out
        assert "A: read 100 names" in out
        assert "C: read 100 names" in out
        assert "skipped" in out
        assert path.exists()
        saved = livenames.load(str(path))
        assert livenames.key("A", 0) in saved
        assert livenames.key("C", 0) in saved

    def test_demo_does_not_write(self, capsys, tmp_path):
        from x5ded.cli import _cmd_scan

        path = tmp_path / "live-names.json"
        args = argparse.Namespace(
            catalog=str(tmp_path / "missing.json"),
            live_names=str(path),
            demo=True,
        )
        _cmd_scan(ScanDevice(), args)
        assert "A: read 100 names" in capsys.readouterr().out
        assert not path.exists()
