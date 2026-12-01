# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# x5ded is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 2 of the License, or (at your option) any later
# version.

"""The sound mask: name region plus the common effect block.

The mask is two runs derived from the modules that own the bytes -- the name
from :mod:`x5.messages` and the effect block from :mod:`x5.effects` -- and
nothing else. These tests pin the geometry, walk every set bit, and prove
that a byte's visibility to :func:`vinsynlib.syxdb.sound_digest` is exactly
its membership in the mask. The FX block is the *duplicate* tier, surfaced
through :meth:`x5.codec.X5Codec.fx_bytes`; there is no remap tier, so
:func:`vinsynlib.syxdb.extra_digest` is always empty.

No real data directory, hardware or MIDI is touched.
"""

from __future__ import annotations

import pytest

from vinsynlib.syxdb import extra_digest, masked_sound, sound_digest
from x5 import dumps, effects
from x5 import messages as m
from x5.codec import X5Codec

#: Kinds exercised by every check below.
KINDS = ("program", "combination")


def _record(kind: str, name: str = "Glass Pad") -> bytes:
    """One synthetic record of ``kind`` carrying an encoded invented name."""
    size = dumps.PROGRAM_RECORD if kind == "program" else dumps.COMBINATION_RECORD
    record = bytearray((index * 7 + 3) & 0x7F for index in range(size))
    record[: m.NAME_LEN] = bytes(m.encode_name(name))
    return bytes(record)


def _flipped(record: bytes, index: int) -> bytes:
    variant = bytearray(record)
    variant[index] ^= 0x01
    return bytes(variant)


@pytest.fixture
def codec() -> X5Codec:
    return X5Codec()


class TestMaskGeometry:
    """The mask's runs are exactly the name and FX regions, with provenance."""

    @pytest.mark.parametrize("kind", KINDS)
    def test_ranges_are_name_then_fx(self, codec, kind):
        mask = codec.sound_mask(kind)
        assert mask.ranges == (
            (0, m.NAME_LEN * 8),
            (effects.block_offset(kind) * 8, effects.EFFECT_BLOCK_SIZE * 8),
        )

    def test_documented_values_with_provenance(self, codec):
        # The name is NAME_LEN bytes, i.e. 10 -- x5.messages owns it.
        assert m.NAME_LEN == 10
        # The effect block is 29 bytes -- x5.effects owns it (docs/EFFECTS.md).
        assert effects.EFFECT_BLOCK_SIZE == 29
        # Programs carry the block at offset 135, combinations at 11.
        assert effects.block_offset("program") == 135
        assert effects.block_offset("combination") == 11

    @pytest.mark.parametrize("kind", KINDS)
    def test_bits_equal_union_of_both_runs(self, codec, kind):
        mask = codec.sound_mask(kind)
        expected = set(range(0, m.NAME_LEN * 8)) | set(
            range(
                effects.block_offset(kind) * 8,
                effects.block_offset(kind) * 8 + effects.EFFECT_BLOCK_SIZE * 8,
            )
        )
        assert set(mask.bits()) == expected

    @pytest.mark.parametrize("kind", KINDS)
    def test_extra_mask_is_none(self, codec, kind):
        assert codec.extra_mask(kind) is None


class TestMaskedSoundClearsBits:
    """Every set bit is cleared; every other bit survives."""

    @pytest.mark.parametrize("kind", KINDS)
    def test_all_set_bits_cleared(self, codec, kind):
        # A record of all ones makes every bit's fate observable.
        size = dumps.PROGRAM_RECORD if kind == "program" else dumps.COMBINATION_RECORD
        record = bytes([0xFF] * size)
        masked = masked_sound(record, kind, codec)
        for bit in codec.sound_mask(kind).bits():
            assert not (masked[bit >> 3] & (1 << (bit & 7))), (kind, bit)
        for bit in range(size * 8):
            if bit not in set(codec.sound_mask(kind).bits()):
                assert masked[bit >> 3] & (1 << (bit & 7)), (kind, bit)

    @pytest.mark.parametrize("kind", KINDS)
    def test_non_mask_bytes_unchanged(self, codec, kind):
        record = _record(kind)
        masked = masked_sound(record, kind, codec)
        for index in range(len(record)):
            if index not in _masked_byte_indexes(kind):
                assert masked[index] == record[index]


def _masked_byte_indexes(kind: str) -> set[int]:
    name = set(range(0, m.NAME_LEN))
    start = effects.block_offset(kind)
    effect = set(range(start, start + effects.EFFECT_BLOCK_SIZE))
    return name | effect


class TestFlipSemantics:
    """Name and FX flips are invisible; a sound flip is not."""

    @pytest.mark.parametrize("kind", KINDS)
    def test_flipping_a_name_byte_leaves_sound_digest(self, codec, kind):
        base = _record(kind)
        digest = sound_digest(base, kind, codec)
        for index in range(m.NAME_LEN):
            flipped = _flipped(base, index)
            assert sound_digest(flipped, kind, codec) == digest, (kind, index)

    @pytest.mark.parametrize("kind", KINDS)
    def test_flipping_an_fx_byte_leaves_sound_digest_but_changes_fx_bytes(
        self, codec, kind
    ):
        base = _record(kind)
        digest = sound_digest(base, kind, codec)
        start = effects.block_offset(kind)
        for index in range(start, start + effects.EFFECT_BLOCK_SIZE):
            flipped = _flipped(base, index)
            assert sound_digest(flipped, kind, codec) == digest, (kind, index)
            assert codec.fx_bytes(flipped, kind) != codec.fx_bytes(base, kind)

    @pytest.mark.parametrize("kind", KINDS)
    def test_flipping_a_sound_byte_changes_sound_digest(self, codec, kind):
        base = _record(kind)
        # Byte 10 sits outside both masked regions in both kinds.
        sound_byte = 10
        assert sound_byte not in _masked_byte_indexes(kind)
        assert sound_digest(_flipped(base, sound_byte), kind, codec) != sound_digest(
            base, kind, codec
        )


class TestGoldenReproduction:
    """The library reproduces every digest the pre-cutover store wrote."""

    def test_goldens_reproduced(self, codec):
        from tests.test_codec_digest_golden import _ROWS

        for _row_id, kind, record, _name, sound, _full in _ROWS:
            assert sound_digest(record, kind, codec) == sound
            offset = effects.block_offset(kind)
            expected = record[offset : offset + effects.EFFECT_BLOCK_SIZE]
            assert codec.fx_bytes(record, kind) == expected


class TestExtraTier:
    """There is no remap tier: extra_digest is empty and extra_mask None."""

    @pytest.mark.parametrize("kind", KINDS)
    def test_extra_digest_is_empty(self, codec, kind):
        record = _record(kind)
        assert extra_digest(record, kind, codec) == ""

    @pytest.mark.parametrize("kind", KINDS)
    def test_extra_mask_is_none(self, codec, kind):
        assert codec.extra_mask(kind) is None
