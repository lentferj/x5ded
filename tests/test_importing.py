from __future__ import annotations

import pytest

from x5 import dumps, importing, sysex


def _prog(name, slot=None):
    rec = name.encode().ljust(10) + bytes(dumps.PROGRAM_RECORD - 10)
    return sysex.LibraryRecord(
        function=0x40, kind="program", slot=slot, record=rec, source="f"
    )


def test_plan_bank_full():
    bank = sysex.SourceBank(
        index=0, kind="program", label="b", records=(_prog("P0", 2), _prog("P1"))
    )
    plan = importing.plan_bank(bank)
    assert [s.target for s in plan.steps] == [2, 1]


def test_plan_bank_slotless_uses_order():
    bank = sysex.SourceBank(
        index=0, kind="program", label="b", records=(_prog("P0"), _prog("P1"))
    )
    plan = importing.plan_bank(bank)
    assert [s.target for s in plan.steps] == [0, 1]


def test_plan_selected_order_duplicates():
    bank = sysex.SourceBank(
        index=0,
        kind="program",
        label="b",
        records=(_prog("P0"), _prog("P1"), _prog("P2")),
    )
    plan = importing.plan_selected(bank, [(2, 5), (0, 3)])
    assert [(s.target, dumps.program_name(s.record).strip()) for s in plan.steps] == [
        (5, "P2"),
        (3, "P0"),
    ]
    with pytest.raises(ValueError):
        importing.plan_selected(bank, [(0, 1), (1, 1)])


def test_plan_append_trailing_free():
    dest = [
        (b"Used" if i == 5 else b"Init Voice").ljust(10)
        + bytes(dumps.PROGRAM_RECORD - 10)
        for i in range(100)
    ]
    lib = sysex.Library(
        banks=(
            sysex.SourceBank(
                index=0, kind="program", label="src", records=(_prog("S0"), _prog("S1"))
            ),
        ),
        global_payload=None,
        multi_setup=None,
        multi_exp=None,
        foreign=0,
        skipped=0,
    )
    plan = importing.plan_append(lib, {"A": dest})
    assert [s.target for s in plan.steps] == [6, 7]


def test_plan_append_cut():
    dest = [
        (b"Used" if i <= 97 else b"Init Voice").ljust(10)
        + bytes(dumps.PROGRAM_RECORD - 10)
        for i in range(100)
    ]
    recs = tuple(_prog(f"S{i}") for i in range(100))
    lib = sysex.Library(
        banks=(sysex.SourceBank(index=0, kind="program", label="src", records=recs),),
        global_payload=None,
        multi_setup=None,
        multi_exp=None,
        foreign=0,
        skipped=0,
    )
    plan = importing.plan_append(lib, {"A": dest}, cut=True)
    assert len(plan.steps) == 2
    assert len(plan.skipped) == 98


def test_plan_append_no_free_raises():
    dest = [b"Used".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10) for i in range(100)]
    lib = sysex.Library(
        banks=(
            sysex.SourceBank(
                index=0, kind="program", label="src", records=(_prog("S0"),)
            ),
        ),
        global_payload=None,
        multi_setup=None,
        multi_exp=None,
        foreign=0,
        skipped=0,
    )
    with pytest.raises(ValueError):
        importing.plan_append(lib, {"A": dest})


def test_plan_restore():
    bank = sysex.SourceBank(
        index=0, kind="program", label="b", records=(_prog("P0", 3), _prog("P1", 1))
    )
    lib = sysex.Library(
        banks=(bank,),
        global_payload=None,
        multi_setup=None,
        multi_exp=None,
        foreign=0,
        skipped=0,
    )
    plan = importing.plan_restore(lib)
    assert [s.target for s in plan.steps] == [1, 3]


def test_g_never():
    with pytest.raises(ValueError):
        importing.destination_bank("combinationX")
