# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# x5ded is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 2 of the License, or (at your option) any later
# version.

"""Import plans for X5 SysEx libraries.

Pure planning: no device or file I/O. Plans describe which source records go to
which destination slots; the caller performs reads, backups and writes.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from x5 import combination_change, initbank, sysex
from x5 import messages as m

__all__ = [
    "CombinationUse",
    "ImportPlan",
    "Step",
    "combination_program_slots",
    "combination_warnings",
    "destination_bank",
    "plan_append",
    "plan_bank",
    "plan_combination_selection",
    "plan_init",
    "plan_restore",
    "plan_selected",
    "with_combination_warnings",
]


@dataclass(frozen=True)
class Step:
    kind: str  # "program" | "combination"
    target: int  # 0..99
    record: bytes
    source_label: str
    old_name: str | None = None


@dataclass
class ImportPlan:
    steps: tuple[Step, ...]
    skipped: tuple[str, ...] = ()
    overwrites: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    def summary(self) -> str:
        parts = [f"{len(self.steps)} step(s)"]
        if self.skipped:
            parts.append(f"{len(self.skipped)} skipped")
        if self.overwrites:
            parts.append(f"{len(self.overwrites)} overwrite(s)")
        if self.warnings:
            parts.append(f"{len(self.warnings)} warning(s)")
        return ", ".join(parts)


@dataclass(frozen=True)
class CombinationUse:
    """One Timbre in a Combination that points at a Bank A program."""

    combination_slot: int
    combination_name: str
    timbre: int
    program_slot: int

    @property
    def short(self) -> str:
        name = self.combination_name.strip() or "?"
        return f'C{self.combination_slot:02d} "{name}" timbre {self.timbre}'


def _program_uses(records: Sequence[bytes]) -> dict[int, list[CombinationUse]]:
    uses: dict[int, list[CombinationUse]] = {}
    for slot, record in enumerate(records):
        try:
            raw = bytes(record)
            if sysex.is_free_record(raw, "combination"):
                continue
            name = m.decode_name(raw[: m.NAME_LEN]).strip()
            for timbre in range(8):
                value = combination_change.get_value(raw, timbre)
                if value is None or combination_change.program_bank(value) != "A":
                    continue
                program_slot = combination_change.program_number(value)
                uses.setdefault(program_slot, []).append(
                    CombinationUse(
                        combination_slot=slot,
                        combination_name=name,
                        timbre=timbre + 1,
                        program_slot=program_slot,
                    )
                )
        except (IndexError, ValueError):
            continue
    return uses


def combination_warnings(
    plan: ImportPlan, combination_records: Sequence[bytes]
) -> tuple[str, ...]:
    """Warn about Combination timbres that use Bank A slots this plan writes.

    Blank and ``Init Combi`` placeholders are ignored; they are not user
    Combinations. G programs are ignored because the import only writes Bank A.
    """
    targets = sorted({step.target for step in plan.steps if step.kind == "program"})
    if not targets:
        return ()
    uses = _program_uses(combination_records)
    warnings: list[str] = []
    for target in targets:
        hit = uses.get(target)
        if not hit:
            continue
        shown = ", ".join(use.short for use in hit[:3])
        if len(hit) > 3:
            shown += f", and {len(hit) - 3} more"
        warnings.append(f"A{target:02d} is used by {shown}")
    return tuple(warnings)


def with_combination_warnings(
    plan: ImportPlan, combination_records: Sequence[bytes]
) -> ImportPlan:
    """Return ``plan`` with Bank A -> Combination dependency warnings merged in.

    Merged, not replaced, because a plan may already carry warnings from
    its own planning -- e.g. ``plan_combination_selection`` reports a
    Bank A slot a selected Combination references but the source bank
    lacked. Replacing ``plan.warnings`` here would silently drop that
    before the confirmation screen (and the write) ever sees it, leaving
    only the destination-dependency warning. Exact duplicates are
    removed preserving first-seen order, so re-running preparation is
    idempotent.
    """
    merged = tuple(
        dict.fromkeys(
            (*plan.warnings, *combination_warnings(plan, combination_records))
        )
    )
    return replace(plan, warnings=merged)


def destination_bank(kind: str) -> str:
    if kind == "program":
        return "A"
    if kind == "combination":
        return "C"
    raise ValueError(f"unknown kind {kind!r}")


def _validate_target(target: int) -> None:
    if isinstance(target, bool) or not isinstance(target, int):
        raise ValueError(f"target must be an integer, got {target!r}")
    if not 0 <= target <= 99:
        raise ValueError(f"target {target} out of range 0-99")


def _validate_kind(kind: str) -> None:
    if kind not in ("program", "combination"):
        raise ValueError(f"unknown kind {kind!r}")


def plan_bank(bank: sysex.SourceBank) -> ImportPlan:
    _validate_kind(bank.kind)
    targets: list[int] = []
    steps: list[Step] = []
    seen: set[int] = set()
    if not bank.records:
        raise ValueError("source bank contains no records")
    if len(bank.records) > 100:
        raise ValueError("source bank contains more than 100 records")
    for ordinal, rec in enumerate(bank.records):
        target = rec.slot if rec.slot is not None else ordinal
        _validate_target(target)
        if target in seen:
            raise ValueError(f"duplicate target {target}")
        seen.add(target)
        targets.append(target)
        steps.append(
            Step(
                kind=bank.kind,
                target=target,
                record=bytes(rec.record),
                source_label=bank.label,
            )
        )
    if not (1 <= len(steps) <= 100):
        raise ValueError("import requires 1-100 records")
    if len(set(targets)) != len(targets):
        raise ValueError("duplicate targets")
    return ImportPlan(steps=tuple(steps), skipped=(), overwrites=())


def plan_init(
    template: bytes,
    *,
    kind: str = "program",
    source_label: str = "Init template",
) -> ImportPlan:
    """One Init record in every slot of the template's bank."""
    _validate_kind(kind)
    record = initbank.init_record(template, kind)
    steps = tuple(
        Step(
            kind=kind,
            target=slot,
            record=record,
            source_label=source_label,
        )
        for slot in range(100)
    )
    return ImportPlan(steps=steps, skipped=(), overwrites=())


