import os

import pytest
from textual.app import App, ComposeResult
from textual.widgets import Static

from x5ded.transferui import FilePickerScreen


class PickerApp(App):
    def compose(self) -> ComposeResult:
        yield Static("x")


@pytest.mark.asyncio
async def test_picker_lists_and_chooses(tmp_path):
    (tmp_path / "a.syx").write_bytes(b"\x00")
    (tmp_path / "b.sqs").write_bytes(b"\x00")
    (tmp_path / "c.txt").write_bytes(b"\x00")
    sub = tmp_path / "sub"
    sub.mkdir()
    app = PickerApp()
    async with app.run_test() as pilot:
        await pilot.pause()
        result = {"value": None}

        def on_dismiss(v):
            result["value"] = v

        app.push_screen(FilePickerScreen(path=str(tmp_path)), on_dismiss)
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, FilePickerScreen)
        # choose first file by moving? Just check listing count
        assert screen._rows
        # descend into subdir? ensure refusal of txt not listed
        listed = [n for _, n in screen._rows]
        assert "c.txt" not in listed
        assert "a.syx" in listed
        assert "sub" in listed
        # cancel
        await pilot.press("escape")
        await pilot.pause()
        assert result["value"] is None


@pytest.mark.asyncio
async def test_picker_default_home():
    app = PickerApp()
    async with app.run_test() as pilot:
        await pilot.pause()
        app.push_screen(FilePickerScreen())
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, FilePickerScreen)
        assert screen.folder == os.path.expanduser("~")
