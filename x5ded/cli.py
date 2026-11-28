# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# x5ded is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 2 of the License, or (at your option) any later
# version.
#
# x5ded is distributed in the hope that it will be useful, but WITHOUT ANY
# WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU General Public License for more
# details.

"""``x5cli`` -- the same information as the TUI, in a pipe.

The bank table, the numbering and the catalog are x5ded's own data, so most
of this needs no unit and no MIDI stack. ``select`` is the only command that
makes a sound.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import os
import sys
from typing import Callable, Dict, List, Optional, Sequence

from vinsynlib import cli, midi, render
from vinsynlib import favorites as vfav
from x5 import (
    backup,
    banks,
    combination_change,
    effects,
    exporting,
    fullbackup,
    importing,
    initbank,
    livenames,
    multi_change,
    param_change,
    sysex,
    syxdb,
    writeflow,
)
from x5 import catalog as cat
from x5 import (
    favorites as fav,
)
from x5 import messages as m

from .buildinfo import build_epilog

__all__ = ["main", "build_parser"]


def _catalog(args) -> cat.Catalog:
    catalog = cat.load(getattr(args, "catalog", None))
    livenames.apply_to(catalog, getattr(args, "live_names", None))
    return catalog


# --- offline -----------------------------------------------------------------


def _cmd_banks(_device, args) -> None:
    catalog = _catalog(args)
    rows = []
    for entry in banks.BANKS:
        named = sum(
            1 for s in banks.slots(entry.id) if catalog.name(entry.id, s.program_change)
        )
        rows.append(
            [
                entry.id,
                entry.label,
                entry.kind,
                str(entry.count),
                f"{entry.first_number}-{entry.last_number}",
                f"{named}",
                "writable" if entry.writable else "read-only",
            ]
        )
    print(
        render.table(
            ["id", "label", "kind", "programs", "displayed as", "named", ""],
            rows,
        )
    )


def _cmd_list(_device, args) -> None:
    catalog = _catalog(args)
    rows = []
    for entry in banks.slots(args.bank):
        rows.append(
            [
                entry.display,
                catalog.display_name(args.bank, entry.program_change),
                str(entry.program_change),
            ]
        )
    print(render.table(["#", "name", "PC"], rows))


def _cmd_find(_device, args) -> None:
    catalog = _catalog(args)
    hits = catalog.search(args.name)
    if not hits:
        print(f"nothing matching {args.name!r}", file=sys.stderr)
        return
    rows = []
    for bank_id, program_change, name in hits:
        try:
            entry = banks.slot(bank_id, program_change)
        except LookupError:
            continue
        rows.append([bank_id, entry.display, name, str(entry.program_change)])
    print(render.table(["bank", "#", "name", "PC"], rows))


def _cmd_ports(_device, _args) -> None:
    from x5.bridge import likely_korg_ports

    try:
        ins, outs = midi.list_ports()
        likely = sorted(likely_korg_ports())
    except midi.MidiUnavailable as exc:
        raise SystemExit(f"error: {exc}") from exc
    # The rendering is the family's, so all nine listings look alike; only the
    # "name mentions Korg" mark and the trailing note are x5ded's.
    print(
        midi.render_ports(
            ins,
            outs,
            likely=likely,
            likely_label="name mentions Korg",
            note=(
                "A name hint only orders the search. An X5DR on a DIN cable is\n"
                "behind an interface whose name says nothing about it; `x5cli\n"
                "status` asks every bidirectional port who is there."
            ),
        )
    )


# --- device ------------------------------------------------------------------


def _cmd_status(device, _args) -> None:
    fields = device.identify()
    if fields is None:
        raise SystemExit("error: nothing answered an Identity Request.")
    print(f"port            {device.description}")
    print(
        f"manufacturer    {fields['manufacturer']:#04x}"
        f"{'  (Korg)' if fields['is_korg'] else ''}"
    )
    print(
        f"family          {fields['family']}"
        f"{'  (X5 family)' if fields['is_x5_family'] else ''}"
    )
    print(f"global channel  {fields['channel'] + 1}")
    print("\nThe global channel comes from the unit itself. Every other")
    print("request is answered only on it, so this is the one number worth")
    print("reading before anything else.")


def _cmd_current(device, _args) -> None:
    """The program the unit is on. Read-only, makes no sound."""
    from x5 import dumps

    record = device.current_program()
    print(f"current program: {dumps.program_name(record)!r} ({len(record)} bytes)")


def _cmd_names(device, args) -> None:
    """Read a bank's names off the unit. Read-only, **makes no sound**."""
    names = device.read_bank_names(args.bank)
    catalog = cat.load(getattr(args, "catalog", None))
    rows = []
    for program_change in sorted(names):
        entry = banks.slot(args.bank, program_change)
        printed = catalog.name(args.bank, program_change) or ""
        live = names[program_change]
        rows.append(
            [entry.display, live, printed, "*" if printed and printed != live else ""]
        )
    print(render.table(["#", "on the unit", "in the catalog", ""], rows))


def _cmd_select(device, args) -> None:
    """Select a program. **This changes what the unit is playing.**"""
    entry = banks.slot(args.bank, args.pc)
    device.select(entry, channel=None if args.channel is None else args.channel - 1)
    print(
        f"sent program change {entry.program_change} on channel "
        f"{(args.channel or device.channel + 1)}"
    )
    print(
        "the unit is switched to the matching play mode, then "
        "Bank Select + Program Change is sent "
        "(Combinations: bare Program Change)."
    )


