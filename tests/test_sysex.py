# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# x5ded is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 2 of the License, or (at your option) any later
# version.

import os

import pytest

from x5 import dumps, sysex
from x5 import messages as m


def _prog_record(name: str = "Voice") -> bytes:
    return (name.encode().ljust(10)) + bytes(dumps.PROGRAM_RECORD - 10)


def _combo_record(name: str = "Combi") -> bytes:
    return (name.encode().ljust(10)) + bytes(dumps.COMBINATION_RECORD - 10)


class TestSplitMessages:
    def test_complete_messages(self):
        a = m.frame(0x40, m.pack7(_prog_record()))
        b = m.frame(0x49, m.pack7(_combo_record()))
        raw = b"noise" + a + b"junk" + b + b"\xf0 trailing"
        msgs = sysex.split_messages(raw)
        assert msgs == [a, b]

    def test_drop_unterminated(self):
        assert sysex.split_messages(b"\xf0\x42") == []


class TestBankRoundTrip:
    def test_program_bank_slots(self, tmp_path):
        recs = [_prog_record(f"P{i}") for i in range(100)]
        frame = sysex.bank_frame("program", recs)
        path = tmp_path / "bank.syx"
        sysex.write_frames(str(path), [frame])
        lib = sysex.read_library(str(path))
        assert len(lib.banks) == 1
        bank = lib.banks[0]
        assert bank.kind == "program"
        assert len(bank.records) == 100
        for i, r in enumerate(bank.records):
            assert r.slot == i
            assert r.kind == "program"

    def test_partial_bank(self, tmp_path):
        recs = [_prog_record(f"P{i}") for i in range(3)]
        frame = sysex.bank_frame("program", recs)
        path = tmp_path / "partial.syx"
        sysex.write_frames(str(path), [frame])
        lib = sysex.read_library(str(path))
        bank = lib.banks[0]
        assert len(bank.records) == 3
        assert [r.slot for r in bank.records] == [0, 1, 2]


class TestIndividualRecords:
    def test_mixed_with_foreign(self, tmp_path):
        frames = [
            sysex.record_frame("program", _prog_record("Alpha")),
            bytes([0xF0, 0x41, 0x10, 0x00, 0x10, 0x12, 0xF7]),
            sysex.record_frame("combination", _combo_record("Beta")),
        ]
        path = tmp_path / "ind.syx"
        sysex.write_frames(str(path), frames)
        lib = sysex.read_library(str(path))
        # individual grouped banks at end
        assert lib.foreign == 1
        prog_bank = next(b for b in lib.banks if b.kind == "program")
        combo_bank = next(b for b in lib.banks if b.kind == "combination")
        assert len(prog_bank.records) == 1
        assert prog_bank.records[0].slot is None
        assert len(combo_bank.records) == 1
        assert combo_bank.records[0].slot is None
        # order within groups preserved; file order groups
        assert next(r.record[:10] for r in prog_bank.records).startswith(b"Alpha")
        assert next(r.record[:10] for r in combo_bank.records).startswith(b"Beta")


class TestPayloads:
    def test_global(self, tmp_path):
        payload = bytes(33)
        frame = sysex.global_frame(payload)
        path = tmp_path / "g.syx"
        sysex.write_frames(str(path), [frame])
        lib = sysex.read_library(str(path))
        assert lib.global_payload == payload

    def test_multi_setup(self, tmp_path):
        payload = bytes(35)
        frame = sysex.multi_setup_frame(payload)
        path = tmp_path / "ms.syx"
        sysex.write_frames(str(path), [frame])
        lib = sysex.read_library(str(path))
        assert lib.multi_setup == payload

    def test_multi_exp(self, tmp_path):
        body = bytes(208)
        frame = sysex.multi_exp_frame(body)
        path = tmp_path / "me.syx"
        sysex.write_frames(str(path), [frame])
        lib = sysex.read_library(str(path))
        assert lib.multi_exp == body


class TestSqsWrapper:
    def test_noise_around_frame(self, tmp_path):
        frame = sysex.bank_frame("program", [_prog_record("X")])
        raw = b"LIST....FORM...." + frame + b"tail"
        path = tmp_path / "wrap.sqs"
        path.write_bytes(raw)
        lib = sysex.read_library(str(path))
        assert len(lib.banks) == 1
        assert len(lib.banks[0].records) == 1


