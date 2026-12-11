from __future__ import annotations

import threading

from textual.widgets import DataTable, Static

from vinsynlib.ui.modals import ChoiceScreen
from x5 import backup, combination_change, dumps, sysex
from x5 import catalog as cat
from x5 import messages as m
from x5.bridge import WriteVerificationError
from x5.favorites import Favorites
from x5ded.app import PromptScreen, X5dedApp
from x5ded.transferui import (
    FilePickerScreen,
    ImportMappingScreen,
    InitBankScreen,
    TransferProgressScreen,
)
from x5ded.writeui import WriteConfirmScreen, describe_plan


async def _settle(pilot, times=30):
    for _ in range(times):
        await pilot.pause()


class TransferDevice:
    def __init__(self) -> None:
        self.channel = 0
        self.records = [bytes(dumps.PROGRAM_RECORD) for _ in range(100)]
        self.combo_records = [bytes(dumps.COMBINATION_RECORD) for _ in range(100)]
        self.writes = []
        self.combo_writes = []
        self.multi_exp_writes = []
        self.multi_setup_writes = []

    def read_bank_dump(self, bank_id, *, timeout=None):
        if bank_id == "A":
            return dumps.BulkDump(
                function=m.Function.ALL_PROGRAM_DUMP,
                bank_id="A",
                leading=0,
                record_size=dumps.PROGRAM_RECORD,
                records=tuple(self.records),
            )
        if bank_id == "C":
            return dumps.BulkDump(
                function=m.Function.ALL_COMBINATION_DUMP,
                bank_id="C",
                leading=0,
                record_size=dumps.COMBINATION_RECORD,
                records=tuple(self.combo_records),
            )
        raise LookupError(bank_id)

    def write_program_record(self, record, destination, *, timeout=None):
        self.writes.append((destination, bytes(record)))
        self.records[destination] = bytes(record)

    def write_combination_record(self, record, destination, *, timeout=None):
        self.combo_writes.append((destination, bytes(record)))
        self.combo_records[destination] = bytes(record)

    def multi_setup(self, *, timeout=None):
        parts = tuple(bytes(dumps.MULTI_RECORD) for _ in range(16))
        return dumps.MultiDump(parts=parts, tail=bytes(dumps.MULTI_TAIL))

    def multi_setup_data(self, *, timeout=None):
        return bytes(35)

    def global_settings(self, *, timeout=None):
        return bytes(33)

    def write_multi_exp(self, body, *, timeout=None):
        self.multi_exp_writes.append(bytes(body))

    def write_multi_setup(self, payload, *, timeout=None):
        self.multi_setup_writes.append(bytes(payload))
        raise AssertionError("write_multi_setup must not be called")


def _backup(monkeypatch, tmp_path):
    def fake_save(**kwargs):
        path = tmp_path / "backup.json"
        path.write_text("{}", encoding="utf-8")
        return str(path)

    monkeypatch.setattr(backup, "save", fake_save)


def _source_file(tmp_path, records=3) -> str:
    recs = [
        f"P{i}".encode().ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)
        for i in range(records)
    ]
    path = tmp_path / "source.syx"
    sysex.write_frames(str(path), [sysex.bank_frame("program", recs)])
    return str(path)


async def test_export_selected_slot(tmp_path):
    device = TransferDevice()
    app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
    path = tmp_path / "selected.syx"
    async with app.run_test() as pilot:
        await pilot.pause()
        app._current_bank = "A"
        app._fill("A")
        table = app.query_one("#slot-table", DataTable)
        table.focus()
        table.move_cursor(row=0)
        await pilot.pause()
        app.action_export()
        await _settle(pilot)
        app.screen.dismiss(0)
        await _settle(pilot)
        assert isinstance(app.screen, PromptScreen)
        app.screen.dismiss(str(path))
        await _settle(pilot, 40)
    assert path.exists()
    lib = sysex.read_library(str(path))
    assert len(lib.banks) == 1
    assert len(lib.banks[0].records) == 1


async def test_full_backup_from_tui(tmp_path):
    device = TransferDevice()
    app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
    path = tmp_path / "full.syx"
    async with app.run_test() as pilot:
        await pilot.pause()
        app.action_full_backup()
        await _settle(pilot)
        assert isinstance(app.screen, PromptScreen)
        app.screen.dismiss(str(path))
        await _settle(pilot, 50)
    lib = sysex.read_library(str(path))
    assert [len(b.records) for b in lib.banks] == [100, 100]
    assert lib.multi_exp == bytes(208)
    assert lib.multi_setup == bytes(35)
    assert lib.global_payload == bytes(33)


