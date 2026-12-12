# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors

"""Tests for x5.backup bindings."""

import os

from x5 import backup


class TestBackup:
    def test_save_load_list_and_defaults(self, tmp_path, monkeypatch):
        target = str(tmp_path / "backups" / "20250101-000000")
        os.makedirs(target, exist_ok=True)
        blocks = {"a.bin": b"hello", "b.bin": b"world"}
        path = backup.save(
            kind="patch",
            slot="A01",
            name="TestPatch",
            device_id="dev123",
            source="unit",
            blocks=blocks,
            directory=target,
        )
        loaded = backup.load(path)
        assert loaded.kind == "patch"
        assert loaded.slot == "A01"
        assert loaded.name == "TestPatch"
        assert loaded.blocks == blocks
        backups = backup.list_backups(target)
        assert len(backups) == 1
        assert backups[0].kind == "patch"
        assert backups[0].blocks == blocks

    def test_missing_directory_is_created(self, tmp_path):
        target = str(tmp_path / "newdir" / "sub")
        blocks = {"x.bin": b"data"}
        path = backup.save(
            kind="bank",
            slot="B01",
            name="Bank",
            device_id="d",
            source="s",
            blocks=blocks,
            directory=target,
        )
        assert os.path.isdir(target)
        assert os.path.exists(path)

    def test_default_root_under_temp_x5ded_backups(self, tmp_path, monkeypatch):
        fake_home = str(tmp_path)
        # Windows' expanduser reads USERPROFILE, not HOME.
        monkeypatch.setenv("HOME", fake_home)
        monkeypatch.setenv("USERPROFILE", fake_home)
        monkeypatch.setattr(
            backup, "DEFAULT_ROOT", os.path.expanduser("~/temp/x5ded-backups")
        )
        wanted = os.path.join(fake_home, "temp", "x5ded-backups")
        assert os.path.normcase(wanted) == os.path.normcase(backup.DEFAULT_ROOT)
        directory = backup.new_backup_dir()
        assert directory.startswith(backup.DEFAULT_ROOT)
        assert os.path.isdir(directory)
