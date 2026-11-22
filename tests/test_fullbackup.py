from __future__ import annotations

import os

import pytest

from x5 import dumps, sysex
from x5 import fullbackup as fb


class FakeDevice:
    def __init__(self):
        self.calls = 0
        self._a = [bytes(dumps.PROGRAM_RECORD)] * 100
        self._c = [bytes(dumps.COMBINATION_RECORD)] * 100

    def read_bank_dump(self, bank_id, *, timeout=None):
        self.calls += 1
        if bank_id == "A":
            return dumps.BulkDump(
                function=0x4C,
                bank_id="A",
                leading=0,
                record_size=dumps.PROGRAM_RECORD,
                records=tuple(self._a),
            )
        if bank_id == "C":
            return dumps.BulkDump(
                function=0x4D,
                bank_id="C",
                leading=0,
                record_size=dumps.COMBINATION_RECORD,
                records=tuple(self._c),
            )
        raise LookupError(bank_id)

    def multi_setup(self, *, timeout=None):
        self.calls += 1
        parts = tuple(bytes(dumps.MULTI_RECORD) for _ in range(16))
        return dumps.MultiDump(parts=parts, tail=bytes(dumps.MULTI_TAIL))

    def multi_setup_data(self, *, timeout=None):
        self.calls += 1
        return bytes(35)

    def global_settings(self, *, timeout=None):
        self.calls += 1
        return bytes(33)


def test_backup_creates_file(tmp_path):
    dev = FakeDevice()
    path = str(tmp_path / "backup.syx")
    result = fb.backup_device(dev, path)
    assert os.path.exists(path)
    lib = sysex.read_library(path)
    assert len([b for b in lib.banks if b.kind == "program"]) == 1
    assert lib.banks[0].records.__len__() == 100
    # find c bank
    c_banks = [b for b in lib.banks if b.kind == "combination"]
    assert len(c_banks) == 1 and len(c_banks[0].records) == 100
    assert lib.multi_exp == bytes(208)
    assert lib.multi_setup == bytes(35)
    assert lib.global_payload == bytes(33)
    assert result.programs == 100
    assert result.combinations == 100
    assert result.multi == 1
    assert result.global_ == 1
    assert result.byte_count > 0


def test_refuse_overwrite_before_read(tmp_path):
    path = str(tmp_path / "backup.syx")
    with open(path, "wb") as f:
        f.write(b"x")
    dev = FakeDevice()
    before = dev.calls
    with pytest.raises((FileExistsError, ValueError)):
        fb.backup_device(dev, path)
    assert dev.calls == before == 0


def test_cancel_leaves_no_file(tmp_path):
    path = str(tmp_path / "backup.syx")
    dev = FakeDevice()

    def cancelled():
        return True

    with pytest.raises(fb.BackupCancelled):
        fb.backup_device(dev, path, cancelled=cancelled)
    assert not os.path.exists(path)


def test_read_failure_leaves_no_file(tmp_path):
    path = str(tmp_path / "backup.syx")

    class FailingDevice(FakeDevice):
        def read_bank_dump(self, bank_id, *, timeout=None):
            if bank_id == "C":
                raise RuntimeError("boom")
            return super().read_bank_dump(bank_id, timeout=timeout)

    dev = FailingDevice()
    with pytest.raises(RuntimeError):
        fb.backup_device(dev, path)
    assert not os.path.exists(path)


def test_multi_dump_body():
    parts = tuple(bytes([i] * dumps.MULTI_RECORD) for i in range(16))
    md = dumps.MultiDump(parts=parts, tail=bytes(range(16)))
    body = md.body
    assert len(body) == 208
    assert body[:12] == bytes([0] * 12)
    bad = dumps.MultiDump(parts=parts[:15], tail=bytes(range(16)))
    with pytest.raises(ValueError):
        _ = bad.body


def test_bridge_reads():
    from x5 import bridge as b
    from x5 import messages as m

    class IO:
        def __init__(self):
            self.channel = 0
            self.timeout = 0.01

        def request(self, outgoing, wanted, *, timeout=None):
            packet = m.parse(outgoing)
            if packet.function == m.Function.GLOBAL_DUMP_REQUEST:
                return m.Packet(
                    channel=0,
                    function=m.Function.GLOBAL_DUMP,
                    payload=bytes(33),
                )
            if packet.function == m.Function.MULTI_SETUP_DUMP_REQUEST:
                return m.Packet(
                    channel=0,
                    function=m.Function.MULTI_SETUP_DUMP,
                    payload=bytes(35),
                )
            raise AssertionError("unexpected")

    io = IO()
    bridge = b.X5Bridge.__new__(b.X5Bridge)
    bridge.channel = 0
    bridge.timeout = 0.01
    bridge.request = io.request  # type: ignore
    assert len(bridge.global_settings()) == 33
    assert len(bridge.multi_setup_data()) == 35