async def test_import_whole_bank_from_tui(tmp_path, monkeypatch):
    device = TransferDevice()
    device.records[0] = b"OldNameA0".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)
    combo = bytearray(dumps.COMBINATION_RECORD)
    combo[:10] = b"UsesA00\x20\x20\x20"
    for timbre in range(8):
        combination_change.set_value(combo, timbre, 200)
    combination_change.set_value(combo, 0, 0)
    device.combo_records[0] = bytes(combo)
    _backup(monkeypatch, tmp_path)
    path = _source_file(tmp_path)
    app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.action_import_library()
        await _settle(pilot)
        assert isinstance(app.screen, FilePickerScreen)
        app.screen.dismiss(path)
        await _settle(pilot)
        app.screen.dismiss(0)
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        body = describe_plan(app.screen.plan)
        assert "A00" in body
        assert "OldNameA0" in body
        assert "Combination dependency warning" in body
        assert 'A00 is used by C00 "UsesA00"' in body
        assert "3 overwrite(s)" not in body or "A00" in body
        app.screen.dismiss(True)
        await _settle(pilot, 50)
    assert [target for target, _record in device.writes] == [0, 1, 2]


async def test_import_requires_write_gate(tmp_path, monkeypatch):
    device = TransferDevice()
    _backup(monkeypatch, tmp_path)
    _source_file(tmp_path)
    app = X5dedApp(device, catalog=cat.empty(), allow_write=False)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.action_import_library()
        await _settle(pilot)
        assert not isinstance(app.screen, FilePickerScreen)
    assert device.writes == []


async def test_restore_full_from_tui(tmp_path, monkeypatch):
    device = TransferDevice()
    _backup(monkeypatch, tmp_path)
    path = tmp_path / "restore.syx"
    prog = b"RestoredP".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)
    comb = b"RestoredC".ljust(10) + bytes(dumps.COMBINATION_RECORD - 10)
    sysex.write_frames(
        str(path),
        [
            sysex.bank_frame("program", [prog]),
            sysex.bank_frame("combination", [comb]),
            sysex.multi_exp_frame(bytes(208)),
            sysex.multi_setup_frame(bytes(35)),
        ],
    )
    app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.action_restore_full()
        await _settle(pilot)
        assert isinstance(app.screen, FilePickerScreen)
        app.screen.dismiss(str(path))
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 60)
    assert device.writes[0][0] == 0
    assert device.combo_writes[0][0] == 0
    assert device.multi_exp_writes == [bytes(208)]
    assert device.multi_setup_writes == []


async def test_import_selected_program_from_tui(tmp_path, monkeypatch):
    device = TransferDevice()
    _backup(monkeypatch, tmp_path)
    path = _source_file(tmp_path)
    app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.action_import_library()
        await _settle(pilot)
        app.screen.dismiss(path)
        await _settle(pilot)
        app.screen.dismiss(1)  # selected program
        await _settle(pilot, 40)
        assert isinstance(app.screen, ImportMappingScreen)
        app.screen.assign(0, 3)
        app.screen.assign(2, 7)
        app.screen.action_import_plan()
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 40)
    assert [target for target, _record in device.writes] == [3, 7]


async def test_import_append_from_tui(tmp_path, monkeypatch):
    device = TransferDevice()
    _backup(monkeypatch, tmp_path)
    path = _source_file(tmp_path, records=2)
    app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.action_import_library()
        await _settle(pilot)
        app.screen.dismiss(path)
        await _settle(pilot)
        app.screen.dismiss(2)  # append free slots
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 40)
    assert [target for target, _record in device.writes] == [0, 1]


class FailingImportDevice(TransferDevice):
    def write_program_record(self, record, destination, *, timeout=None):
        if destination >= 1:
            raise RuntimeError("boom on second")
        super().write_program_record(record, destination, timeout=timeout)


