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

"""Parameter maps for X5D/X5DR bulk dump records.

This module provides conservative decode/encode of the four record types,
based on the Owner's Manual appendix (TABLE 1-4, NOTES 2-7) and captured
real records. Fields that cannot be verified against both sources are marked
decoded=False with neutral "raw[offset:width]" names.

Record sizes (verified from hardware dumps):
- Program:      164 bytes  (TABLE 1, NOTE 2/3)
- Combination:  136 bytes  (TABLE 2, NOTE 4/5)
- Multi 0x55:    29 bytes  (TABLE 3, NOTE 6)
- Multi 0x68:   208 bytes  (TABLE 4, NOTE 7) = 16 parts x 12 + 16 tail

The program parameter-number -> offset map is hardware-verified in
:mod:`x5.param_change`; this module is the offset/name map and stays
conservative about fields the unit has not confirmed.

Manual reference: X5DR Owner's Manual Appendix, MIDI Data Format section.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Param:
    """Description of one field in a record.

    Attributes:
        name: Human-readable name. For unknown fields, uses "raw[offset:width]".
        offset: Byte offset within the record (0-based).
        width: Number of bytes this field occupies.
        kind: Data kind -- "int" (unsigned), "enum" (named values), "bits" (bitfield),
              "bytes" (opaque byte array), "name" (ASCII, space-padded).
        minimum: Minimum value (inclusive) for int/enum kinds.
        maximum: Maximum value (inclusive) for int/enum kinds.
        decoded: True if this field is verified against the manual AND captured records.
        note: Source reference (e.g., "TABLE 1 row 00", "verified: captured record").
    """

    name: str
    offset: int
    width: int
    kind: str  # "int" | "enum" | "bits" | "bytes" | "name"
    minimum: int | None = None
    maximum: int | None = None
    decoded: bool = False
    note: str = ""


# ---------------------------------------------------------------------------
# PROGRAM PARAMETERS (164 bytes) -- TABLE 1, NOTES 2 & 3
# Verified: offset 0-9 = program name (10 ASCII chars, space-padded).
#           Per dumps.program_name and captured Bank A records.
# Unverified: offsets 10-163. TABLE 1 in the manual lists 164 parameters
#             (00..A3 hex) but the OCR scan is too garbled to reliably map
#             each parameter number to its offset/meaning/range. Marked unknown.
# ---------------------------------------------------------------------------

PROGRAM_PARAMS: tuple[Param, ...] = (
    Param(
        name="name",
        offset=0,
        width=10,
        kind="name",
        minimum=0,
        maximum=127,
        decoded=True,
        note="TABLE 1 rows 00-09; verified: dumps.program_name + captured Bank A",
    ),
    # Offsets 10-163: 154 bytes unknown. TABLE 1 lists parameters 0A..A3
    # but the OCR cannot reliably assign each to its offset/meaning/range.
    Param(
        name="raw[10:154]",
        offset=10,
        width=154,
        kind="bytes",
        decoded=False,
        note="TABLE 1 rows 0A-A3: OCR too garbled to map reliably",
    ),
)


# ---------------------------------------------------------------------------
# COMBINATION PARAMETERS (136 bytes) -- TABLE 2, NOTES 4 & 5
# Verified: offset 0-9 = combination name (10 ASCII chars, space-padded).
#           Per TABLE 2 rows 00-09 and captured Bank C records.
# Unverified: offsets 10-135. TABLE 2 shows common params (0A-27?), then
#             8 timbres x 12 bytes at 28-9F, but OCR column alignment is
#             unreliable. Marked unknown.
# ---------------------------------------------------------------------------

COMBINATION_PARAMS: tuple[Param, ...] = (
    Param(
        name="name",
        offset=0,
        width=10,
        kind="name",
        minimum=0,
        maximum=127,
        decoded=True,
        note="TABLE 2 rows 00-09; verified: captured Bank C records",
    ),
    # Offsets 10-135: 126 bytes unknown. TABLE 2 structure per manual:
    #   0A-0F: Effect params (6 bytes), 10: Reserve, 11-27: Global params,
    #   28-9F: 8 timbres x 12 bytes. But OCR row/column alignment is broken.
    Param(
        name="raw[10:126]",
        offset=10,
        width=126,
        kind="bytes",
        decoded=False,
        note="TABLE 2 rows 0A-87: OCR column alignment unreliable",
    ),
)


# ---------------------------------------------------------------------------
# MULTI 0x55 PAYLOAD (29 bytes) -- TABLE 3, NOTE 6
# Manual: "Multi parameter(Effects)(29Bytes)". The captured 0x55 record is
# 29 bytes. TABLE 3 in the manual appendix is not readable in the OCR scan.
# No fields verified. Entire payload marked unknown.
# ---------------------------------------------------------------------------

MULTI_PARAMS: tuple[Param, ...] = (
    Param(
        name="raw[0:29]",
        offset=0,
        width=29,
        kind="bytes",
        decoded=False,
        note="TABLE 3: manual appendix unreadable in OCR; no fields verified",
    ),
)


# ---------------------------------------------------------------------------
# MULTI 0x68 BODY (208 bytes) -- TABLE 4, NOTE 7
# Structure: 16 part records (12 bytes each) + 16 tail bytes.
# Verified: Each part record's byte 11 = part number (0..15), ascending.
#           Per dumps.MULTI_CHANNEL_OFFSET and captured 0x68 dump.
# Verified: Tail byte 9 (part 9) = 0x00 while others = 0x02; part 9's
#           record also differs at bytes 0,4,5. Two signals -> same part.
# Unverified: Meaning of part record bytes 0-10, and tail byte meaning.
#             TABLE 4 in manual appendix is not readable in the OCR scan.
# ---------------------------------------------------------------------------

MULTI_EXP_PARAMS: tuple[Param, ...] = (
    # Part records: 16 x 12 bytes at offsets 0..191
    # We describe one part record template; decode/encode will apply it 16x.
    # The part record fields below use per-part offsets (0-11).
    # For the full 208-byte map, we expand this in _expand_multi_exp_params().
    #
    # Part record (12 bytes):
    Param(
        name="raw[0:1]",
        offset=0,
        width=1,
        kind="int",
        minimum=0,
        maximum=255,
        decoded=False,
        note="TABLE 4: unverified; captured: 0x00 or 0x80 (part 9 only)",
    ),
    Param(
        name="raw[1:1]",
        offset=1,
        width=1,
        kind="int",
        minimum=0,
        maximum=255,
        decoded=False,
        note="TABLE 4: unverified; captured: constant 0x7F",
    ),
    Param(
        name="raw[2:2]",
        offset=2,
        width=2,
        kind="bytes",
        decoded=False,
        note="TABLE 4: unverified; captured: constant 0x00 0x00",
    ),
    Param(
        name="raw[4:1]",
        offset=4,
        width=1,
        kind="int",
        minimum=0,
        maximum=255,
        decoded=False,
        note="TABLE 4: unverified; captured: 0x0F (most), 0x1F (part 9)",
    ),
    Param(
        name="raw[5:1]",
        offset=5,
        width=1,
        kind="int",
        minimum=0,
        maximum=255,
        decoded=False,
        note="TABLE 4: unverified; captured: 0x22 (most), 0xA0 (part 9)",
    ),
    Param(
        name="raw[6:5]",
        offset=6,
        width=5,
        kind="bytes",
        decoded=False,
        note="TABLE 4: unverified; captured: constant 0x7F 0x00 0x7F 0x01 0xBF",
    ),
    Param(
        name="part.index",
        offset=11,
        width=1,
        kind="int",
        minimum=0,
        maximum=15,
        decoded=True,
        note=(
            "TABLE 4 row implied; verified: dumps.MULTI_CHANNEL_OFFSET + captured 0x68"
        ),
    ),
    # Tail: 16 bytes at offsets 192..207 (one per part)
    Param(
        name="tail[192:16]",
        offset=192,
        width=16,
        kind="bytes",
        decoded=False,
        note="TABLE 4: unverified; captured: mostly 0x02, part 9 = 0x00",
    ),
)


def _expand_multi_exp_params() -> tuple[Param, ...]:
    """Expand the 12-byte part template x16 + 16-byte tail into flat 208 params."""
    expanded: list[Param] = []
    # 16 parts x 12 bytes
    for part in range(16):
        base = part * 12
        for p in MULTI_EXP_PARAMS[:-1]:  # all except the tail param
            if p.offset < 12:  # part record field
                expanded.append(
                    Param(
                        name=f"part{part}.{p.name}",
                        offset=base + p.offset,
                        width=p.width,
                        kind=p.kind,
                        minimum=p.minimum,
                        maximum=p.maximum,
                        decoded=p.decoded,
                        note=p.note,
                    )
                )
    # Tail: 16 bytes at offset 192
    for i in range(16):
        expanded.append(
            Param(
                name=f"tail.part{i}",
                offset=192 + i,
                width=1,
                kind="int",
                minimum=0,
                maximum=127,
                decoded=False,
                note="TABLE 4: unverified; captured: mostly 0x02, part 9 = 0x00",
            )
        )
    return tuple(expanded)


# The flat 208-byte parameter map for MULTI 0x68 body
MULTI_EXP_PARAMS_FLAT: tuple[Param, ...] = _expand_multi_exp_params()


# ---------------------------------------------------------------------------
# Generic decode/encode/get/set/completeness/describe
# ---------------------------------------------------------------------------

Record = bytearray
ParamsMap = Sequence[Param]

_INT_KINDS = {"int", "enum", "bits"}


def _check_range(
    value: int, minimum: int | None, maximum: int | None, name: str
) -> None:
    if minimum is not None and value < minimum:
        raise ValueError(f"{name}: value {value} below minimum {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name}: value {value} above maximum {maximum}")


def _read_int(record: Record, offset: int, width: int) -> int:
    """Read unsigned little-endian integer (width 1-4)."""
    if width == 1:
        return record[offset]
    val = 0
    for i in range(width):
        val |= record[offset + i] << (8 * i)
    return val


def _write_int(record: Record, offset: int, width: int, value: int) -> None:
    """Write unsigned little-endian integer (width 1-4)."""
    for i in range(width):
        record[offset + i] = (value >> (8 * i)) & 0xFF


def _encode_name_field(record: Record, offset: int, width: int, value: str) -> None:
    encoded = value[:width].ljust(width)
    for i, ch in enumerate(encoded):
        code = ord(ch)
        if not 32 <= code <= 126:
            code = 32
        record[offset + i] = code


def _encode_int_field(  # noqa: PLR0913, PLR0917
    record: Record,
    offset: int,
    width: int,
    value: int,
    minimum: int | None,
    maximum: int | None,
    name: str,
) -> None:
    _check_range(value, minimum, maximum, name)
    _write_int(record, offset, width, value)


def _encode_bytes_field(
    record: Record, offset: int, width: int, value: bytes, name: str
) -> None:
    if len(value) != width:
        raise ValueError(f"{name}: expected {width} bytes, got {len(value)}")
    record[offset : offset + width] = value


def decode(record: bytes | bytearray, params: ParamsMap) -> dict[str, object]:
    """Decode a record into a dict of field names -> values.

    Unknown (decoded=False) fields are returned as raw bytes objects.
    """
    expected = sum(p.width for p in params)
    if len(record) != expected:
        raise ValueError(f"Record length {len(record)} != expected {expected}")
    rec = bytearray(record)
    out: dict[str, object] = {}
    for p in params:
        if p.width == 0:
            continue
        data = rec[p.offset : p.offset + p.width]
        if p.kind == "name":
            out[p.name] = "".join(
                chr(b) if 32 <= b <= 126 else " " for b in data
            ).rstrip()
        elif p.kind in _INT_KINDS:
            out[p.name] = _read_int(rec, p.offset, p.width)
        elif p.kind == "bytes":
            out[p.name] = bytes(data)
        else:
            out[p.name] = bytes(data)
    return out


def encode(params: ParamsMap, values: dict[str, object]) -> bytes:
    """Encode a dict of field names -> values into a new record (bytes).

    Unknown fields not present in values are zeroed. To preserve unknown bytes,
    use encode_into() with an existing record, or decode first then modify.
    """
    total_size = sum(p.width for p in params)
    rec = bytearray(total_size)
    encode_into(rec, params, values)
    return bytes(rec)


def encode_into(record: Record, params: ParamsMap, values: dict[str, object]) -> Record:
    """Encode values into an existing record (mutates record in place).

    Unknown fields not present in values are left unchanged.
    """
    for p in params:
        if p.width == 0 or p.name not in values:
            continue
        val = values[p.name]
        if p.kind == "name":
            if not isinstance(val, str):
                raise TypeError(
                    f"{p.name}: expected str for name field, got {type(val).__name__}"
                )
            _encode_name_field(record, p.offset, p.width, val)
        elif p.kind in _INT_KINDS:
            if not isinstance(val, int):
                raise TypeError(f"{p.name}: expected int, got {type(val).__name__}")
            _encode_int_field(
                record, p.offset, p.width, val, p.minimum, p.maximum, p.name
            )
        elif p.kind == "bytes":
            if not isinstance(val, (bytes, bytearray)):
                raise TypeError(f"{p.name}: expected bytes, got {type(val).__name__}")
            _encode_bytes_field(record, p.offset, p.width, val, p.name)
        else:
            raise ValueError(f"{p.name}: unknown kind {p.kind}")
    return record


def get(record: bytes | bytearray, name: str, params: ParamsMap) -> object:
    """Get a single field value from a record."""
    for p in params:
        if p.name == name:
            data = record[p.offset : p.offset + p.width]
            if p.kind == "name":
                return "".join(chr(b) if 32 <= b <= 126 else " " for b in data).rstrip()
            elif p.kind in _INT_KINDS:
                return _read_int(bytearray(data), 0, p.width)
            else:
                return bytes(data)
    raise KeyError(f"Field {name!r} not found in parameter map")


def set(record: Record, name: str, value: object, params: ParamsMap) -> None:
    """Set a single field value in a record (mutates record)."""
    for p in params:
        if p.name != name:
            continue
        if p.kind == "name":
            if not isinstance(value, str):
                raise TypeError(f"{name}: expected str, got {type(value).__name__}")
            _encode_name_field(record, p.offset, p.width, value)
        elif p.kind in _INT_KINDS:
            if not isinstance(value, int):
                raise TypeError(f"{name}: expected int, got {type(value).__name__}")
            _encode_int_field(
                record, p.offset, p.width, value, p.minimum, p.maximum, name
            )
        elif p.kind == "bytes":
            if not isinstance(value, (bytes, bytearray)):
                raise TypeError(f"{name}: expected bytes, got {type(value).__name__}")
            _encode_bytes_field(record, p.offset, p.width, value, name)
        else:
            raise ValueError(f"{name}: unknown kind {p.kind}")
        return
    raise KeyError(f"Field {name!r} not found in parameter map")


def completeness(params: ParamsMap) -> tuple[int, int]:
    """Return (decoded_count, total_count) for a parameter map."""
    decoded = sum(1 for p in params if p.decoded)
    total = len(params)
    return decoded, total


def describe(params: ParamsMap) -> str:
    """Generate a human-readable report of the parameter map."""
    lines = []
    decoded, total = completeness(params)
    lines.append(f"Fields: {decoded} decoded, {total - decoded} unknown, {total} total")
    lines.append(f"Record size: {sum(p.width for p in params)} bytes")
    lines.append("")
    header = (
        f"{'Offset':>6} {'Width':>5} {'Decoded':>7} {'Kind':>6}"
        f" {'Range':>15} Name / Note"
    )
    lines.append(header)
    lines.append("-" * len(header))
    for p in params:
        dec = "yes" if p.decoded else "no"
        rng = ""
        if p.minimum is not None and p.maximum is not None:
            rng = f"{p.minimum}..{p.maximum}"
        elif p.minimum is not None:
            rng = f">={p.minimum}"
        elif p.maximum is not None:
            rng = f"<={p.maximum}"
        note = f" ({p.note})" if p.note else ""
        lines.append(
            f"{p.offset:6} {p.width:5} {dec:>7} {p.kind:>6} {rng:>15} {p.name}{note}"
        )
    return "\n".join(lines)


# Convenience: expose the flat multi exp params as the primary map
# (MULTI_EXP_PARAMS is the template; MULTI_EXP_PARAMS_FLAT is the 208-byte map)
__all__ = [
    "COMBINATION_PARAMS",
    "MULTI_EXP_PARAMS",
    "MULTI_EXP_PARAMS_FLAT",
    "MULTI_PARAMS",
    "PROGRAM_PARAMS",
    "Param",
    "completeness",
    "decode",
    "describe",
    "encode",
    "encode_into",
    "get",
    "set",
]
