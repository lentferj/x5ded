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

"""The library's sound fingerprint: the name and effect-block mask.

The duplicate checker's spine is that two records differing only in their
name or their effect settings are the same sound. These tests derive the mask
from :mod:`x5.messages` and :mod:`x5.effects` rather than from the offsets the
specification prints, pin the two regions, and then walk every byte of both
kinds, proving that exactly the masked bytes are invisible to
:func:`x5.syxdb.sound_digest`.

The store round-trip at the end shows the same contract through a real
library: a rename keeps the sound group, an FX-only change does too but leaves
different :func:`x5.syxdb.fx_bytes`, and a program and a combination never
group. Every database path comes from ``tmp_path``, and every name is
invented; none is Korg's.
"""

from __future__ import annotations

import hashlib

import pytest

from x5 import dumps, effects, syxdb
from x5 import messages as m
from x5.syxdb import SyxLibrary

#: A ten-character invented name, long enough to fill the name field.
NAME = "Glass Pad"

#: Names used to show that a rename is invisible to the sound fingerprint.
OTHER_NAMES = ("Amber Keys", "Quiet Bell", "  Copper")

KINDS = (syxdb.PROGRAM, syxdb.COMBINATION)


def _record(name: str = NAME, seed: int = 0, kind: str = syxdb.PROGRAM) -> bytes:
    """One synthetic record of ``kind`` carrying a real encoded name."""
    size = dumps.PROGRAM_RECORD if kind == syxdb.PROGRAM else dumps.COMBINATION_RECORD
    record = bytearray((index * 7 + 3 + seed) & 0x7F for index in range(size))
    record[: m.NAME_LEN] = bytes(m.encode_name(name))
    return bytes(record)


def _flipped(record: bytes, index: int) -> bytes:
    """A copy of ``record`` with one byte's low bit toggled."""
    variant = bytearray(record)
    variant[index] ^= 0x01
    return bytes(variant)


def _regions(kind: str) -> tuple[range, range]:
    """The name and effect-block byte ranges, derived as the spec says."""
    name = range(syxdb.NAME_MASK_START, syxdb.NAME_MASK_START + syxdb.NAME_MASK_BYTES)
    start = effects.block_offset(kind)
    effect = range(start, start + effects.EFFECT_BLOCK_SIZE)
    return name, effect


def _masked_indexes(kind: str) -> set[int]:
    """Every byte index the sound fingerprint must ignore for ``kind``."""
    name, effect = _regions(kind)
    return set(name) | set(effect)


def _insert(library: SyxLibrary, record: bytes, *, kind: str = syxdb.PROGRAM) -> int:
    """Insert one record with the provenance every caller must supply."""
    return library.insert_record(
        record,
        kind=kind,
        source_kind="syx",
        source_path="fixtures/fingerprint.syx",
        source_slot=0,
        source_label="bank 1",
    )


class TestMaskDerivation:
    """The mask is the owning modules' geometry, not a copied-offset guess."""

    def test_the_name_mask_comes_from_messages(self):
        assert syxdb.NAME_MASK_START == 0
        assert syxdb.NAME_MASK_BYTES == m.NAME_LEN
        # The same field dumps.program_name reads, for both kinds.
        assert dumps.program_name(_record("Amber Keys")) == "Amber Keys"
        assert (
            dumps.program_name(_record("Quiet Bell", kind=syxdb.COMBINATION))
            == "Quiet Bell"
        )

    def test_the_effect_mask_comes_from_effects(self):
        for kind in KINDS:
            record = _record(kind=kind)
            assert len(syxdb.fx_bytes(record, kind)) == effects.EFFECT_BLOCK_SIZE

        assert effects.EFFECT_BLOCK_SIZE == 29

    def test_the_combination_effect_block_never_overlaps_the_name(self):
        name, effect = _regions(syxdb.COMBINATION)

        assert set(name).isdisjoint(effect)
        assert effect.start >= name.stop

    def test_the_program_effect_block_never_overlaps_the_name(self):
        name, effect = _regions(syxdb.PROGRAM)

        assert set(name).isdisjoint(effect)
        assert effect.start >= name.stop