def plan_selected(
    bank: sysex.SourceBank, pairs: Iterable[tuple[int, int]]
) -> ImportPlan:
    _validate_kind(bank.kind)
    pairs = list(pairs)
    if not pairs:
        raise ValueError("no selected records")
    seen_targets: set[int] = set()
    steps: list[Step] = []
    for source_ordinal, target_pc in pairs:
        if isinstance(source_ordinal, bool) or not isinstance(source_ordinal, int):
            raise ValueError(
                f"source ordinal must be an integer, got {source_ordinal!r}"
            )
        if not 0 <= source_ordinal < len(bank.records):
            raise ValueError(
                f"source ordinal {source_ordinal} out of range "
                f"0-{len(bank.records) - 1}"
            )
        _validate_target(target_pc)
        if target_pc in seen_targets:
            raise ValueError(f"duplicate target {target_pc}")
        seen_targets.add(target_pc)
        rec = bank.records[source_ordinal]
        steps.append(
            Step(
                kind=bank.kind,
                target=target_pc,
                record=bytes(rec.record),
                source_label=bank.label,
            )
        )
    if len(steps) > 100:
        raise ValueError("too many selected records")
    return ImportPlan(steps=tuple(steps), skipped=(), overwrites=())


def _source_program_map(bank: sysex.SourceBank) -> dict[int, bytes]:
    """Source Bank A slot -> record, using ordinal for slotless records."""
    if bank.kind != "program":
        raise ValueError(f"source bank is {bank.kind}, not program")
    out: dict[int, bytes] = {}
    for ordinal, record in enumerate(bank.records):
        slot = record.slot if record.slot is not None else ordinal
        if 0 <= slot <= 99:
            out[slot] = bytes(record.record)
    return out


def _combination_refs(record: bytes) -> list[int]:
    refs: list[int] = []
    for timbre in range(8):
        value = combination_change.get_value(record, timbre)
        if value is None or combination_change.program_bank(value) != "A":
            continue
        refs.append(combination_change.program_number(value))
    return refs


def combination_program_slots(record: bytes) -> list[int]:
    """Bank A program slots referenced by one Combination record."""
    return _combination_refs(record)


def _rewrite_combination(record: bytes, mapping: dict[int, int]) -> bytes:
    new_record = bytearray(record)
    for timbre in range(8):
        value = combination_change.get_value(new_record, timbre)
        if value is None or combination_change.program_bank(value) != "A":
            continue
        slot = combination_change.program_number(value)
        target = mapping.get(slot)
        if target is not None:
            combination_change.set_value(new_record, timbre, target)
    return bytes(new_record)


def plan_combination_selection(  # noqa: PLR0913
    source_combinations: sysex.SourceBank,
    source_programs: sysex.SourceBank | None,
    pairs: Iterable[tuple[int, int]],
    destination_programs: Sequence[bytes] | None = None,
    *,
    import_programs: bool = False,
    placement: str = "keep",
) -> ImportPlan:
    """Plan selected Combinations and optionally the Bank A records they use.

    ``pairs`` are ``(source_ordinal, target_combination)``. With
    ``import_programs`` only the Bank A slots referenced by those selected
    Combinations are imported, not the whole source bank. ``placement`` is
    ``keep`` (same source slots) or ``free`` (pack into the destination
    Bank A's trailing free slots); in either case the selected Combination
    records are rewritten to the chosen target slots.
    """
    _validate_kind(source_combinations.kind)
    if source_combinations.kind != "combination":
        raise ValueError("combination selection needs a combination source bank")
    cplan = plan_selected(source_combinations, pairs)
    if not import_programs:
        return cplan
    if placement not in ("keep", "free"):
        raise ValueError("placement must be keep or free")
    if source_programs is None:
        raise ValueError("the source file has no program bank to import")
    source_map = _source_program_map(source_programs)

    used: set[int] = set()
    for step in cplan.steps:
        used.update(_combination_refs(step.record))
    needed = sorted(used)
    missing = [slot for slot in needed if slot not in source_map]
    warnings = [
        (
            f"A{slot:02d} is referenced by a selected Combination "
            "but is not in the source program bank"
        )
        for slot in missing
    ]
    available = [slot for slot in needed if slot in source_map]
    if placement == "keep":
        mapping = {slot: slot for slot in available}
    else:
        if destination_programs is None:
            raise ValueError("destination Bank A is needed for free-slot placement")
        free = _free_slots(destination_programs, "program")
        if len(free) < len(available):
            raise ValueError("not enough free Bank A slots for the referenced programs")
        mapping = dict(zip(available, free, strict=False))

    program_steps = tuple(
        Step(
            kind="program",
            target=mapping[slot],
            record=source_map[slot],
            source_label=f"source A{slot:02d}",
        )
        for slot in available
    )
    combination_steps = tuple(
        replace(step, record=_rewrite_combination(step.record, mapping))
        for step in cplan.steps
    )
    return ImportPlan(
        steps=program_steps + combination_steps,
        skipped=cplan.skipped,
        overwrites=cplan.overwrites,
        warnings=tuple(warnings),
    )