async def test_import_partial_failure_records_undo(tmp_path, monkeypatch):
    """The failed slot is undoable, not only the slots that succeeded.

    A failure before the unit stores anything leaves the slot holding its
    original bytes; a failure after storing (e.g. read-back verification
    refused) may leave it holding the new bytes. Restoring the original
    is safe either way, so the attempted slot is recorded, not only
    successful writes.
    """
    device = FailingImportDevice()
    _backup(monkeypatch, tmp_path)
    path = _source_file(tmp_path, records=2)
    app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.action_import_library()
        await _settle(pilot)
        assert isinstance(app.screen, FilePickerScreen)
        app.screen.dismiss(path)
        await _settle(pilot)
        app.screen.dismiss(0)  # whole bank
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 50)
        status = str(app.query_one("#status", Static).content)
    assert [target for target, _record in device.writes] == [0]
    assert len(app._undo_log) == 2
    record = next(iter(app._undo_log))
    assert record.payload[0] == "program"
    assert record.payload[1] == 0
    failed_slot = list(app._undo_log)[1]
    assert failed_slot.payload[0] == "program"
    assert failed_slot.payload[1] == 1
    assert failed_slot.payload[2] == bytes(dumps.PROGRAM_RECORD)
    assert "import failed" in status
    assert "boom" in status
    assert "backup" in status.lower()


async def test_init_bank_from_tui_uses_bank_template(tmp_path, monkeypatch):
    device = TransferDevice()
    device.records[0] = b"Init Voice" + bytes(dumps.PROGRAM_RECORD - 10)
    _backup(monkeypatch, tmp_path)
    combo = bytearray(dumps.COMBINATION_RECORD)
    combo[:10] = b"UsesA00   "
    for timbre in range(8):
        combination_change.set_value(combo, timbre, 200)
    combination_change.set_value(combo, 0, 0)
    device.combo_records[0] = bytes(combo)
    app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.action_init_bank()
        await _settle(pilot)
        assert isinstance(app.screen, InitBankScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        body = describe_plan(app.screen.plan)
        assert "Combination dependency warning" in body
        app.screen.dismiss(True)
        await _settle(pilot, 80)
    assert len(device.writes) == 100
    assert all(record[:10].rstrip() == b"Init Voice" for _pc, record in device.writes)
    assert len(app._undo_log) == 100


async def test_init_bank_from_tui_falls_back_to_file(tmp_path, monkeypatch):
    device = TransferDevice()
    _backup(monkeypatch, tmp_path)
    source = tmp_path / "init-source.syx"
    sysex.write_frames(
        str(source),
        [
            sysex.bank_frame(
                "program",
                [b"Init Voice" + bytes(dumps.PROGRAM_RECORD - 10)],
            )
        ],
    )
    app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.action_init_bank()
        await _settle(pilot)
        assert isinstance(app.screen, InitBankScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 40)
        assert isinstance(app.screen, FilePickerScreen)
        app.screen.dismiss(str(source))
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 80)
    assert len(device.writes) == 100
    assert all(record[:10].rstrip() == b"Init Voice" for _pc, record in device.writes)


async def test_init_bank_binding_n_opens_flow(tmp_path, monkeypatch):
    device = TransferDevice()
    device.records[0] = b"Init Voice" + bytes(dumps.PROGRAM_RECORD - 10)
    _backup(monkeypatch, tmp_path)
    app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("N")
        await _settle(pilot)
        assert isinstance(app.screen, InitBankScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)


async def test_init_bank_gate_is_visible_and_usable():
    device = TransferDevice()
    app = X5dedApp(device, catalog=cat.empty(), allow_write=False)
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("N")
        await _settle(pilot)
        assert isinstance(app.screen, InitBankScreen)
        await pilot.press("ctrl+s")
        await _settle(pilot)
        assert isinstance(app.screen, InitBankScreen)
        status = str(app.screen.query_one("#init-status", Static).content)
        assert "locked" in status.lower()
        await pilot.press("w")
        await _settle(pilot)
        gate = str(app.screen.query_one("#init-gate", Static).content)
        assert "ARMED" in gate


async def test_init_combination_bank_from_tui(tmp_path, monkeypatch):
    device = TransferDevice()
    combo = bytearray(dumps.COMBINATION_RECORD)
    combo[:10] = b"Init Combi"
    combo[40] = 12
    device.combo_records[0] = bytes(combo)
    _backup(monkeypatch, tmp_path)
    store = Favorites(str(tmp_path / "fav.db"))
    store.add("C", 2, name="Old C02")
    app = X5dedApp(device, catalog=cat.empty(), favorites=store, allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        app._current_bank = "C"
        await pilot.press("N")
        await _settle(pilot)
        assert isinstance(app.screen, InitBankScreen)
        title = str(app.screen.query_one(".title", Static).content)
        assert "Combination" in title
        app.screen.dismiss(True)
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 80)
    assert len(device.combo_writes) == 100
    assert all(
        record[:10].rstrip() == b"Init Combi" for _pc, record in device.combo_writes
    )
    assert all(record[40] == 12 for _pc, record in device.combo_writes)
    assert device.writes == []
    assert 2 not in store.keys_for_bank("C")


