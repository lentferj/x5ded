import os

import pytest
from textual.app import App, ComposeResult
from textual.widgets import DataTable, Static

from x5ded.transferui import FilePickerScreen, TransferProgressScreen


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


@pytest.mark.asyncio
async def test_progress_screen_shows_count():
    from textual.widgets import ProgressBar, Static

    app = PickerApp()
    async with app.run_test() as pilot:
        await pilot.pause()
        app.push_screen(TransferProgressScreen("Initialising", total=10))
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, TransferProgressScreen)
        screen.set_progress(3, 10, "writing slot 03")
        await pilot.pause()
        assert "writing slot 03" in str(
            screen.query_one("#transfer-line", Static).content
        )
        assert "3/10" in str(screen.query_one("#transfer-count", Static).content)
        assert screen.query_one(ProgressBar).progress == 3


@pytest.mark.asyncio
async def test_picker_remembers_the_last_folder(tmp_path):
    config_path = str(tmp_path / "config.toml")
    first = tmp_path / "first"
    first.mkdir()
    sub = first / "sub"
    sub.mkdir()
    (sub / "a.syx").write_bytes(b"\x00")

    app = PickerApp()
    app._config_path = config_path
    async with app.run_test() as pilot:
        await pilot.pause()
        app.push_screen(FilePickerScreen(path=str(first)))
        await pilot.pause()
        screen = app.screen
        table = screen.query_one("#picker-table", DataTable)
        table.focus()
        table.move_cursor(row=screen._rows.index((True, "sub")))
        await pilot.pause()
        screen.action_choose()
        await pilot.pause()
        assert screen.folder == str(sub)
        await pilot.press("escape")
        await pilot.pause()

    second = PickerApp()
    second._config_path = config_path
    async with second.run_test() as pilot:
        await pilot.pause()
        second.push_screen(FilePickerScreen())
        await pilot.pause()
        assert second.screen.folder == str(sub)


@pytest.mark.asyncio
async def test_picker_shows_the_parent_row(tmp_path):
    """The way back is a row, not only a key binding.

    ``..`` is the first row whenever the folder has a parent, but the
    cursor starts on the first real entry, so opening a one-file folder
    and pressing enter still chooses that file.
    """
    (tmp_path / "one.syx").write_bytes(b"\x00")
    app = PickerApp()
    async with app.run_test() as pilot:
        await pilot.pause()
        app.push_screen(FilePickerScreen(path=str(tmp_path)))
        await pilot.pause()
        screen = app.screen
        table = screen.query_one("#picker-table", DataTable)
        assert screen._rows[0] == (True, "..")
        assert str(table.get_row_at(0)[0]) == ".."
        assert str(table.get_row_at(1)[0]) == "one.syx"
        # The cursor is on the real entry, not on the navigation row.
        assert screen._cursor == 1
        assert table.cursor_row == 1
        # Up once, enter: back in the parent, the way enter on ``..`` goes.
        await pilot.press("up")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        assert screen.folder == os.path.dirname(str(tmp_path))


@pytest.mark.asyncio
async def test_the_filter_hides_the_parent_row(tmp_path):
    """``..`` is not a name to search for."""
    (tmp_path / "a.syx").write_bytes(b"\x00")
    app = PickerApp()
    async with app.run_test() as pilot:
        await pilot.pause()
        app.push_screen(FilePickerScreen(path=str(tmp_path)))
        await pilot.pause()
        screen = app.screen
        assert screen._rows[0] == (True, "..")
        screen.action_filter()
        await pilot.pause()
        screen._filter = "a"
        screen._populate()
        await pilot.pause()
        assert [n for _, n in screen._rows] == ["a.syx"]


@pytest.mark.asyncio
async def test_a_folder_with_only_the_parent_row_says_empty(tmp_path):
    """An empty folder lists ``..`` and still says there is nothing here."""
    empty = tmp_path / "empty"
    empty.mkdir()
    app = PickerApp()
    async with app.run_test() as pilot:
        await pilot.pause()
        app.push_screen(FilePickerScreen(path=str(empty)))
        await pilot.pause()
        screen = app.screen
        assert [n for _, n in screen._rows] == [".."]
        assert "no import files" in str(
            screen.query_one("#picker-status", Static).content
        )


@pytest.mark.asyncio
async def test_the_top_of_the_tree_has_no_parent_row():
    """At ``/`` there is nothing above, so no ``..`` row either."""
    app = PickerApp()
    async with app.run_test() as pilot:
        await pilot.pause()
        app.push_screen(FilePickerScreen(path="/"))
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, FilePickerScreen)
        assert all(name != ".." for _, name in screen._rows)
