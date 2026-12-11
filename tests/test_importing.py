from __future__ import annotations

import pytest

from x5 import combination_change, dumps, importing, sysex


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


def _combo(name: str, programs: dict[int, int]) -> bytes:
    from x5 import combination_change

    rec = bytearray(dumps.COMBINATION_RECORD)
    rec[:10] = name.encode()[:10].ljust(10)
    for timbre in range(8):
        combination_change.set_value(rec, timbre, 200)
    for timbre, value in programs.items():
        combination_change.set_value(rec, timbre, value)
    return bytes(rec)


def test_combination_warnings_for_bank_a_targets():
    bank = sysex.SourceBank(
        index=0,
        kind="program",
        label="best-of",
        records=tuple(_prog(f"P{i}", i) for i in range(3)),
    )
    plan = importing.plan_bank(bank)
    combos = [
        _combo("Uses A00", {0: 0, 2: 2}),
        _combo("Uses G", {0: 100}),
        _combo("Uses A09", {0: 9}),
    ]
    warnings = importing.combination_warnings(plan, combos)
    assert len(warnings) == 2
    assert 'A00 is used by C00 "Uses A00" timbre 1' in warnings[0]
    assert 'A02 is used by C00 "Uses A00" timbre 3' in warnings[1]
    assert "A09" not in " ".join(warnings)


def test_combination_warnings_skip_blank_and_init():
    bank = sysex.SourceBank(
        index=0, kind="program", label="b", records=(_prog("P0", 0),)
    )
    plan = importing.plan_bank(bank)
    blank = bytearray(dumps.COMBINATION_RECORD)
    from x5 import combination_change

    combination_change.set_value(blank, 0, 0)
    init = bytearray(blank)
    init[:10] = b"Init Combi"
    warnings = importing.combination_warnings(plan, [bytes(blank), bytes(init)])
    assert warnings == ()


def test_with_combination_warnings_sets_plan_field():
    bank = sysex.SourceBank(
        index=0, kind="program", label="b", records=(_prog("P0", 0),)
    )
    plan = importing.plan_bank(bank)
    combo = _combo("Uses A00", {0: 0})
    warned = importing.with_combination_warnings(plan, [combo])
    assert warned.warnings
    assert "warning(s)" in warned.summary()
    assert not plan.warnings


def _combo_bank(name, programs):
    return sysex.SourceBank(
        index=1,
        kind="combination",
        label="combos",
        records=(
            sysex.LibraryRecord(
                function=0x4D,
                kind="combination",
                slot=0,
                record=_combo(name, programs),
                source="f",
            ),
        ),
    )


def _program_bank(records):
    return sysex.SourceBank(
        index=0,
        kind="program",
        label="programs",
        records=tuple(
            sysex.LibraryRecord(
                function=0x4C,
                kind="program",
                slot=i,
                record=rec,
                source="f",
            )
            for i, rec in enumerate(records)
        ),
    )


def test_combination_import_keeps_and_rewrites_programs():
    combos = _combo_bank("Uses A0/A2", {0: 0, 2: 2})
    programs = _program_bank(
        [_prog("P0", 0).record, _prog("P1", 1).record, _prog("P2", 2).record]
    )
    plan = importing.plan_combination_selection(
        combos,
        programs,
        [(0, 99)],
        import_programs=True,
        placement="keep",
    )
    assert [s.kind for s in plan.steps] == ["program", "program", "combination"]
    assert [s.target for s in plan.steps] == [0, 2, 99]
    record = plan.steps[-1].record
    assert combination_change.get_value(record, 0) == 0
    assert combination_change.get_value(record, 2) == 2


def test_combination_import_free_slots_and_rewrites_programs():
    combos = _combo_bank("Uses A0/A2", {0: 0, 2: 2})
    programs = _program_bank(
        [_prog("P0", 0).record, _prog("P1", 1).record, _prog("P2", 2).record]
    )
    dest = [b"Used".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10) for _ in range(5)]
    dest += [
        b"Init Voice".ljust(10) + bytes(dumps.PROGRAM_RECORD - 10) for _ in range(95)
    ]
    plan = importing.plan_combination_selection(
        combos,
        programs,
        [(0, 4)],
        dest,
        import_programs=True,
        placement="free",
    )
    assert [s.kind for s in plan.steps] == ["program", "program", "combination"]
    assert [s.target for s in plan.steps] == [5, 6, 4]
    record = plan.steps[-1].record
    assert combination_change.get_value(record, 0) == 5
    assert combination_change.get_value(record, 2) == 6


def test_combination_import_without_programs_leaves_record():
    combos = _combo_bank("Uses A0", {0: 0})
    plan = importing.plan_combination_selection(combos, None, [(0, 9)])
    assert len(plan.steps) == 1
    assert plan.steps[0].kind == "combination"
    assert combination_change.get_value(plan.steps[0].record, 0) == 0


def test_combination_import_missing_program_warns_and_does_not_remap():
    combos = _combo_bank("Uses A0/A2", {0: 0, 2: 2})
    programs = _program_bank([_prog("P0", 0).record])
    plan = importing.plan_combination_selection(
        combos, programs, [(0, 3)], import_programs=True, placement="keep"
    )
    assert len(plan.steps) == 2
    assert plan.warnings
    assert "A02" in plan.warnings[0]
    assert combination_change.get_value(plan.steps[-1].record, 2) == 2


def test_with_combination_warnings_preserves_missing_program_and_deduplicates():
    combos = _combo_bank("Uses A0/A2", {0: 0, 2: 2})
    # Source program bank lacks A02, so planning itself warns about it.
    programs = _program_bank([_prog("P0", 0).record])
    plan = importing.plan_combination_selection(
        combos, programs, [(0, 3)], import_programs=True, placement="keep"
    )
    missing = (
        "A02 is referenced by a selected Combination "
        "but is not in the source program bank"
    )
    assert plan.warnings == (missing,)

    # Destination C00 uses A00, another Bank A slot this plan writes.
    dest_combos = [_combo("Uses A00", {0: 0})]
    dest_warning = 'A00 is used by C00 "Uses A00" timbre 1'
    assert importing.combination_warnings(plan, dest_combos) == (dest_warning,)

    warned = importing.with_combination_warnings(plan, dest_combos)
    assert warned.warnings == (missing, dest_warning)

    # Re-running preparation must not double an identical warning.
    warned_again = importing.with_combination_warnings(warned, dest_combos)
    assert warned_again.warnings == (missing, dest_warning)
    assert warned_again.warnings.count(dest_warning) == 1
    assert warned_again.warnings.count(missing) == 1