async def test_selected_combination_import_updates_name_without_r(
    tmp_path, monkeypatch
):
    device = TransferDevice()
    _backup(monkeypatch, tmp_path)
    combo = bytearray(dumps.COMBINATION_RECORD)
    combo[:10] = b"ImportedC".ljust(10)
    combo[40] = 12
    source = tmp_path / "combo.syx"
    sysex.write_frames(str(source), [sysex.bank_frame("combination", [bytes(combo)])])
    store = Favorites(str(tmp_path / "fav.db"))
    store.add("C", 99, name="Old C99")
    app = X5dedApp(device, catalog=cat.empty(), favorites=store, allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.action_import_library()
        await _settle(pilot)
        app.screen.dismiss(str(source))
        await _settle(pilot)
        app.screen.dismiss(1)  # selected program
        await _settle(pilot, 40)
        assert isinstance(app.screen, ImportMappingScreen)
        app.screen.assign(0, 99)
        app.screen.action_import_plan()
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 40)
        assert app.catalog.display_name("C", 99) == "ImportedC"
        assert 99 not in store.keys_for_bank("C")


async def test_init_bank_shows_progress_screen(tmp_path, monkeypatch):
    class SlowDevice(TransferDevice):
        def __init__(self):
            super().__init__()
            self.started = threading.Event()
            self.release = threading.Event()

        def write_program_record(self, record, destination, *, timeout=None):
            self.started.set()
            self.release.wait(5)
            return super().write_program_record(record, destination, timeout=timeout)

    device = SlowDevice()
    device.records[0] = b"Init Voice" + bytes(dumps.PROGRAM_RECORD - 10)
    _backup(monkeypatch, tmp_path)
    app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.action_init_bank()
        await _settle(pilot)
        app.screen.dismiss(True)
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        for _ in range(50):
            await pilot.pause()
            if device.started.is_set():
                break
        assert device.started.is_set()
        assert isinstance(app.screen, TransferProgressScreen)
        device.release.set()
        await _settle(pilot, 80)
    assert len(device.writes) == 100


async def test_init_failed_slot_recorded_for_undo_when_store_then_verify_fails(
    tmp_path, monkeypatch
):
    """A slot whose write landed but read-back verification refused is undoable.

    The unit may hold the new bytes or its original ones; restoring the
    original recorded before the write is safe either way, so the failed
    slot is on the undo log with its original bytes and undo would
    restore it.
    """
    fail_slot = 1

    class StoreThenVerifyFailDevice(TransferDevice):
        """Store the record, then raise WriteVerificationError, once."""

        def __init__(self) -> None:
            super().__init__()
            self.fail_verification = True

        def write_program_record(self, record, destination, *, timeout=None):
            super().write_program_record(record, destination, timeout=timeout)
            if destination == fail_slot and self.fail_verification:
                self.fail_verification = False
                raise WriteVerificationError("read-back mismatch")

    device = StoreThenVerifyFailDevice()
    device.records[0] = b"Init Voice" + bytes(dumps.PROGRAM_RECORD - 10)
    original_failed = bytes(device.records[fail_slot])
    _backup(monkeypatch, tmp_path)
    app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        app._current_bank = "A"
        app.action_init_bank()
        await _settle(pilot)
        assert isinstance(app.screen, InitBankScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 80)
        status = str(app.query_one("#status", Static).content)
        assert "init failed at step" in status
        assert f"init failed at step {fail_slot + 1}" in status

        records = list(app._undo_log)
        failed = [
            record
            for record in records
            if record.payload[0] == "program" and record.payload[1] == fail_slot
        ]
        assert len(failed) == 1
        assert failed[0].payload[2] == original_failed
        # The slot holds the new bytes; undoing it would restore.
        assert device.records[fail_slot] != original_failed
        await pilot.press("z")  # undo
        await _settle(pilot, 50)

    assert device.records[fail_slot] == original_failed