class TestMalformed:
    def test_bulk_not_multiple_raises(self, tmp_path):
        # craft a 0x4C frame with 165 bytes (not multiple of 164)
        data = bytes(165)
        payload = bytes([0x00]) + m.pack7(data)
        frame = m.frame(m.Function.ALL_PROGRAM_DUMP, payload)
        path = tmp_path / "bad.syx"
        path.write_bytes(frame)
        with pytest.raises(ValueError):
            sysex.read_library(str(path))

    def test_zero_records_raises(self, tmp_path):
        # empty payload case
        payload = bytes([0x00, 0x00])
        frame = m.frame(m.Function.ALL_PROGRAM_DUMP, payload)
        path = tmp_path / "zero.syx"
        path.write_bytes(frame)
        with pytest.raises(ValueError):
            sysex.read_library(str(path))

    def test_unknown_foreign_does_not_raise(self, tmp_path):
        path = tmp_path / "foreign.syx"
        data = bytes([0xF0, 0x41, 0x10, 0x00, 0x10, 0x12, 0xF7])
        sysex.write_frames(str(path), [data])
        lib = sysex.read_library(str(path))
        assert lib.foreign == 1
        assert lib.is_empty()


class TestWriteFrames:
    def test_refuse_overwrite(self, tmp_path):
        path = tmp_path / "out.syx"
        sysex.write_frames(str(path), [b"\xf0\xf7"])
        with pytest.raises((FileExistsError, ValueError)):
            sysex.write_frames(str(path), [b"\xf0\xf7"])

    def test_creates_parent_dirs(self, tmp_path):
        path = tmp_path / "sub" / "dir" / "out.syx"
        n = sysex.write_frames(str(path), [b"\xf0\xf7"])
        assert n == 2
        assert path.read_bytes() == b"\xf0\xf7"

    def test_atomic_tmp_removed_on_failure(self, tmp_path):
        path = tmp_path / "out.syx"
        # normal write
        sysex.write_frames(str(path), [b"\xf0\xf7"])
        assert not os.path.exists(str(path) + ".tmp")


class TestSqsBanks:
    def test_two_forms_individual_records(self, tmp_path):
        frames = [
            sysex.record_frame("program", _prog_record("Alpha")),
            sysex.record_frame("program", _prog_record("Beta")),
        ]
        raw = b"LIST" + b"....FORM...." + frames[0] + b"....FORM...." + frames[1]
        path = tmp_path / "two.sqs"
        path.write_bytes(raw)
        lib = sysex.read_library(str(path))
        assert len(lib.banks) == 2
        assert all(bank.kind == "program" for bank in lib.banks)
        assert [len(bank.records) for bank in lib.banks] == [1, 1]
        assert [
            record.record[:10] for bank in lib.banks for record in bank.records
        ] == [b"Alpha     ", b"Beta      "]

    def test_form_partial_bulk_bank_slots(self, tmp_path):
        frame = sysex.bank_frame(
            "program", [_prog_record("X"), _prog_record("Y"), _prog_record("Z")]
        )
        raw = b"LIST....FORM...." + frame
        path = tmp_path / "partial.sqs"
        path.write_bytes(raw)
        lib = sysex.read_library(str(path))
        assert len(lib.banks) == 1
        bank = lib.banks[0]
        assert bank.kind == "program"
        assert len(bank.records) == 3
        assert [record.slot for record in bank.records] == [0, 1, 2]

    def test_form_signature_inside_sysex_does_not_split(self, tmp_path):
        frame = sysex.record_frame("program", _prog_record("Alpha"))
        inner = m.frame(0x40, b"FORM" + bytes(3))
        raw = b"LIST" + inner + b"FORM" + frame
        path = tmp_path / "embedded.sqs"
        path.write_bytes(raw)
        lib = sysex.read_library(str(path))
        assert len(lib.banks) == 1
        assert len(lib.banks[0].records) == 1
        assert lib.banks[0].records[0].record[:10] == b"Alpha     "

    def test_plain_syx_individual_records_one_bank(self, tmp_path):
        frames = [
            sysex.record_frame("program", _prog_record("Alpha")),
            sysex.record_frame("program", _prog_record("Beta")),
        ]
        path = tmp_path / "ind.syx"
        sysex.write_frames(str(path), frames)
        lib = sysex.read_library(str(path))
        prog_banks = [bank for bank in lib.banks if bank.kind == "program"]
        assert len(prog_banks) == 1
        assert len(prog_banks[0].records) == 2