def _cmd_rename(device, args) -> None:
    if not getattr(args, "allow_write", False):
        raise SystemExit(
            "error: the write gate is locked; pass --allow-write to rename"
        )
    entry = banks.by_number(args.bank, args.number)
    if entry.bank.id == "G":
        raise SystemExit("error: Bank G is ROM")
    try:
        dump = device.read_bank_dump(args.bank)
    except (LookupError, RuntimeError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    record = bytearray(dump.records[entry.program_change])
    record[: m.NAME_LEN] = m.encode_name(args.name)
    backup_path = writeflow.backup_slot(device, args.bank, entry.number)
    try:
        if entry.bank.kind == "program":
            device.write_program_record(bytes(record), entry.program_change)
        else:
            device.write_combination_record(bytes(record), entry.program_change)
    except (LookupError, RuntimeError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print(f"renamed {entry.display} to {args.name!r}; backup {backup_path}")


def _cmd_backup(device, args) -> None:
    if args.number is None:
        path = writeflow.backup_bank(device, args.bank)
    else:
        path = writeflow.backup_slot(device, args.bank, args.number)
    print(path)


def _cmd_restore(device, args) -> None:
    if not getattr(args, "allow_write", False):
        raise SystemExit(
            "error: the write gate is locked; pass --allow-write to restore"
        )
    backup_obj = backup.load(args.path)
    try:
        count = writeflow.restore_backup(device, backup_obj)
    except (LookupError, RuntimeError, ValueError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print(f"restored {count} block(s) from {args.path}")


def _parameter_map(bank):
    """The verified map and write kind for a parameter-editable bank."""
    if bank == "A":
        return param_change.PROGRAM_PARAM_CHANGES, "program"
    if bank == "C":
        return combination_change.COMBINATION_PARAM_CHANGES, "combination"
    raise SystemExit("error: parameter banks are A and C only")


def _cmd_params(device, args) -> None:
    changes, _kind = _parameter_map(args.bank)
    entry = banks.by_number(args.bank, args.number)
    dump = device.read_bank_dump(args.bank)
    record = dump.records[entry.program_change]
    if getattr(args, "param", None) is not None:
        params_to_show = [args.param]
    else:
        params_to_show = list(changes)
    catalog = (
        _catalog(args)
        if args.bank == "C" and any(0 <= pnum <= 7 for pnum in params_to_show)
        else None
    )
    rows = []
    for pnum in params_to_show:
        if pnum not in changes:
            raise SystemExit(f"error: parameter {pnum} is not mapped")
        change = changes[pnum]
        val = (
            combination_change.get_value(record, pnum)
            if args.bank == "C" and 0 <= pnum <= 7
            else param_change.get_value(record, pnum, changes=changes)
        )
        if val is None:
            val_str = "read-only"
        elif args.bank == "C" and 0 <= pnum <= 7:
            val_str = combination_change.program_label(val, catalog)
        else:
            val_str = str(val)
        rows.append(
            [
                str(pnum),
                change.name,
                val_str,
                f"{change.minimum}-{change.maximum}",
                change.range_text,
            ]
        )
    print(render.table(["#", "name", "value", "range", "range_text"], rows))


def _cmd_set(device, args) -> None:
    if not getattr(args, "allow_write", False):
        raise SystemExit(
            "error: the write gate is locked; pass --allow-write to set a parameter"
        )
    changes, kind = _parameter_map(args.bank)
    entry = banks.by_number(args.bank, args.number)
    dump = device.read_bank_dump(args.bank)
    record = bytearray(dump.records[entry.program_change])
    try:
        if args.bank == "C" and 0 <= args.parameter <= 7:
            combination_change.set_value(record, args.parameter, args.value)
        else:
            param_change.set_value(record, args.parameter, args.value, changes=changes)
    except ValueError as exc:
        raise SystemExit(f"error: {exc}") from exc
    backup_path = writeflow.backup_slot(device, args.bank, entry.number)
    if kind == "program":
        device.write_program_record(bytes(record), entry.program_change)
    else:
        device.write_combination_record(bytes(record), entry.program_change)
    print(
        f"set parameter {args.parameter} to {args.value} on {entry.display}; "
        f"backup {backup_path}"
    )


def _cmd_mode(device, args) -> None:
    mapping = {
        "combi": m.Mode.COMBINATION,
        "pro": m.Mode.PROGRAM,
        "multi": m.Mode.MULTI,
    }
    mode = mapping[args.mode]
    try:
        device.switch_mode(mode)
    except (LookupError, RuntimeError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    names = {
        m.Mode.COMBINATION: "combi",
        m.Mode.PROGRAM: "pro",
        m.Mode.MULTI: "multi",
    }
    print(f"requested {names[mode]} mode; the unit does not report its mode")


def _cmd_scan(device, args) -> None:
    """Read every dumpable bank's names (silent)."""
    print("Scanning Bank A and the Combinations... (silent)")
    names_a = device.read_bank_names("A")
    print(f"  A: read {len(names_a)} names (silent)")
    names_c = device.read_bank_names("C")
    print(f"  C: read {len(names_c)} names (silent)")

    # --demo must not write its invented names over the real cache.
    live_path = (
        None
        if getattr(args, "demo", False)
        else (getattr(args, "live_names", None) or livenames.default_path())
    )
    catalog = _catalog(args)
    for bank_id, names in [("A", names_a), ("C", names_c)]:
        for program_change, name in names.items():
            catalog.set_live_name(bank_id, program_change, name)

    if live_path:
        flat = livenames.names_from_snapshot(catalog.live_snapshot())
        livenames.save(flat, live_path)
    print("Bank G is read-only General MIDI and was skipped.")


def _cmd_multi(device, args) -> None:
    try:
        multi = device.multi_setup()
    except (LookupError, RuntimeError, ValueError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    body = bytearray()
    for p in multi.parts:
        body.extend(p)
    body.extend(multi.tail)
    if len(body) != 208:
        # fallback
        body = bytearray(b"".join(multi.parts) + bytes(multi.tail))
    rows = []
    for part in range(1, 17):
        level_p = 16 + (part - 1)
        pan_p = 32 + (part - 1)
        sendc_p = 48 + (part - 1)
        sendd_p = 64 + (part - 1)
        trans_p = 80 + (part - 1)
        det_p = 96 + (part - 1)
        pb_p = 112 + (part - 1)
        ch_p = 200 + (part - 1)
        sw_p = 300 + (part - 1)
        level = multi_change.get_value(body, level_p)
        pan = multi_change.get_value(body, pan_p)
        sendc = multi_change.get_value(body, sendc_p)
        sendd = multi_change.get_value(body, sendd_p)
        trans = multi_change.get_value(body, trans_p)
        det = multi_change.get_value(body, det_p)
        pb = multi_change.get_value(body, pb_p)
        ch = multi_change.get_value(body, ch_p)
        sw = multi_change.get_value(body, sw_p)
        level_s = str(level) if level is not None else "read-only"
        pan_s = str(pan) if pan is not None else "read-only"
        sendc_s = str(sendc) if sendc is not None else "read-only"
        sendd_s = str(sendd) if sendd is not None else "read-only"
        trans_s = str(trans) if trans is not None else "read-only"
        det_s = str(det) if det is not None else "read-only"
        pb_s = str(pb) if pb is not None else "read-only"
        ch_s = "?" if ch is None else str(ch)
        if sw is None:
            sw_s = "?"
        elif sw == 0:
            sw_s = "ON"
        elif sw == 1:
            sw_s = "OFF"
        else:
            sw_s = str(sw)
        rows.append(
            [
                str(part),
                level_s,
                pan_s,
                trans_s,
                det_s,
                sendc_s,
                sendd_s,
                pb_s,
                ch_s,
                sw_s,
            ]
        )
    print(
        render.table(
            [
                "part",
                "level",
                "pan",
                "transpose",
                "detune",
                "send C",
                "send D",
                "pitch bend",
                "ch",
                "on",
            ],
            rows,
        )
    )
    print("edit buffer only; not stored")


def _multi_field_number(field: str, part: int, value: int) -> int:
    mapping = {
        "level": 16,
        "pan": 32,
        "send-c": 48,
        "send-d": 64,
        "transpose": 80,
        "detune": 96,
        "pitch-bend": 112,
        "channel": 200,
        "switch": 300,
    }
    if field not in mapping:
        raise SystemExit(f"error: parameter {field} is not mapped")
    if field == "channel" and not 1 <= value <= 16:
        raise SystemExit("error: channel must be 1-16")
    if field == "switch" and value not in (0, 1):
        raise SystemExit("error: switch must be 0 (ON) or 1 (OFF)")
    return mapping[field] + (part - 1)


def _cmd_set_multi(device, args) -> None:
    if not getattr(args, "allow_write", False):
        raise SystemExit(
            "error: the write gate is locked; pass --allow-write to set a parameter"
        )
    if not 1 <= args.part <= 16:
        raise SystemExit("error: Multi part must be 1-16")
    pnum = _multi_field_number(args.field, args.part, args.value)
    if pnum not in multi_change.MULTI_PARAM_CHANGES:
        raise SystemExit(f"error: parameter {args.field} is not mapped")
    try:
        multi = device.multi_setup()
    except (LookupError, RuntimeError, ValueError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    body = bytearray()
    for p in multi.parts:
        body.extend(p)
    body.extend(multi.tail)
    try:
        multi_change.set_value(body, pnum, args.value)
    except ValueError as exc:
        raise SystemExit(f"error: {exc}") from exc
    try:
        device.write_multi_exp(bytes(body))
    except (LookupError, RuntimeError, ValueError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print("edit buffer only; not stored")


def _cmd_fx(device, args) -> None:
    bank = args.bank
    if bank not in ("A", "C"):
        raise SystemExit("error: FX banks are A and C only")
    try:
        entry = banks.by_number(bank, args.number)
    except Exception as exc:
        raise SystemExit(f"error: {exc}") from exc
    try:
        dump = device.read_bank_dump(bank)
    except Exception as exc:
        raise SystemExit(f"error: {exc}") from exc
    record = dump.records[entry.program_change]
    offset = effects.block_offset("program" if bank == "A" else "combination")
    block = effects.EffectBlock(bytearray(record[offset : offset + 29]))
    print(f"FX {block.type_name(1)}")
    print(f"FX2 {block.type_name(2)}")
    rows = []
    for slot in (1, 2):
        try:
            params = block.params(slot)
        except Exception:
            params = ()
        if not params:
            continue
        for p in params:
            try:
                val = block.get_param(slot, p.index)
            except Exception:
                val = None
            rows.append(
                [
                    str(slot),
                    str(p.index),
                    p.name,
                    "read-only" if val is None else str(val),
                    f"{p.minimum}-{p.maximum}",
                ]
            )
    if not rows:
        print("no verified rows for this effect type")
        return
    print(render.table(["effect", "index", "name", "value", "range"], rows))


def _cmd_set_fx(device, args) -> None:
    if not getattr(args, "allow_write", False):
        raise SystemExit(
            "error: the write gate is locked; pass --allow-write to set a parameter"
        )
    bank = args.bank
    if bank not in ("A", "C"):
        raise SystemExit("error: FX banks are A and C only")
    if args.effect not in (1, 2):
        raise SystemExit("error: effect must be 1 or 2")
    try:
        entry = banks.by_number(bank, args.number)
    except Exception as exc:
        raise SystemExit(f"error: {exc}") from exc
    try:
        dump = device.read_bank_dump(bank)
    except Exception as exc:
        raise SystemExit(f"error: {exc}") from exc
    record = bytearray(dump.records[entry.program_change])
    offset = effects.block_offset("program" if bank == "A" else "combination")
    block = effects.EffectBlock(bytearray(record[offset : offset + 29]))
    try:
        block.set_param(args.effect, args.parameter, args.value)
    except Exception as exc:
        raise SystemExit(f"error: {exc}") from exc
    record[offset : offset + 29] = bytes(block.raw)
    try:
        backup_path = writeflow.backup_slot(device, bank, entry.number)
    except Exception as exc:
        raise SystemExit(f"error: {exc}") from exc
    try:
        if bank == "A":
            device.write_program_record(bytes(record), entry.program_change)
        else:
            device.write_combination_record(bytes(record), entry.program_change)
    except Exception as exc:
        raise SystemExit(f"error: {exc}") from exc
    print(f"backup {backup_path}")
    print(f"FX parameter {args.effect}.{args.parameter} set to {args.value}")


def _cmd_init_bank(device, args) -> None:
    """Initialise Bank A or the Combination bank from its Init template."""
    bank_id = getattr(args, "bank", "A")
    kind = "program" if bank_id == "A" else "combination"
    label = "Bank A" if bank_id == "A" else "Combination bank"
    names = "Init Voice" if bank_id == "A" else "Init Combi"
    noun = "programs" if bank_id == "A" else "combinations"
    template = None
    source_label = "Init template"
    if getattr(args, "template_file", None):
        library = sysex.read_library(args.template_file)
        found = initbank.find_template_in_library(library, kind)
        if found is None:
            raise SystemExit(f"error: no {names} record in {args.template_file}")
        slot, template = found
        source_label = f"{args.template_file} record {slot}"
    else:
        dump = device.read_bank_dump(bank_id)
        if getattr(args, "template_slot", None) is not None:
            slot = args.template_slot
            if not 0 <= slot < len(dump.records):
                raise SystemExit(
                    f"error: template slot {bank_id}{slot:02d} does not exist"
                )
            template = bytes(dump.records[slot])
            source_label = f"{bank_id}{slot:02d}"
        else:
            found = initbank.find_template(dump.records, kind)
            if found is None:
                raise SystemExit(
                    f"error: no {names} template in {label}; "
                    "pass --template-file FILE or --template-slot N"
                )
            slot, template = found
            source_label = f"{bank_id}{slot:02d}"

    plan = importing.plan_init(template, kind=kind, source_label=source_label)
    if kind == "program":
        plan = _add_combination_warnings(plan, device)
    _print_warnings(plan)
    if not (getattr(args, "allow_write", False) and getattr(args, "yes", False)):
        print(plan.summary())
        print(f"pass --allow-write and --yes to initialise {label}")
        return

    backup_path = writeflow.backup_bank(device, bank_id)
    for step in plan.steps:
        if kind == "program":
            device.write_program_record(step.record, step.target)
        else:
            device.write_combination_record(step.record, step.target)
    print(f"initialised 100 {label} {noun}; backup {backup_path}")


def _cmd_export(device, args) -> None:
    mode = args.export_mode
    if mode == "favourites":
        favorites_path = args.favorites or fav.default_path()
        with fav.Favorites(favorites_path) as favorites:
            try:
                result = exporting.export_favourites(
                    device,
                    favorites,
                    args.file,
                    overwrite=args.overwrite,
                )
            except (FileExistsError, LookupError, RuntimeError, ValueError) as exc:
                raise SystemExit(f"error: {exc}") from exc
    elif mode == "selected":
        raw = list(args.targets)
        if len(raw) % 2 != 0:
            raise SystemExit(
                "error: selected export requires BANK PC pairs; "
                "got an odd number of arguments"
            )
        targets: list[tuple[str, int]] = []
        for i in range(0, len(raw), 2):
            bank_id = raw[i]
            pc_text = raw[i + 1]
            try:
                pc = int(pc_text)
            except ValueError as exc:
                raise SystemExit(
                    f"error: program change must be an integer, got {pc_text!r}"
                ) from exc
            targets.append((bank_id, pc))
        try:
            result = exporting.export_selected(
                device, targets, args.file, overwrite=args.overwrite
            )
        except (FileExistsError, LookupError, RuntimeError, ValueError) as exc:
            raise SystemExit(f"error: {exc}") from exc
    elif mode == "bank":
        try:
            result = exporting.export_bank(
                device, args.bank, args.file, overwrite=args.overwrite
            )
        except (FileExistsError, LookupError, RuntimeError, ValueError) as exc:
            raise SystemExit(f"error: {exc}") from exc
    else:
        raise SystemExit(f"error: unknown export mode {mode!r}")

    print(
        f"exported {result.count} record(s) to {result.path} "
        f"({result.byte_count} bytes)"
    )


def _cmd_backup_full(device, args) -> None:
    """Read the whole unit into one ordinary .syx file. Read-only."""
    try:
        result = fullbackup.backup_device(
            device,
            args.file,
            overwrite=getattr(args, "overwrite", False),
        )
    except (FileExistsError, LookupError, RuntimeError, ValueError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print(
        f"backed up {result.programs} programs, {result.combinations} "
        f"combinations, multi={result.multi}, global={result.global_} "
        f"to {result.path} ({result.byte_count} bytes)"
    )


def _destination_bank(kind: str) -> str:
    return importing.destination_bank(kind)


def _parse_selected_token(token: str):
    # returns (kind_letter, source_kind, ordinal, target)
    import re

    m = re.fullmatch(r"([AC]):(\d+)=(\d+)", token)
    if not m:
        raise ValueError(f"bad --selected syntax {token!r}; expected A:0=5")
    letter, ord_text, tgt_text = m.group(1), m.group(2), m.group(3)
    kind = "program" if letter == "A" else "combination"
    try:
        ordinal = int(ord_text)
        target = int(tgt_text)
    except ValueError as exc:
        raise ValueError(f"bad --selected syntax {token!r}") from exc
    return letter, kind, ordinal, target


def _source_bank(library, kind, bank_index):
    if bank_index is not None:
        if not 0 <= bank_index < len(library.banks):
            raise ValueError(f"bank index {bank_index} out of range")
        bank = library.banks[bank_index]
        if bank.kind != kind:
            raise ValueError(f"bank {bank_index} is {bank.kind}, not {kind}")
        return bank
    for b in library.banks:
        if b.kind == kind:
            return b
    raise ValueError(f"no source bank of kind {kind}")


def _source_program_bank(library, bank_index=None):
    if bank_index is not None:
        if not 0 <= bank_index < len(library.banks):
            raise ValueError(f"program bank index {bank_index} out of range")
        bank = library.banks[bank_index]
        if bank.kind != "program":
            raise ValueError(f"bank {bank_index} is {bank.kind}, not program")
        return bank
    return next((b for b in library.banks if b.kind == "program"), None)


def _read_dest_records(device, dest_id):
    dump = device.read_bank_dump(dest_id)
    return [bytes(r) for r in dump.records]


def _fill_old_names(plan, device):
    dest_ids = {importing.destination_bank(s.kind) for s in plan.steps}
    dumps_by_dest = {d: _read_dest_records(device, d) for d in dest_ids}
    new_steps = []
    overwrites = []
    for step in plan.steps:
        dest_id = importing.destination_bank(step.kind)
        records = dumps_by_dest[dest_id]
        old = None
        if 0 <= step.target < len(records):
            from x5 import dumps as _dumps

            old = _dumps.program_name(records[step.target]).strip()
        new_step = dataclasses.replace(step, old_name=old)
        new_steps.append(new_step)
        overwrites.append(
            f"overwrite {dest_id}{step.target:02d}"
            + (f" ({old})" if old else "")
            + f" with {step.source_label}"
        )
    return dataclasses.replace(
        plan, steps=tuple(new_steps), overwrites=tuple(overwrites)
    )


def _print_warnings(plan, *, limit: int = 8) -> None:
    warnings = tuple(getattr(plan, "warnings", ()))
    if not warnings:
        return
    print("warning: Bank A programs are used by combinations:")
    for line in warnings[:limit]:
        print(f"  {line}")
    remaining = len(warnings) - min(len(warnings), limit)
    if remaining > 0:
        print(f"  … and {remaining} more warning(s)")


def _add_combination_warnings(plan, device):
    """Read Bank C and add dependency warnings when the plan writes Bank A."""
    if device is None or not any(step.kind == "program" for step in plan.steps):
        return plan
    dump = device.read_bank_dump("C")
    return importing.with_combination_warnings(plan, dump.records)


def _print_overwrites(plan, *, limit: int = 8) -> None:
    overwrites = tuple(getattr(plan, "overwrites", ()))
    if overwrites:
        for line in overwrites[:limit]:
            print(f"  {line}")
        remaining = len(overwrites) - min(len(overwrites), limit)
        if remaining > 0:
            print(f"  … and {remaining} more overwrite(s)")
        return
    # No destination read (for example a hardware-free --dry-run): the old
    # names are unknown, but the target slots are already decided.
    for step in plan.steps[:limit]:
        bank_id = importing.destination_bank(step.kind)
        print(f"  overwrite {bank_id}{step.target:02d} with {step.source_label}")
    remaining = len(plan.steps) - min(len(plan.steps), limit)
    if remaining > 0:
        print(f"  … and {remaining} more overwrite(s)")


def _cmd_import(device, args) -> None:  # noqa: C901, PLR0912, PLR0915

    library = sysex.read_library(args.file)
    if getattr(args, "list", False):
        print(library.summary())
        for bank in library.banks:
            print(
                f"  bank {bank.index}: {bank.label} ({bank.kind}) "
                f"{len(bank.records)} records"
            )
        return

    dry_run = getattr(args, "dry_run", False)
    writes = bool(getattr(args, "allow_write", False) and getattr(args, "yes", False))

    # determine plan
    if getattr(args, "append", False):
        if not dry_run and not writes:
            print(library.summary())
            print("append needs the destination bank; pass --allow-write and --yes")
            return
        kinds_filter = None
        bank_arg = getattr(args, "bank", None)
        if bank_arg == "A":
            kinds_filter = {"program"}
        elif bank_arg == "C":
            kinds_filter = {"combination"}
        # filter library banks
        if kinds_filter is not None:
            filtered_banks = tuple(b for b in library.banks if b.kind in kinds_filter)
            library = dataclasses.replace(library, banks=filtered_banks)

        if dry_run:
            print(library.summary())
            print("dry run: no device access")
            return

        if device is None:
            device = _build_device(args)
        dest_records = {}
        needed_kinds = {b.kind for b in library.banks}
        for kind in needed_kinds:
            dest_id = importing.destination_bank(kind)
            dest_records[dest_id] = _read_dest_records(device, dest_id)
        plan = importing.plan_append(
            library, dest_records, cut=getattr(args, "cut", False)
        )
    elif getattr(args, "selected", None):
        parsed_tokens = [_parse_selected_token(token) for token in args.selected]
        programs_mode = getattr(args, "programs", "none")
        if programs_mode != "none":
            kinds = {kind for _letter, kind, _ordinal, _target in parsed_tokens}
            if kinds != {"combination"}:
                raise ValueError("--programs applies to selected Combinations only")
            bank_index = getattr(args, "bank_index", None)
            bank = _source_bank(library, "combination", bank_index)
            pairs = []
            seen_targets: set[int] = set()
            for _letter, _kind, ordinal, target in parsed_tokens:
                if not 0 <= target <= 99:
                    raise ValueError(f"target {target} out of range 0-99")
                if target in seen_targets:
                    raise ValueError(f"duplicate target {target}")
                seen_targets.add(target)
                if not 0 <= ordinal < len(bank.records):
                    raise ValueError(
                        f"source ordinal {ordinal} out of range "
                        f"0-{len(bank.records) - 1}"
                    )
                pairs.append((ordinal, target))
            program_bank = _source_program_bank(
                library, getattr(args, "program_bank_index", None)
            )
            dest_a = None
            if programs_mode == "free":
                if device is None:
                    raise ValueError(
                        "free program placement needs the unit; run with "
                        "--allow-write --yes"
                    )
                dest_a = _read_dest_records(device, "A")
            plan = importing.plan_combination_selection(
                bank,
                program_bank,
                pairs,
                dest_a,
                import_programs=True,
                placement=programs_mode,
            )
        else:
            # Validate and build the plan manually, preserving token order.
            bank_index = getattr(args, "bank_index", None)
            steps = []
            seen_targets_by_kind: dict[str, set[int]] = {
                "program": set(),
                "combination": set(),
            }
            for _letter, kind, ordinal, target in parsed_tokens:
                if not 0 <= target <= 99:
                    raise ValueError(f"target {target} out of range 0-99")
                bank = _source_bank(library, kind, bank_index)
                if not 0 <= ordinal < len(bank.records):
                    raise ValueError(
                        f"source ordinal {ordinal} out of range "
                        f"0-{len(bank.records) - 1}"
                    )
                if target in seen_targets_by_kind[kind]:
                    raise ValueError(f"duplicate target {target}")
                seen_targets_by_kind[kind].add(target)
                rec = bank.records[ordinal]
                steps.append(
                    importing.Step(
                        kind=kind,
                        target=target,
                        record=bytes(rec.record),
                        source_label=bank.label,
                    )
                )
            plan = importing.ImportPlan(steps=tuple(steps), skipped=(), overwrites=())
    else:
        # whole bank
        bank_index = getattr(args, "bank_index", None)
        if bank_index is None and len(library.banks) > 1:
            raise ValueError(
                "multiple source banks; pass --bank-index N: "
                + ", ".join(f"{b.index}={b.label}" for b in library.banks)
            )
        if bank_index is None:
            if len(library.banks) == 1:
                bank_index = 0
            else:
                raise ValueError("no source banks in file")
        if not 0 <= bank_index < len(library.banks):
            raise ValueError(f"bank index {bank_index} out of range")
        bank = library.banks[bank_index]
        programs_mode = getattr(args, "programs", "none")
        if bank.kind == "combination" and programs_mode != "none":
            pairs = [
                (i, rec.slot if rec.slot is not None else i)
                for i, rec in enumerate(bank.records)
            ]
            program_bank = _source_program_bank(
                library, getattr(args, "program_bank_index", None)
            )
            dest_a = None
            if programs_mode == "free":
                if device is None:
                    raise ValueError(
                        "free program placement needs the unit; run with "
                        "--allow-write --yes"
                    )
                dest_a = _read_dest_records(device, "A")
            plan = importing.plan_combination_selection(
                bank,
                program_bank,
                pairs,
                dest_a,
                import_programs=True,
                placement=programs_mode,
            )
        else:
            plan = importing.plan_bank(bank)

    if dry_run:
        if device is not None:
            plan = _fill_old_names(plan, device)
            plan = _add_combination_warnings(plan, device)
        print(library.summary())
        print(plan.summary())
        for step in plan.steps:
            print(f"  {step.kind} {step.target:02d} <- {step.source_label}")
        _print_warnings(plan)
        _print_overwrites(plan)
        return

    # gate
    if not (getattr(args, "allow_write", False) and getattr(args, "yes", False)):
        if device is not None:
            plan = _fill_old_names(plan, device)
            plan = _add_combination_warnings(plan, device)
        print(plan.summary())
        _print_warnings(plan)
        _print_overwrites(plan)
        print("pass --allow-write and --yes to write")
        return

    if device is None:
        device = _build_device(args)

    plan = _fill_old_names(plan, device)
    plan = _add_combination_warnings(plan, device)
    _print_warnings(plan)

    # backups once per destination bank
    dest_ids = {importing.destination_bank(s.kind) for s in plan.steps}
    backups = {}
    for d in dest_ids:
        backups[d] = writeflow.backup_bank(device, d)

    # write
    total = len(plan.steps)
    for i, step in enumerate(plan.steps, start=1):
        dest_id = importing.destination_bank(step.kind)
        try:
            if step.kind == "program":
                device.write_program_record(step.record, step.target)
            else:
                device.write_combination_record(step.record, step.target)
        except Exception as exc:
            print(f"failed at step {i}/{total}: {exc}; backup at {backups[dest_id]}")
            raise SystemExit(1) from None
    print(
        f"imported {total} record(s); backups: "
        + ", ".join(f"{k}={v}" for k, v in backups.items())
    )


def _cmd_restore_full(device, args) -> None:  # noqa: C901
    if not (getattr(args, "allow_write", False) and getattr(args, "yes", False)):
        raise SystemExit(
            "error: the write gate is locked; pass --allow-write and --yes"
        )
    library = sysex.read_library(args.file)
    plan = importing.plan_restore(library)

    if device is None:
        device = _build_device(args)

    plan = _fill_old_names(plan, device)

    dest_ids = {importing.destination_bank(s.kind) for s in plan.steps}
    backups = {}
    for d in dest_ids:
        backups[d] = writeflow.backup_bank(device, d)

    total = len(plan.steps)
    for i, step in enumerate(plan.steps, start=1):
        dest_id = importing.destination_bank(step.kind)
        try:
            if step.kind == "program":
                device.write_program_record(step.record, step.target)
            else:
                device.write_combination_record(step.record, step.target)
        except Exception as exc:
            print(f"failed at step {i}/{total}: {exc}; backup at {backups[dest_id]}")
            raise SystemExit(1) from None

    if library.multi_exp is not None:
        try:
            device.write_multi_exp(library.multi_exp)
            print("loaded multi exp into edit buffer (not stored)")
        except Exception as exc:
            print(f"multi exp load failed: {exc}")
    if library.multi_setup is not None:
        print("0x55 multi setup present but not restored (write path unverified)")
    if library.global_payload is not None:
        print("warning: global settings present but no write path; not sent")

    print(
        f"restored {total} record(s); backups: "
        + ", ".join(f"{k}={v}" for k, v in backups.items())
    )


# --- sysex library (offline) -----------------------------------------------


_DUPE_TEXT = {
    "full": "100% duplicate (sound and FX identical)",
    "fx-only": "same sound, FX settings differ",
}


@contextlib.contextmanager
def _library_store(args, *, create: bool = True):
    path = getattr(args, "db", None) or syxdb.default_path()
    if not create and path != ":memory:" and not os.path.exists(path):
        library = syxdb.SyxLibrary(":memory:")
    else:
        library = syxdb.SyxLibrary(path)
    try:
        yield library
    finally:
        library.close()


def _rating_stars(value: object, flag: str) -> int:
    try:
        stars = int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        raise SystemExit(f"error: {flag} wants 0-5, not {value!r}") from None
    if not 0 <= stars <= 5:
        raise SystemExit(f"error: {flag} wants 0-5, not {stars}")
    return stars


def _favourite_choice(args) -> bool | None:
    favourites = bool(getattr(args, "favs", False))
    non_favourites = bool(getattr(args, "non_favs", False))
    if favourites and non_favourites:
        raise ValueError("--favs and --non-favs are mutually exclusive")
    if favourites:
        return True
    if non_favourites:
        return False
    return None


def _db_banks(source, index):
    if index is None:
        return source.banks
    picked = [bank for bank in source.banks if bank.index == index]
    if picked:
        return picked
    available = ", ".join(str(bank.index) for bank in source.banks)
    print(
        f"error: bank {index} is not in {getattr(source, 'path', '')}; "
        f"available bank(s): {available}",
        file=sys.stderr,
    )
    raise SystemExit(2)


def _db_skip(matches, policy):
    if policy == "discard-sound":
        for match in matches:
            if match.tier in ("full", "fx-only"):
                return match
        return None
    if policy == "discard-full":
        return next((match for match in matches if match.tier == "full"), None)
    return None


def _db_warning(slot, name, match):
    text = _DUPE_TEXT[match.tier]
    if match.tier == "full" and match.names_differ:
        text += "; names differ"
    print(
        f'warning: slot {slot:03d} "{name}" matches row '
        f'{match.row.id} "{match.row.name}": {text}',
        file=sys.stderr,
    )


def _db_import_source(library, args, source, policy, source_path):
    banks_to_read = _db_banks(source, getattr(args, "bank_index", None))
    source_kind = "sqs" if str(source_path).lower().endswith(".sqs") else "syx"
    print(f"{source_path}: {source.summary()}")
    inserted = skipped_full = skipped_fx = warned = 0
    for bank in banks_to_read:
        print(f"\n{bank.label} — {len(bank.records)} record(s)")
        for lr in sorted(
            bank.records,
            key=lambda r: (r.slot is None, 0 if r.slot is None else r.slot),
        ):
            slot = 0 if lr.slot is None else lr.slot
            name = m.decode_name(lr.record[: m.NAME_LEN])
            matches = (
                [] if policy == "bypass" else library.find_matches(lr.record, lr.kind)
            )
            skipped = _db_skip(matches, policy)
            if skipped is not None:
                if skipped.tier == "full":
                    skipped_full += 1
                else:
                    skipped_fx += 1
                print(
                    f"  slot {slot:03d}  {name}  -> skip: "
                    f"{_DUPE_TEXT[skipped.tier]} of row {skipped.row.id} "
                    f'"{skipped.row.name}"'
                )
                continue
            if policy == "warn":
                for match in matches:
                    _db_warning(slot, name, match)
                    warned += 1
            if getattr(args, "dry_run", False):
                print(f"  slot {slot:03d}  {name}  -> would insert")
                inserted += 1
                continue
            row_id = library.insert_record(
                lr.record,
                kind=lr.kind,
                source_kind=source_kind,
                source_path=str(source_path),
                source_slot=lr.slot,
                source_label=bank.label,
            )
            inserted += 1
            print(f"  slot {slot:03d}  {name}  -> row {row_id}")
    verb = "would insert" if getattr(args, "dry_run", False) else "inserted"
    print(
        f"\n{source_path}: {verb} {inserted}, skipped {skipped_full} full "
        f"duplicate(s), skipped {skipped_fx} same-sound hit(s), "
        f"{warned} duplicate warning(s)"
    )


def _cmd_db_import(_device, args) -> int:
    sources_paths = list(getattr(args, "files", []))
    policy = getattr(args, "dupe_policy", None) or "warn"
    if getattr(args, "discard_full", False) and getattr(args, "discard_sound", False):
        raise SystemExit("error: --discard-full not allowed with --discard-sound")
    sources = []
    for path in sources_paths:
        try:
            sources.append((path, sysex.read_library(path)))
        except OSError as exc:
            raise SystemExit(f"error: cannot read {path}: {exc}") from None
    with _library_store(args, create=not getattr(args, "dry_run", False)) as library:
        for path, source in sources:
            _db_import_source(library, args, source, policy, path)
        if not getattr(args, "dry_run", False):
            print(f"\nlibrary now holds {library.count()} record(s)")
    return 0


def _cmd_db_list(_device, args) -> None:
    at_least = (
        None
        if getattr(args, "rating_at_least", None) is None
        else _rating_stars(args.rating_at_least, "--rating-at-least")
    )
    exactly = (
        None
        if getattr(args, "rating_exactly", None) is None
        else _rating_stars(args.rating_exactly, "--rating-exactly")
    )
    kind = getattr(args, "kind", None)
    try:
        fav_choice = _favourite_choice(args)
    except ValueError as exc:
        raise SystemExit(f"error: {exc}") from None
    with _library_store(args) as library:
        rows = library.list_records(
            kind=kind,
            search=getattr(args, "search", None),
            favourites=fav_choice,
            rating_equal=exactly,
            rating_at_least=at_least,
            order=getattr(args, "order", "id") or "id",
            inactive=bool(getattr(args, "inactive", False)),
        )
        if not rows:
            print("no library records", file=sys.stderr)
            return
        names = library.display_names(rows)
    table_rows = []
    for row in rows:
        source = " ".join(part for part in (row.source_kind, row.source_label) if part)
        if row.source_slot is not None:
            source += f" {row.source_slot:03d}"
        shown = names[row.id] + ("" if row.active else " (hidden)")
        table_rows.append(
            [
                str(row.id),
                row.kind,
                shown,
                vfav.rating_cell(row.rating),
                "\u2665" if row.favourite else "",
                source,
                row.sound_digest[:12],
            ]
        )
    print(
        render.table(
            ["id", "kind", "name", "rating", "fav", "source", "digest"],
            table_rows,
        )
    )


def _cmd_db_fav(_device, args) -> None:
    with _library_store(args) as library:
        stored = library.get(args.id)
        if stored is None:
            raise SystemExit(f"error: no library record with id {args.id}")
        favourite = library.toggle_favourite(args.id)
    state = "a favourite" if favourite else "not a favourite"
    print(f"row {args.id} is {state}")


def _cmd_db_rate(_device, args) -> None:
    with _library_store(args) as library:
        stored = library.get(args.id)
        if stored is None:
            raise SystemExit(f"error: no library record with id {args.id}")
        stars = _rating_stars(args.stars, "STARS")
        library.set_rating(args.id, stars)
    print(f"rated row {args.id} {stars}")


def _cmd_db_tag(_device, args) -> None:
    with _library_store(args) as library:
        stored = library.get(args.id)
        if stored is None:
            raise SystemExit(f"error: no library record with id {args.id}")
        library.set_tags(args.id, args.tags)
    print(f"tagged row {args.id}")


def _cmd_db_note(_device, args) -> None:
    with _library_store(args) as library:
        stored = library.get(args.id)
        if stored is None:
            raise SystemExit(f"error: no library record with id {args.id}")
        library.set_note(args.id, args.note)
    print(f"noted row {args.id}")


def _cmd_db_dedupe(_device, args) -> int:
    report = bool(getattr(args, "report", False))
    discard_full = bool(getattr(args, "discard_full", False))
    discard_sound = bool(getattr(args, "discard_sound", False))
    if report and (discard_full or discard_sound):
        print(
            "error: --report is not allowed with --discard-full or --discard-sound",
            file=sys.stderr,
        )
        raise SystemExit(2)

    with _library_store(args) as library:
        groups = library.duplicate_groups()

        full_count = sum(
            1
            for group in groups
            for _row, tier in group.with_tiers()[1:]
            if tier == "full"
        )
        fx_count = sum(
            1
            for group in groups
            for _row, tier in group.with_tiers()[1:]
            if tier == "fx-only"
        )
        duplicate_rows = sum(len(group.others) for group in groups)

        if not groups:
            print("no duplicates: empty library (no duplicate groups)")
            print("0 group(s), 0 duplicate row(s), 0 full, 0 fx-only")
            return 0

        for group in groups:
            rows = [group.best, *group.others]
            names = library.display_names(rows)
            best_name = names[group.best.id]
            stars = vfav.rating_cell(group.best.rating)
            fav = "\u2665" if group.best.favourite else ""
            print(f"group: sound digest {group.digest[:12]}")
            print(f"  best  {group.best.id}  {best_name}  {stars}  {fav}".rstrip())
            for row, tier in group.with_tiers()[1:]:
                text = _DUPE_TEXT[tier]
                if tier == "full" and row.name != group.best.name:
                    text += "; names differ"
                print(f"  {row.id}  {row.name}  {text}")

        if discard_full or discard_sound:
            for group in groups:
                for row, tier in group.with_tiers()[1:]:
                    if not (discard_sound or (discard_full and tier == "full")):
                        continue
                    library.discard(row.id, merge_into=group.best.id)
                    print(f"  discarded row {row.id}, merged into {group.best.id}")

        print(
            f"{len(groups)} group(s), {duplicate_rows} duplicate row(s), "
            f"{full_count} full, {fx_count} fx-only"
        )
    return 0


def _db_capture_banks(args) -> list[str]:
    """Which banks a capture will read: the named one, or A then C.

    Bank G is refused before any read. It cannot be dumped at all, so asking
    the device for it would be inventing a request the instrument does not
    offer; the refusal is named here as well as in ``read_bank_dump``.
    """
    bank_id = getattr(args, "bank", None)
    if bank_id is None:
        return ["A", "C"]
    if bank_id == "G":
        raise SystemExit(
            "error: Bank G is read-only General MIDI with no dump request; "
            "it is never captured"
        )
    if bank_id not in ("A", "C"):
        raise SystemExit(f"error: capture banks are A and C, not {bank_id!r}")
    return [bank_id]


def _db_capture_annotations(
    args, bank_ids: list[str]
) -> dict[tuple[str, int], fav.Favorite]:
    """The banks' favourite entries, read once before the device sweep.

    Capture copies each slot's favourite, rating, tags and note into the row
    it inserts; it does not link the two stores. A ``--demo`` run with no
    explicit ``--favorites`` does not open the user's store at all -- the
    demo's names are invented and must not be looked up as if they were real.
    An absent store is not created just to find nothing in it.
    """
    if getattr(args, "demo", False) and getattr(args, "favorites", None) is None:
        return {}
    path = getattr(args, "favorites", None) or fav.default_path()
    if path != ":memory:" and not os.path.exists(path):
        return {}
    favorites = fav.Favorites(path)
    try:
        found: dict[tuple[str, int], fav.Favorite] = {}
        for bank_id in bank_ids:
            for slot in favorites.keys_for_bank(bank_id):
                entry = favorites.get(bank_id, slot)
                if entry is not None:
                    found[(bank_id, slot)] = entry
        return found
    finally:
        favorites.close()


def _cmd_db_capture(device, args) -> int:
    """Read whole banks off the unit into the library. **A read, not a write.**

    There is no per-slot request: one bank dump gives all 100 records, and a
    refused dump (the known intermittent "data format error" included) is
    named for the bank as a whole. The other bank is still read, and the exit
    status says that something failed. Bank G is never asked for.

    The duplicate policy is ``db-import``'s. A favourite slot carries its
    annotations into the new row as a one-time copy; a duplicate that is
    skipped keeps its original row and annotations untouched.
    """
    bank_ids = _db_capture_banks(args)
    policy = getattr(args, "dupe_policy", None) or "warn"
    annotations = _db_capture_annotations(args, bank_ids)
    failed: list[str] = []
    inserted = skipped_full = skipped_fx = warned = 0
    with _library_store(args) as library:
        for bank_id in bank_ids:
            label = f"device {bank_id}"
            kind = "program" if bank_id == "A" else "combination"
            try:
                dump = device.read_bank_dump(bank_id)
            except Exception as exc:
                # A refused dump leaves no invented bytes behind. Name the
                # bank and keep going: the two reads are independent.
                message = f"cannot read {label}: {exc}"
                failed.append(message)
                print(f"error: {message}", file=sys.stderr)
                continue
            records = list(dump.records)
            print(f"{label}: {len(records)} {kind}(s) to capture")
            for slot, record in enumerate(records):
                name = m.decode_name(record[: m.NAME_LEN])
                matches = (
                    [] if policy == "bypass" else library.find_matches(record, kind)
                )
                skipped = _db_skip(matches, policy)
                if skipped is not None:
                    if skipped.tier == "full":
                        skipped_full += 1
                    else:
                        skipped_fx += 1
                    print(
                        f"  {label} {slot:03d}  {name}  -> skip: "
                        f"{_DUPE_TEXT[skipped.tier]} of row {skipped.row.id} "
                        f'"{skipped.row.name}"'
                    )
                    continue
                if policy == "warn":
                    for match in matches:
                        _db_warning(slot, name, match)
                        warned += 1
                entry = annotations.get((bank_id, slot))
                row_id = library.insert_record(
                    bytes(record),
                    kind=kind,
                    source_kind="device",
                    source_path="",
                    source_slot=slot,
                    source_label=label,
                    favourite=entry is not None,
                    rating=0 if entry is None else entry.rating,
                    tags="" if entry is None else entry.tags,
                    note="" if entry is None else entry.note,
                )
                inserted += 1
                print(f"  {label} {slot:03d}  {name}  -> row {row_id}")
        held = library.count()
    print(
        f"\ndevice: inserted {inserted}, skipped {skipped_full} full "
        f"duplicate(s), skipped {skipped_fx} same-sound hit(s), "
        f"{warned} duplicate warning(s)"
    )
    if failed:
        print(f"failed bank(s): {len(failed)}; see the named error line(s) above")
    print(f"library now holds {held} record(s)")
    return 1 if failed else 0


def _build_source_bank(rows, kind: str) -> sysex.SourceBank:
    function = (
        m.Function.PROGRAM_DUMP
        if kind == "program"
        else m.Function.COMBINATION_PARAMETER_DUMP
    )
    records = tuple(
        sysex.LibraryRecord(
            function=function,
            kind=kind,
            slot=None,
            record=bytes(row.record),
            source=row.name,
        )
        for row in rows
    )
    return sysex.SourceBank(
        index=0, kind=kind, label="library selection", records=records
    )


def _cmd_db_send(device, args) -> int:  # noqa: C901, PLR0912, PLR0915
    append = bool(getattr(args, "append", False))
    program_tokens = list(getattr(args, "program", None) or [])
    combination_tokens = list(getattr(args, "combination", None) or [])

    parsed_programs: list[tuple[int, int]] = []
    for token in program_tokens:
        if "=" not in token:
            raise ValueError(f"--program wants ID=DST, got {token!r}")
        left, _, right = token.partition("=")
        try:
            src_id = int(left)
        except ValueError as exc:
            raise ValueError(f"--program id {left!r} is not a number") from exc
        try:
            dst = int(right)
        except ValueError as exc:
            raise ValueError(
                f"--program destination {right!r} is not a number"
            ) from exc
        if not 0 <= dst <= 99:
            raise ValueError(f"destination slot is 0-99, got {dst}")
        parsed_programs.append((src_id, dst))

    parsed_combinations: list[tuple[int, int]] = []
    for token in combination_tokens:
        if "=" not in token:
            raise ValueError(f"--combination wants ID=DST, got {token!r}")
        left, _, right = token.partition("=")
        try:
            src_id = int(left)
        except ValueError as exc:
            raise ValueError(f"--combination id {left!r} is not a number") from exc
        try:
            dst = int(right)
        except ValueError as exc:
            raise ValueError(
                f"--combination destination {right!r} is not a number"
            ) from exc
        if not 0 <= dst <= 99:
            raise ValueError(f"destination slot is 0-99, got {dst}")
        parsed_combinations.append((src_id, dst))

    if append and (parsed_programs or parsed_combinations):
        raise ValueError("--append cannot be combined with --program/--combination")
    if getattr(args, "cut", False) and not append:
        raise ValueError("--cut only means something with --append")
    if not append and not parsed_programs and not parsed_combinations:
        raise ValueError("nothing selected; nothing sent")

    at_least = (
        None
        if getattr(args, "rating_at_least", None) is None
        else _rating_stars(args.rating_at_least, "--rating-at-least")
    )
    exactly = (
        None
        if getattr(args, "rating_exactly", None) is None
        else _rating_stars(args.rating_exactly, "--rating-exactly")
    )
    try:
        fav_choice = _favourite_choice(args)
    except ValueError as exc:
        raise SystemExit(f"error: {exc}") from None

    kind_filter = getattr(args, "kind", None)
    search = getattr(args, "search", None)
    dry_run = bool(getattr(args, "dry_run", False))

    with _library_store(args, create=not dry_run) as library:
        all_rows = library.list_records(order="id", inactive=False)
        filtered_rows = library.list_records(
            kind=kind_filter,
            search=search,
            favourites=fav_choice,
            rating_equal=exactly,
            rating_at_least=at_least,
            order="id",
            inactive=False,
        )
        all_by_id = {row.id: row for row in all_rows}
        any_filter = (
            search is not None
            or fav_choice is not None
            or at_least is not None
            or exactly is not None
            or kind_filter is not None
        )
        candidate_rows = filtered_rows if any_filter else all_rows

        if append and not candidate_rows:
            raise ValueError("nothing selected; nothing sent")

        by_kind: dict[str, list] = {}
        for row in candidate_rows:
            by_kind.setdefault(row.kind, []).append(row)

        banks_list: list[sysex.SourceBank] = []
        id_to_index_by_kind: dict[str, dict[int, int]] = {}
        for kind in ("program", "combination"):
            rows_k = by_kind.get(kind, [])
            if not rows_k:
                continue
            banks_list.append(_build_source_bank(rows_k, kind))
            id_to_index_by_kind[kind] = {
                row.id: index for index, row in enumerate(rows_k)
            }

        if append:
            # duplicate targets are not applicable; plan_append handles slots
            # The landing slots cannot be planned without reading the unit,
            # so an unarmed append is refused before any device is built --
            # the same guard _cmd_import puts in front of its append branch.
            if not dry_run and not (
                getattr(args, "allow_write", False) and getattr(args, "yes", False)
            ):
                print(f"library: {len(candidate_rows)} record(s) selected")
                print("append needs the destination bank; pass --allow-write and --yes")
                return 0
            if dry_run and device is None:
                print(f"library: {len(candidate_rows)} record(s) selected")
                print("dry run: no device access")
                return 0
            if device is None:
                device = _build_device(args)
            dest_records: dict[str, Sequence[bytes]] = {}
            for bank in banks_list:
                dest_id = importing.destination_bank(bank.kind)
                if dest_id not in dest_records:
                    dest_records[dest_id] = _read_dest_records(device, dest_id)
            library_obj = sysex.Library(
                banks=tuple(banks_list),
                global_payload=None,
                multi_setup=None,
                multi_exp=None,
                foreign=0,
                skipped=0,
            )
            try:
                plan = importing.plan_append(
                    library_obj, dest_records, cut=getattr(args, "cut", False)
                )
            except ValueError as exc:
                raise ValueError(str(exc)) from exc
            for note in getattr(plan, "skipped", ()):
                print(f"note: {note}", file=sys.stderr)
        else:
            token_map = {
                "program": parsed_programs,
                "combination": parsed_combinations,
            }
            # validate ids against filters
            for kind, tokens in token_map.items():
                for src_id, _dst in tokens:
                    if src_id not in all_by_id:
                        raise ValueError(f"no library record with id {src_id}")
                    row = all_by_id[src_id]
                    if row.kind != kind:
                        raise ValueError(f"id {src_id} is a {row.kind}, not a {kind}")
                    if src_id not in id_to_index_by_kind.get(kind, {}):
                        raise ValueError(
                            f"id {src_id} does not match the selection filters"
                        )
            # duplicate target check per kind
            for _kind, tokens in token_map.items():
                seen_dsts: set[int] = set()
                for _src_id, dst in tokens:
                    if dst in seen_dsts:
                        raise ValueError(f"duplicate target {dst}")
                    seen_dsts.add(dst)

            plan_steps: list = []
            for kind in ("program", "combination"):
                tokens = token_map[kind]
                if not tokens:
                    continue
                bank = next(b for b in banks_list if b.kind == kind)
                id_to_index = id_to_index_by_kind[kind]
                pairs = [(id_to_index[src_id], dst) for src_id, dst in tokens]
                try:
                    sub_plan = importing.plan_selected(bank, pairs)
                except ValueError as exc:
                    raise ValueError(str(exc)) from exc
                plan_steps.extend(sub_plan.steps)
            plan = importing.ImportPlan(
                steps=tuple(plan_steps), skipped=(), overwrites=()
            )

        if not plan.steps:
            raise ValueError("nothing selected; nothing sent")

        if dry_run:
            print(f"library: {len(candidate_rows)} record(s) selected")
            print(plan.summary())
            for step in plan.steps:
                print(f"  {step.kind} {step.target:02d} <- {step.source_label}")
            _print_overwrites(plan)
            return 0

        if not (getattr(args, "allow_write", False) and getattr(args, "yes", False)):
            if device is not None:
                plan = _fill_old_names(plan, device)
                plan = _add_combination_warnings(plan, device)
            print(plan.summary())
            _print_warnings(plan)
            _print_overwrites(plan)
            print("pass --allow-write and --yes to write")
            return 0

        if device is None:
            device = _build_device(args)

        plan = _fill_old_names(plan, device)
        plan = _add_combination_warnings(plan, device)
        _print_warnings(plan)

        dest_ids = {importing.destination_bank(s.kind) for s in plan.steps}
        backups: dict[str, str] = {}
        for d in dest_ids:
            backups[d] = writeflow.backup_bank(device, d)

        total = len(plan.steps)
        for i, step in enumerate(plan.steps, start=1):
            dest_id = importing.destination_bank(step.kind)
            try:
                if step.kind == "program":
                    device.write_program_record(step.record, step.target)
                else:
                    device.write_combination_record(step.record, step.target)
            except Exception as exc:
                print(
                    f"failed at step {i}/{total}: {exc}; backup at {backups[dest_id]}"
                )
                raise SystemExit(1) from None
        print(
            f"sent {total} record(s); backups: "
            + ", ".join(f"{k}={v}" for k, v in backups.items())
        )
        return 0


def _needs_device(args) -> bool:
    return args.command not in _OFFLINE


def _writes(args) -> bool:
    return False


_COMMANDS: Dict[str, Callable] = {
    "banks": _cmd_banks,
    "list": _cmd_list,
    "find": _cmd_find,
    "ports": _cmd_ports,
    "status": _cmd_status,
    "current": _cmd_current,
    "names": _cmd_names,
    "select": _cmd_select,
    "scan": _cmd_scan,
    "rename": _cmd_rename,
    "backup": _cmd_backup,
    "restore": _cmd_restore,
    "params": _cmd_params,
    "set": _cmd_set,
    "mode": _cmd_mode,
    "multi": _cmd_multi,
    "set-multi": _cmd_set_multi,
    "fx": _cmd_fx,
    "set-fx": _cmd_set_fx,
    "export": _cmd_export,
    "backup-full": _cmd_backup_full,
    "init-bank": _cmd_init_bank,
    "import": _cmd_import,
    "restore-full": _cmd_restore_full,
    "db-import": _cmd_db_import,
    "db-list": _cmd_db_list,
    "db-fav": _cmd_db_fav,
    "db-rate": _cmd_db_rate,
    "db-tag": _cmd_db_tag,
    "db-note": _cmd_db_note,
    "db-dedupe": _cmd_db_dedupe,
    "db-capture": _cmd_db_capture,
    "db-send": _cmd_db_send,
}

_OFFLINE = {
    "banks",
    "list",
    "find",
    "ports",
    "db-import",
    "db-list",
    "db-fav",
    "db-rate",
    "db-tag",
    "db-note",
    "db-dedupe",
}


def _add_fx_parsers(sub) -> None:
    sp = sub.add_parser("fx", help="show effect parameters")
    sp.add_argument("bank", choices=banks.bank_ids())
    sp.add_argument("number", type=int)
    sp = sub.add_parser("set-fx", help="set an effect parameter")
    sp.add_argument("bank", choices=banks.bank_ids())
    sp.add_argument("number", type=int)
    sp.add_argument("effect", type=int)
    sp.add_argument("parameter", type=int)
    sp.add_argument("value", type=int)


def build_parser() -> argparse.ArgumentParser:  # noqa: PLR0915
    parser = cli.make_parser(
        prog="x5cli",
        description="Browse a Korg X5D/X5DR's sounds.",
        distribution="x5ded",
        epilog=build_epilog(),
    )
    # favorites=False: nothing in x5cli reads the favourites database, and a
    # flag that is accepted and then ignored teaches the user that a flag can
    # lie -- worse than no flag (docs/UX-SPEC.md section 2). config=True,
    # because x5cli does read it: X5Bridge.connect() and the --port path both
    # take the remembered port and channel from there.
    cli.add_common_arguments(
        parser,
        port=True,
        scan=True,
        recv_port=True,
        channel=True,
        device_channel=True,
        catalog=True,
        config=True,
        favorites=False,
        allow_write=True,
    )
    # Replace the --config help text to use the real default path
    from x5 import config as cfg

    cfg.apply_config_help(parser, tool="x5ded")
    parser.add_argument(
        "--live-names",
        "--live",
        dest="live_names",
        default=None,
        help=(
            "cache of names read off the unit "
            f"(default: {livenames.default_path()}; safe to delete)"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("banks", help="the bank table (no unit needed)")
    sp = sub.add_parser("list", help="one bank's programs (no unit needed)")
    sp.add_argument("bank", choices=banks.bank_ids())
    sp = sub.add_parser("find", help="search names (no unit needed)")
    sp.add_argument("name")
    sub.add_parser("ports", help="MIDI ports on this host")
    sub.add_parser("status", help="ask the unit who it is")
    sub.add_parser("current", help="the program the unit is on (silent)")
    sp = sub.add_parser("names", help="read a bank's names off the unit (silent)")
    sp.add_argument("bank", choices=["A", "C"])
    sub.add_parser("scan", help="read every dumpable bank's names (silent)")
    sp = sub.add_parser("select", help="select a program ON THE UNIT")
    sp.add_argument("bank", choices=banks.bank_ids())
    sp.add_argument("pc", type=int)
    sp = sub.add_parser("rename", help="rename a program or combination ON THE UNIT")
    sp.add_argument("bank", choices=banks.bank_ids())
    sp.add_argument("number", type=int)
    sp.add_argument("--name", required=True)
    sp = sub.add_parser("backup", help="backup a bank or slot")
    sp.add_argument("bank", choices=banks.bank_ids())
    sp.add_argument("number", nargs="?", type=int)
    sp = sub.add_parser("restore", help="restore from backup")
    sp.add_argument("path")
    sp = sub.add_parser("params", help="show program parameters")
    sp.add_argument("bank", choices=banks.bank_ids())
    sp.add_argument("number", type=int)
    sp.add_argument("--param", type=int)
    sp = sub.add_parser("set", help="set a program parameter")
    sp.add_argument("bank", choices=banks.bank_ids())
    sp.add_argument("number", type=int)
    sp.add_argument("parameter", type=int)
    sp.add_argument("value", type=int)
    sp = sub.add_parser("mode", help="switch operating mode")
    sp.add_argument("mode", choices=["combi", "pro", "multi"])
    sub.add_parser("multi", help="show Multi setup")
    sp = sub.add_parser("set-multi", help="set a Multi parameter")
    sp.add_argument("part", type=int)
    sp.add_argument(
        "field",
        choices=[
            "level",
            "pan",
            "transpose",
            "detune",
            "send-c",
            "send-d",
            "pitch-bend",
            "channel",
            "switch",
        ],
    )
    sp.add_argument("value", type=int)
    sp = sub.add_parser("export", help="export programs/combinations to a .syx file")
    sp.add_argument("--file", default=None, help="output .syx file path")
    sp.add_argument(
        "--overwrite", action="store_true", help="overwrite an existing file"
    )
    sp.add_argument(
        "--favorites",
        default=None,
        help=f"favourites database (default: {fav.default_path()})",
    )
    exp = sp.add_subparsers(dest="export_mode", required=True)
    sp_fav = exp.add_parser("favourites", help="export active A/C favourites")
    sp_fav.add_argument("--file", required=True, help="output .syx file path")
    sp_fav.add_argument(
        "--overwrite",
        action="store_true",
        default=argparse.SUPPRESS,
        help="overwrite an existing file",
    )
    sp_fav.add_argument(
        "--favorites",
        default=argparse.SUPPRESS,
        help=f"favourites database (default: {fav.default_path()})",
    )
    sp_sel = exp.add_parser("selected", help="export selected A/C slots")
    sp_sel.add_argument("targets", nargs="+", help="BANK PC pairs, e.g. A 0 C 12")
    sp_sel.add_argument("--file", required=True, help="output .syx file path")
    sp_sel.add_argument(
        "--overwrite",
        action="store_true",
        default=argparse.SUPPRESS,
        help="overwrite an existing file",
    )
    sp_bank = exp.add_parser("bank", help="export a full A or C bank")
    sp_bank.add_argument("bank", choices=["A", "C"])
    sp_bank.add_argument("--file", required=True, help="output .syx file path")
    sp_bank.add_argument(
        "--overwrite",
        action="store_true",
        default=argparse.SUPPRESS,
        help="overwrite an existing file",
    )
    sp_init = sub.add_parser(
        "init-bank", help="initialise Bank A or Combination from its Init template"
    )
    sp_init.add_argument(
        "--bank", choices=["A", "C"], default="A", help="bank to initialise"
    )
    sp_init.add_argument(
        "--template-file", default=None, help="read the Init template from a .syx/.sqs"
    )
    sp_init.add_argument(
        "--template-slot", type=int, default=None, help="slot in the chosen bank"
    )
    sp_init.add_argument("--allow-write", action="store_true", default=False)
    sp_init.add_argument("--yes", action="store_true", default=False)
    sp_bf = sub.add_parser(
        "backup-full", help="back up the whole unit into one .syx file"
    )
    sp_bf.add_argument("--file", required=True, help="output .syx file path")
    sp_bf.add_argument(
        "--overwrite", action="store_true", help="overwrite an existing file"
    )
    # import
    sp_imp = sub.add_parser("import", help="import records from a .syx/.sqs file")
    sp_imp.add_argument("file", help="input .syx/.sqs file")
    sp_imp.add_argument(
        "--list", action="store_true", help="list source banks and exit"
    )
    sp_imp.add_argument("--dry-run", action="store_true", help="parse and plan only")
    sp_imp.add_argument(
        "--bank-index", type=int, default=None, help="source bank index"
    )
    sp_imp.add_argument(
        "--programs",
        choices=["none", "keep", "free"],
        default="none",
        help="for Combination imports: also import referenced Bank A programs",
    )
    sp_imp.add_argument(
        "--program-bank-index",
        type=int,
        default=None,
        help="source program bank index used by --programs",
    )
    sp_imp.add_argument(
        "--selected", nargs="+", default=None, help="selected records, e.g. A:0=5"
    )
    sp_imp.add_argument("--append", action="store_true", help="append to free slots")
    sp_imp.add_argument(
        "--bank", choices=["A", "C"], default=None, help="destination bank filter"
    )
    sp_imp.add_argument(
        "--cut", action="store_true", help="cut extra records when appending"
    )
    sp_imp.add_argument("--allow-write", action="store_true", default=False)
    sp_imp.add_argument("--yes", action="store_true", default=False)

    sp_rf = sub.add_parser("restore-full", help="restore a full backup .syx")
    sp_rf.add_argument("file", help="input .syx file")
    sp_rf.add_argument("--allow-write", action="store_true", default=False)
    sp_rf.add_argument("--yes", action="store_true", default=False)

    # db-import
    sp_dbimp = sub.add_parser(
        "db-import",
        help="import records from a .syx/.sqs file into the sysex library (offline)",
    )
    sp_dbimp.add_argument("files", nargs="+", metavar="FILE")
    sp_dbimp.add_argument(
        "--bank-index", "--bank", type=int, default=None, help="source bank index"
    )
    policy = sp_dbimp.add_mutually_exclusive_group()
    policy.add_argument(
        "--no-dupe-check",
        dest="dupe_policy",
        action="store_const",
        const="bypass",
        help="insert every record, with no duplicate check or warning",
    )
    policy.add_argument(
        "--discard-full",
        dest="dupe_policy",
        action="store_const",
        const="discard-full",
        help="silently skip 100%% duplicates (sound and FX identical)",
    )
    policy.add_argument(
        "--discard-sound",
        dest="dupe_policy",
        action="store_const",
        const="discard-sound",
        help="silently skip every same-sound hit, FX differences included",
    )
    sp_dbimp.add_argument("--dry-run", action="store_true", default=False)
    sp_dbimp.add_argument(
        "--db", default=None, help=f"library database (default: {syxdb.default_path()})"
    )

    # db-list
    sp_dblist = sub.add_parser(
        "db-list", help="list or search the sysex library (offline)"
    )
    sp_dblist.add_argument("--search", default=None, metavar="RE")
    sp_dblist.add_argument("--kind", choices=["program", "combination"], default=None)
    sp_dblist.add_argument("--favs", action="store_true", default=False)
    sp_dblist.add_argument(
        "--non-favs", dest="non_favs", action="store_true", default=False
    )
    sp_dblist.add_argument("--rating-at-least", type=int, default=None, metavar="0-5")
    sp_dblist.add_argument("--rating-exactly", type=int, default=None, metavar="0-5")
    sp_dblist.add_argument(
        "--order", default="id", choices=["id", "name", "rating", "added"]
    )
    sp_dblist.add_argument("--inactive", action="store_true", default=False)
    sp_dblist.add_argument(
        "--db", default=None, help=f"library database (default: {syxdb.default_path()})"
    )

    # annotations
    sp = sub.add_parser(
        "db-fav", help="toggle a library row's favourite flag (offline)"
    )
    sp.add_argument("id", type=int, metavar="ID")
    sp.add_argument(
        "--db", default=None, help=f"library database (default: {syxdb.default_path()})"
    )

    sp = sub.add_parser("db-rate", help="rate a library row 0-5 (offline)")
    sp.add_argument("id", type=int, metavar="ID")
    sp.add_argument("stars", type=int, metavar="STARS")
    sp.add_argument(
        "--db", default=None, help=f"library database (default: {syxdb.default_path()})"
    )

    sp = sub.add_parser("db-tag", help="replace a library row's tags (offline)")
    sp.add_argument("id", type=int, metavar="ID")
    sp.add_argument("tags", metavar="TAGS")
    sp.add_argument(
        "--db", default=None, help=f"library database (default: {syxdb.default_path()})"
    )

    sp = sub.add_parser("db-note", help="replace a library row's note (offline)")
    sp.add_argument("id", type=int, metavar="ID")
    sp.add_argument("note", metavar="TEXT")
    sp.add_argument(
        "--db", default=None, help=f"library database (default: {syxdb.default_path()})"
    )

    # db-dedupe
    sp_dd = sub.add_parser(
        "db-dedupe",
        help="scan the sysex library for duplicate groups (offline)",
    )
    sp_dd.add_argument(
        "--report",
        action="store_true",
        default=False,
        help="list duplicate groups and change nothing (the default)",
    )
    sp_dd.add_argument(
        "--discard-full",
        action="store_true",
        default=False,
        dest="discard_full",
        help="discard full (sound and FX identical) duplicates, merging annotations",
    )
    sp_dd.add_argument(
        "--discard-sound",
        action="store_true",
        default=False,
        dest="discard_sound",
        help="discard every duplicate, FX differences included",
    )
    sp_dd.add_argument(
        "--db", default=None, help=f"library database (default: {syxdb.default_path()})"
    )

    # db-capture — a device read: no write gate, and not in _OFFLINE.
    sp_cap = sub.add_parser(
        "db-capture",
        help="read Bank A/C off the unit into the sysex library (device read)",
    )
    sp_cap.add_argument(
        "--bank",
        choices=["A", "C"],
        default=None,
        help="bank to capture (default: both A and C)",
    )
    policy = sp_cap.add_mutually_exclusive_group()
    policy.add_argument(
        "--no-dupe-check",
        dest="dupe_policy",
        action="store_const",
        const="bypass",
        help="insert every record, with no duplicate check or warning",
    )
    policy.add_argument(
        "--discard-full",
        dest="dupe_policy",
        action="store_const",
        const="discard-full",
        help="silently skip 100%% duplicates (sound and FX identical)",
    )
    policy.add_argument(
        "--discard-sound",
        dest="dupe_policy",
        action="store_const",
        const="discard-sound",
        help="silently skip every same-sound hit, FX differences included",
    )
    sp_cap.add_argument(
        "--db", default=None, help=f"library database (default: {syxdb.default_path()})"
    )
    sp_cap.add_argument(
        "--favorites",
        default=None,
        help=(
            "favourites database to copy annotations from "
            f"(default: {fav.default_path()}; never written here)"
        ),
    )

    # db-send — a write: needs the gate unless --dry-run.
    sp_send = sub.add_parser(
        "db-send",
        help="send library records to the unit through the existing planner (write)",
    )
    sp_send.add_argument(
        "--program",
        action="append",
        default=None,
        metavar="ID=DST",
        help="send library row ID to destination slot DST (0-99); repeatable",
    )
    sp_send.add_argument(
        "--combination",
        action="append",
        default=None,
        metavar="ID=DST",
        help="send library row ID to destination slot DST (0-99); repeatable",
    )
    sp_send.add_argument(
        "--append",
        action="store_true",
        default=False,
        help="send the selected rows to trailing free slots",
    )
    sp_send.add_argument("--search", default=None, metavar="RE")
    sp_send.add_argument("--kind", choices=["program", "combination"], default=None)
    sp_send.add_argument("--favs", action="store_true", default=False)
    sp_send.add_argument(
        "--non-favs", dest="non_favs", action="store_true", default=False
    )
    sp_send.add_argument("--rating-at-least", type=int, default=None, metavar="0-5")
    sp_send.add_argument("--rating-exactly", type=int, default=None, metavar="0-5")
    sp_send.add_argument(
        "--cut", action="store_true", default=False, help="drop what does not fit"
    )
    sp_send.add_argument("--dry-run", action="store_true", default=False)
    sp_send.add_argument("--allow-write", action="store_true", default=False)
    sp_send.add_argument("--yes", action="store_true", default=False)
    sp_send.add_argument(
        "--db", default=None, help=f"library database (default: {syxdb.default_path()})"
    )

    _add_fx_parsers(sub)
    return parser


def _build_device(args):
    if args.demo:
        from x5ded.demo import DemoDevice

        return DemoDevice()
    from x5 import bridge as b
    from x5 import config as cfg

    b.install_clean_exit()
    config_path = args.config or cfg.DEFAULT_PATH
    # Only touch the per-tool cache when the user did not name a file: an
    # explicit --config is theirs, and migrating the default behind it would
    # be a surprise.
    if args.config is None:
        cfg.migrate_legacy_config("x5ded")
        import os

        os.makedirs(cfg.config_dir("x5ded"), exist_ok=True)
    if args.port:
        remembered = cfg.load_channel(config_path)
        return b.X5Bridge.open(
            args.port,
            recv_port=args.recv_port,
            channel=(
                (args.device_channel - 1)
                if args.device_channel
                else (remembered if remembered is not None else 0)
            ),
        )
    # connect(), not autodetect(): with a port on file this is one Identity
    # Request to it. Sweeping every port on every `x5cli status` is the
    # thing rxved stopped doing, for the reasons in X5Bridge.connect.
    return b.X5Bridge.connect(
        config_path=config_path,
        channel=(args.device_channel - 1) if args.device_channel else None,
        scan=args.scan,
        on_try=lambda name: print(f"  probing {name}...", file=sys.stderr),
    )


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    handler = _COMMANDS[args.command]
    # Both channels, both named the family's way: --channel is the one a
    # program change goes out on, --device-channel the unit's own base.
    cli.validate_common(args)

    offline_import = args.command == "import" and (
        getattr(args, "list", False)
        or getattr(args, "dry_run", False)
        or not (getattr(args, "allow_write", False) and getattr(args, "yes", False))
    )
    offline_restore = args.command == "restore-full" and not (
        getattr(args, "allow_write", False) and getattr(args, "yes", False)
    )
    offline_db_send = args.command == "db-send" and (
        getattr(args, "dry_run", False)
        or not (getattr(args, "allow_write", False) and getattr(args, "yes", False))
    )
    if args.command in _OFFLINE or offline_import or offline_restore or offline_db_send:
        try:
            handler(None, args)
        except (LookupError, ValueError, OSError) as exc:
            sys.exit(f"error: {exc}")
        return 0

    try:
        device = _build_device(args)
    except Exception as exc:
        sys.exit(f"error: {exc}")
    try:
        # A handler that reports a partial failure returns a non-zero status;
        # every other device command returns None and keeps the usual zero.
        code = handler(device, args)
    except (LookupError, TimeoutError, ValueError, RuntimeError, OSError) as exc:
        sys.exit(f"error: {exc}")
    finally:
        device.close()
    return code or 0


if __name__ == "__main__":
    raise SystemExit(main())