class TestMaskedSound:
    """The masked record keeps its size and clears exactly the two regions."""

    def test_masked_sound_clears_exactly_the_two_regions(self):
        for kind in KINDS:
            record = _record(kind=kind)
            masked = syxdb.masked_sound(record, kind)
            ignored = _masked_indexes(kind)

            for index in range(len(record)):
                if index in ignored:
                    assert masked[index] == 0, (kind, index)
                else:
                    assert masked[index] == record[index], (kind, index)

    def test_masked_sound_keeps_the_record_length(self):
        for kind in KINDS:
            record = _record(kind=kind)

            assert len(syxdb.masked_sound(record, kind)) == len(record)

    def test_masked_sound_does_not_mutate_its_input(self):
        record = bytearray(_record())
        original = bytes(record)

        syxdb.masked_sound(record, syxdb.PROGRAM)

        assert record == original


class TestDigestSemantics:
    """What the sound digest sees, what the full digest sees and what FX holds."""

    def test_a_rename_leaves_the_sound_digest_alone(self):
        base = _record("Glass Pad")
        digest = syxdb.sound_digest(base, syxdb.PROGRAM)

        for name in OTHER_NAMES:
            renamed = bytearray(base)
            renamed[: m.NAME_LEN] = bytes(m.encode_name(name))

            assert syxdb.sound_digest(renamed, syxdb.PROGRAM) == digest
            assert syxdb.full_digest(renamed) != syxdb.full_digest(base)

    def test_an_fx_flip_keeps_the_sound_digest_but_changes_fx_bytes(self):
        for kind in KINDS:
            base = _record(kind=kind)
            digest = syxdb.sound_digest(base, kind)
            start = effects.block_offset(kind)

            for index in range(start, start + effects.EFFECT_BLOCK_SIZE):
                flipped = _flipped(base, index)

                assert syxdb.sound_digest(flipped, kind) == digest, (kind, index)
                assert syxdb.fx_bytes(flipped, kind) != syxdb.fx_bytes(base, kind)

    def test_a_sound_flip_changes_the_sound_digest(self):
        for kind in KINDS:
            base = _record(kind=kind)
            sound_byte = 10  # Between the name and the effect block in both kinds.
            assert sound_byte not in _masked_indexes(kind)

            assert syxdb.sound_digest(_flipped(base, sound_byte), kind) != (
                syxdb.sound_digest(base, kind)
            )

    def test_a_program_and_a_combination_never_share_a_digest(self):
        program = _record(kind=syxdb.PROGRAM)
        combination = _record(kind=syxdb.COMBINATION)

        program_digest = syxdb.sound_digest(program, syxdb.PROGRAM)
        combination_digest = syxdb.sound_digest(combination, syxdb.COMBINATION)

        assert program_digest != combination_digest
        assert (syxdb.PROGRAM, program_digest) != (
            syxdb.COMBINATION,
            combination_digest,
        )

    def test_both_digests_are_full_sha256_hexdigests(self):
        record = _record("Velvet Pad")

        assert (
            syxdb.sound_digest(record, syxdb.PROGRAM)
            == hashlib.sha256(syxdb.masked_sound(record, syxdb.PROGRAM)).hexdigest()
        )
        assert syxdb.full_digest(record) == hashlib.sha256(record).hexdigest()
        assert len(syxdb.sound_digest(record, syxdb.PROGRAM)) == 64
        assert len(syxdb.full_digest(record)) == 64

    def test_fx_bytes_is_the_effect_block_itself(self):
        for kind in KINDS:
            base = _record(kind=kind)
            start = effects.block_offset(kind)

            assert (
                syxdb.fx_bytes(base, kind)
                == base[start : start + effects.EFFECT_BLOCK_SIZE]
            )


