from __future__ import annotations

from x5 import dumps, importing, initbank, sysex
from x5 import messages as m


def _program(name: str, fill: int = 0) -> bytes:
    rec = bytearray([fill] * dumps.PROGRAM_RECORD)
    rec[:10] = name.encode()[:10].ljust(10)
    return bytes(rec)


def test_find_template_exact_names():
    records = [
        _program("Piano"),
        _program("Initial Bass"),
        _program("Init Voice", 3),
        _program("Init", 4),
    ]
    found = initbank.find_template(records)
    assert found is not None
    assert found[0] == 2
    assert found[1][10] == 3


def test_find_template_accepts_init():
    found = initbank.find_template([_program("Init", 7)])
    assert found is not None
    assert found[0] == 0
    assert found[1][10] == 7


def test_find_template_rejects_initial_prefix():
    assert initbank.find_template([_program("Initial Bass")]) is None


def test_init_record_changes_only_the_name():
    template = _program("Init Voice", 9)
    record = initbank.init_record(template)
    assert len(record) == dumps.PROGRAM_RECORD
    assert m.decode_name(record[:10]) == "Init Voice"
    assert record[10:] == template[10:]


def test_plan_init_covers_bank_a():
    plan = importing.plan_init(_program("Init Voice", 5))
    assert len(plan.steps) == 100
    assert [step.target for step in plan.steps] == list(range(100))
    assert {m.decode_name(step.record[:10]) for step in plan.steps} == {"Init Voice"}
    assert all(step.record[10] == 5 for step in plan.steps)


def test_combination_template_and_plan():
    template = bytearray(dumps.COMBINATION_RECORD)
    template[:10] = b"Init Combi"
    template[40] = 12
    found = initbank.find_template([bytes(template)], "combination")
    assert found is not None
    record = initbank.init_record(found[1], "combination")
    assert m.decode_name(record[:10]) == "Init Combi"
    assert record[40] == 12
    plan = importing.plan_init(found[1], kind="combination")
    assert len(plan.steps) == 100
    assert {step.kind for step in plan.steps} == {"combination"}
    assert {m.decode_name(step.record[:10]) for step in plan.steps} == {"Init Combi"}


def test_find_template_in_library(tmp_path):
    records = [_program("Piano"), _program("Init Voice", 8)]
    path = tmp_path / "init.syx"
    sysex.write_frames(str(path), [sysex.bank_frame("program", records)])
    library = sysex.read_library(str(path))
    found = initbank.find_template_in_library(library)
    assert found is not None
    assert found[0] == 1
    assert found[1][10] == 8