async def test_combination_import_can_move_referenced_programs(tmp_path, monkeypatch):
    device = TransferDevice()
    _backup(monkeypatch, tmp_path)
    programs = [
        b"SourceA0".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10),
        b"SourceA1".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10),
        b"SourceA2".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10),
    ]
    combo = bytearray(dumps.COMBINATION_RECORD)
    combo[:10] = b"UsesA0A2".ljust(10)
    for timbre in range(8):
        combination_change.set_value(combo, timbre, 200)
    combination_change.set_value(combo, 0, 0)
    combination_change.set_value(combo, 2, 2)
    source = tmp_path / "with-programs.syx"
    sysex.write_frames(
        str(source),
        [
            sysex.bank_frame("program", programs),
            sysex.bank_frame("combination", [bytes(combo)]),
        ],
    )
    app = X5dedApp(device, catalog=cat.empty(), allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.action_import_library()
        await _settle(pilot)
        app.screen.dismiss(str(source))
        await _settle(pilot)
        app.screen.dismiss(1)  # selected program
        await _settle(pilot)
        app.screen.dismiss(1)  # combination source bank
        await _settle(pilot, 40)
        assert isinstance(app.screen, ImportMappingScreen)
        app.screen.assign(0, 99)
        app.screen.action_import_plan()
        await _settle(pilot)
        assert isinstance(app.screen, ChoiceScreen)
        app.screen.dismiss(0)  # import referenced programs
        await _settle(pilot)
        assert isinstance(app.screen, ChoiceScreen)
        app.screen.dismiss(1)  # move to free slots
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 50)
    assert [target for target, _record in device.writes] == [0, 1]
    assert device.writes[0][1][:10].rstrip() == b"SourceA0"
    assert device.writes[1][1][:10].rstrip() == b"SourceA2"
    written_combo = dict(device.combo_writes)[99]
    assert combination_change.get_value(written_combo, 0) == 0
    assert combination_change.get_value(written_combo, 2) == 1


async def test_import_blank_name_clears_stale_live_name(tmp_path, monkeypatch):
    device = TransferDevice()
    _backup(monkeypatch, tmp_path)
    path = tmp_path / "blank.syx"
    blank = b" " * 10 + bytes(dumps.PROGRAM_RECORD - 10)
    sysex.write_frames(str(path), [sysex.bank_frame("program", [blank])])
    catalog = cat.empty()
    catalog.set_live_name("A", 0, "PreviousProgram")
    app = X5dedApp(device, catalog=catalog, allow_write=True)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.action_import_library()
        await _settle(pilot)
        assert isinstance(app.screen, FilePickerScreen)
        app.screen.dismiss(str(path))
        await _settle(pilot)
        app.screen.dismiss(0)  # whole bank
        await _settle(pilot, 40)
        assert isinstance(app.screen, WriteConfirmScreen)
        app.screen.dismiss(True)
        await _settle(pilot, 50)
    assert [target for target, _record in device.writes] == [0]
    assert app.catalog.display_name("A", 0) == ""


def test_apply_plan_names_stores_blank_name():
    from types import SimpleNamespace

    from x5 import importing

    catalog = cat.empty()
    catalog.set_live_name("A", 0, "PreviousProgram")
    saved = []
    fake = SimpleNamespace(catalog=catalog, _save_live=lambda: saved.append(True))
    blank = b" " * 10 + bytes(dumps.PROGRAM_RECORD - 10)
    plan = importing.ImportPlan(
        steps=(
            importing.Step(kind="program", target=0, record=blank, source_label="t"),
        )
    )
    X5dedApp._apply_plan_names(fake, plan)
    assert catalog.display_name("A", 0) == ""
    assert saved == [True]


def test_apply_plan_names_only_limits_steps():
    from types import SimpleNamespace

    from x5 import importing

    catalog = cat.empty()
    catalog.set_live_name("A", 0, "KeepMe")
    catalog.set_live_name("A", 1, "KeepMeToo")
    fake = SimpleNamespace(catalog=catalog, _save_live=lambda: None)
    blank = b" " * 10 + bytes(dumps.PROGRAM_RECORD - 10)
    named = b"NewName   " + bytes(dumps.PROGRAM_RECORD - 10)
    plan = importing.ImportPlan(
        steps=(
            importing.Step(kind="program", target=0, record=blank, source_label="t0"),
            importing.Step(kind="program", target=1, record=named, source_label="t1"),
        )
    )
    X5dedApp._apply_plan_names(fake, plan, only={("program", 0)})
    assert catalog.display_name("A", 0) == ""
    assert catalog.display_name("A", 1) == "KeepMeToo"