class TestExhaustiveByteWalk:
    """Every byte of both kinds: masked means invisible, unmasked means seen."""

    def test_flipping_a_byte_changes_the_digest_exactly_when_it_is_unmasked(self):
        for kind in KINDS:
            base = _record(kind=kind)
            digest = syxdb.sound_digest(base, kind)
            ignored = _masked_indexes(kind)

            for index in range(len(base)):
                flipped_digest = syxdb.sound_digest(_flipped(base, index), kind)

                if index in ignored:
                    assert flipped_digest == digest, (kind, index)
                else:
                    assert flipped_digest != digest, (kind, index)


class TestStoredRoundTrip:
    """The same contract through a real store: the duplicate checker's spine."""

    def test_a_renamed_record_keeps_its_sound_group(self, tmp_path):
        with SyxLibrary(str(tmp_path / "library.db")) as library:
            first = _insert(library, _record("Glass Pad", seed=1))
            second = _insert(library, _record("Amber Keys", seed=1))

            rows = library.list_records()
            groups = library.duplicate_groups()

        assert rows[0].sound_digest == rows[1].sound_digest
        assert rows[0].full_digest != rows[1].full_digest
        assert len(groups) == 1
        assert {row.id for row in groups[0].others} | {groups[0].best.id} == {
            first,
            second,
        }

    def test_an_fx_flip_keeps_the_sound_group_but_changes_fx_bytes(self, tmp_path):
        base = _record("Copper Pad", seed=2)
        flipped = _flipped(base, effects.block_offset(syxdb.PROGRAM))
        with SyxLibrary(str(tmp_path / "library.db")) as library:
            _insert(library, base)
            _insert(library, flipped)

            rows = library.list_records()
            groups = library.duplicate_groups()

        assert rows[0].sound_digest == rows[1].sound_digest
        assert rows[0].full_digest != rows[1].full_digest
        assert syxdb.fx_bytes(rows[0].record, syxdb.PROGRAM) != syxdb.fx_bytes(
            rows[1].record, syxdb.PROGRAM
        )
        assert len(groups) == 1

    def test_a_program_and_a_combination_never_group(self, tmp_path):
        with SyxLibrary(str(tmp_path / "library.db")) as library:
            program = _insert(library, _record(kind=syxdb.PROGRAM))
            combination = _insert(
                library, _record(kind=syxdb.COMBINATION), kind=syxdb.COMBINATION
            )

            rows = {row.id: row for row in library.list_records()}
            groups = library.duplicate_groups()

        assert groups == []
        assert (rows[program].kind, rows[program].sound_digest) != (
            rows[combination].kind,
            rows[combination].sound_digest,
        )


class TestWrongSizedRecords:
    """The fingerprint helpers refuse a wrong-sized record like the import path."""

    @pytest.mark.parametrize(
        ("kind", "length"),
        [
            (syxdb.PROGRAM, 0),
            (syxdb.PROGRAM, dumps.PROGRAM_RECORD - 1),
            (syxdb.PROGRAM, dumps.PROGRAM_RECORD + 1),
            (syxdb.COMBINATION, dumps.COMBINATION_RECORD - 1),
            (syxdb.COMBINATION, dumps.COMBINATION_RECORD + 1),
        ],
    )
    def test_a_wrong_sized_record_is_refused(self, kind, length):
        expected = {
            syxdb.PROGRAM: dumps.PROGRAM_RECORD,
            syxdb.COMBINATION: dumps.COMBINATION_RECORD,
        }[kind]
        record = bytes(index & 0x7F for index in range(length))

        for helper in (syxdb.masked_sound, syxdb.sound_digest, syxdb.fx_bytes):
            with pytest.raises(ValueError, match=f"{expected} bytes"):
                helper(record, kind)

    def test_an_unknown_kind_is_refused(self):
        with pytest.raises(ValueError, match="unknown record kind"):
            syxdb.sound_digest(_record(), "drum")