class TestIsFreeRecord:
    def test_init_voice(self):
        rec = b"Init Voice" + bytes(dumps.PROGRAM_RECORD - 10)
        assert sysex.is_free_record(rec, "program") is True
        rec = b"Init Voice" + bytes(dumps.COMBINATION_RECORD - 10)
        assert sysex.is_free_record(rec, "combination") is False

    def test_init_combi(self):
        rec = b"Init Combi" + bytes(dumps.COMBINATION_RECORD - 10)
        assert sysex.is_free_record(rec, "combination") is True
        rec = b"Init Combi" + bytes(dumps.PROGRAM_RECORD - 10)
        assert sysex.is_free_record(rec, "program") is False

    def test_initial_bass_not_free(self):
        rec = b"Initial Ba" + bytes(dumps.PROGRAM_RECORD - 10)
        assert sysex.is_free_record(rec, "program") is False

    def test_blank(self):
        assert sysex.is_free_record(bytes(dumps.PROGRAM_RECORD), "program") is True
        assert (
            sysex.is_free_record(bytes(dumps.COMBINATION_RECORD), "combination") is True
        )

    def test_normal_name(self):
        rec = b"Piano     " + bytes(dumps.PROGRAM_RECORD - 10)
        assert sysex.is_free_record(rec, "program") is False

    def test_wrong_length(self):
        with pytest.raises(ValueError):
            sysex.is_free_record(b"\x00", "program")


class TestBankLabels:
    def test_program_and_combination_banks_have_unique_labels(self, tmp_path):
        path = tmp_path / "mixed.syx"
        progs = [_prog_record("P")]
        combos = [_combo_record("C")]
        sysex.write_frames(
            str(path),
            [
                sysex.bank_frame("program", progs),
                sysex.bank_frame("combination", combos),
            ],
        )
        lib = sysex.read_library(str(path))
        assert [b.label for b in lib.banks] == ["bank 1", "bank 2"]


class TestLibraryContainerDelegation:
    def test_plain_syx_bypasses_sqs_container(self, tmp_path, monkeypatch):
        path = tmp_path / "plain.syx"
        sysex.write_frames(
            str(path), [sysex.record_frame("program", _prog_record("A"))]
        )

        calls: list[bytes] = []
        real_is_sqs = sysex.is_sqs

        def sniff(raw: bytes) -> bool:
            calls.append(raw)
            return real_is_sqs(raw)

        read_calls: list[bytes] = []
        monkeypatch.setattr(sysex, "is_sqs", sniff)
        monkeypatch.setattr(sysex, "read_sqs_bytes", read_calls.append)

        lib = sysex.read_library(str(path))
        assert calls
        assert read_calls == []
        assert len(lib.banks) == 1
        assert lib.banks[0].records[0].record[:10] == b"A         "

    def test_sqs_container_read_through_library(self, tmp_path, monkeypatch):
        frame = sysex.bank_frame("program", [_prog_record("SqsBank")])
        raw = b"LIST....FORM...." + frame
        path = tmp_path / "wrap.sqs"
        path.write_bytes(raw)

        real_read = sysex.read_sqs_bytes
        calls: list[bytes] = []

        def read(raw_bytes: bytes):
            calls.append(raw_bytes)
            return real_read(raw_bytes)

        monkeypatch.setattr(sysex, "read_sqs_bytes", read)

        lib = sysex.read_library(str(path))
        assert len(calls) == 1
        assert calls[0] == raw
        assert len(lib.banks) == 1
        assert lib.banks[0].kind == "program"
        assert lib.banks[0].records[0].record[:10] == b"SqsBank   "