def _dest_records_for_kind(
    destination_records: dict[str, Sequence[bytes]], kind: str
) -> Sequence[bytes]:
    dest_id = destination_bank(kind)
    if dest_id in destination_records:
        return destination_records[dest_id]
    # allow kind keys as aliases
    if kind in destination_records:
        return destination_records[kind]
    raise ValueError(f"no destination records for {dest_id}")


def _free_slots(dest: Sequence[bytes], kind: str) -> list[int]:
    highest = -1
    for i, rec in enumerate(dest):
        if not sysex.is_free_record(bytes(rec), kind):
            highest = i
    if highest == -1:
        return list(range(len(dest)))
    return list(range(highest + 1, len(dest)))


def plan_append(
    library: sysex.Library,
    destination_records: dict[str, Sequence[bytes]],
    *,
    cut: bool = False,
) -> ImportPlan:
    # remaining free slots per destination bank id
    remaining: dict[str, list[int]] = {}
    for kind in ("program", "combination"):
        dest_id = destination_bank(kind)
        try:
            dest = _dest_records_for_kind(destination_records, kind)
        except ValueError:
            continue
        remaining[dest_id] = _free_slots(dest, kind)

    steps: list[Step] = []
    skipped: list[str] = []
    # track used targets per dest to guarantee uniqueness (free slots already unique)
    used_targets: dict[str, set[int]] = {k: set() for k in remaining}

    for bank in library.banks:
        kind = bank.kind
        if kind not in ("program", "combination"):
            continue
        dest_id = destination_bank(kind)
        if dest_id not in remaining:
            continue
        for rec in bank.records:
            if not remaining[dest_id]:
                if cut:
                    skipped.append(
                        f"skipped record from {bank.label} ({rec.source}): "
                        f"no free slots remaining in destination bank {dest_id}"
                    )
                    continue
                raise ValueError(
                    f"not enough free slots in destination bank {dest_id} "
                    f"for records from {bank.label}"
                )
            target = remaining[dest_id].pop(0)
            if target in used_targets[dest_id]:
                raise ValueError(
                    f"duplicate target {target} in destination bank {dest_id}"
                )
            used_targets[dest_id].add(target)
            steps.append(
                Step(
                    kind=kind,
                    target=target,
                    record=bytes(rec.record),
                    source_label=bank.label,
                )
            )
    return ImportPlan(steps=tuple(steps), skipped=tuple(skipped), overwrites=())


def plan_restore(library: sysex.Library) -> ImportPlan:
    # collect per kind to validate uniqueness
    seen_by_kind: dict[str, set[int]] = {"program": set(), "combination": set()}
    collected: list[tuple[int, int, Step]] = []  # bank_order, slot, step
    bank_order = 0
    for bank in library.banks:
        kind = bank.kind
        if kind not in ("program", "combination"):
            continue
        # sort records with slots by slot
        slotted = [r for r in bank.records if r.slot is not None]
        slotted.sort(key=lambda r: r.slot if r.slot is not None else 0)
        for rec in slotted:
            slot = rec.slot
            if slot is None:  # pragma: no cover
                continue
            _validate_target(slot)
            if slot in seen_by_kind[kind]:
                raise ValueError(f"duplicate {kind} slot {slot} in restore plan")
            seen_by_kind[kind].add(slot)
            collected.append(
                (
                    bank_order,
                    slot,
                    Step(
                        kind=kind,
                        target=slot,
                        record=bytes(rec.record),
                        source_label=bank.label,
                    ),
                )
            )
        bank_order += 1

    # order by bank then slot
    collected.sort(key=lambda x: (x[0], x[1]))
    steps = [c[2] for c in collected]
    if not steps:
        raise ValueError("restore plan contains no slotted records")
    return ImportPlan(steps=tuple(steps), skipped=(), overwrites=())
