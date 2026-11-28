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

"""A stand-in X5D, so x5ded runs with no hardware and no MIDI ports.

**This is the only thing x5ded has ever talked to.** The X5DR was switched
off while it was written, so a fake that shares the real code's assumptions
would prove nothing about them. This one therefore *builds real System
Exclusive*: it packs its dumps with :func:`x5.messages.pack7` and the
parser unpacks them again, so a dump this fake produces is one the encoder
really encoded.

That establishes the packing round-trips. It cannot establish that a Korg
agrees, and nothing here should be read as evidence that one does.

Names it invents are invented, per CLAUDE.md, from a word pool chosen to be
obviously not Korg's or a soundset author's.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from x5 import banks
from x5 import dumps
from x5 import messages as m

__all__ = ["DemoDevice", "demo_name"]

_ADJECTIVES = (
    "Velvet",
    "Rusted",
    "Glass",
    "Hollow",
    "Distant",
    "Folded",
    "Amber",
    "Quiet",
    "Drifting",
    "Woven",
    "Paper",
    "Tidal",
    "Copper",
    "Slow",
)
_NOUNS = (
    "Bell",
    "Pad",
    "Bass",
    "Lead",
    "Choir",
    "Pluck",
    "Sweep",
    "Stack",
    "Drone",
    "Keys",
    "Brass",
    "Wash",
    "Spike",
    "Comb",
)


def demo_name(bank_id: str, program_change: int) -> str:
    """A stable invented name, short enough for the 10-character field."""
    seed = sum(ord(c) for c in bank_id) * 31 + program_change * 17
    adjective = _ADJECTIVES[seed % len(_ADJECTIVES)]
    noun = _NOUNS[(seed // len(_ADJECTIVES)) % len(_NOUNS)]
    return f"{adjective[:5]} {noun}"[: m.NAME_LEN]


class DemoDevice:
    """Answers the subset of the protocol x5ded speaks."""

    def __init__(self, *, latency: float = 0.0, channel: int = 2) -> None:
        self.description = "demo (no MIDI ports opened)"
        #: Deliberately not channel 0: a fake answering on the default would
        #: let a caller that never set the channel work by accident, then
        #: fail against a unit set to anything else.
        self.channel = channel
        self.timeout = 1.0
        self.latency = latency
        self.selected: Optional[banks.Slot] = None
        self.selected_log: List[banks.Slot] = []
        self.received: List[bytes] = []
        self.modes: List[int] = []
        self.program_edits: List[bytes] = []
        self.combination_edits: List[bytes] = []
        self.audition_log: List[Any] = []
        self._program_edit_buffer: bytes | None = None
        self._combination_edit_buffer: bytes | None = None
        self._closed = False
        #: The live 16-part Multi body. Parts default to channel=part-1, ON.
        self.multi = bytearray(dumps.MULTI_RECORD * 16 + dumps.MULTI_TAIL)
        for _part in range(16):
            self.multi[_part * dumps.MULTI_RECORD + 11] = _part

    def close(self) -> None:
        self._closed = True

    def _tick(self) -> None:
        if self.latency:
            time.sleep(self.latency)

    # --- the wire ------------------------------------------------------------

    def handle(self, data: bytes) -> Optional[bytes]:
        """Take a frame, return the reply or ``None``."""
        self.received.append(bytes(data))
        self._tick()
        packet = m.parse(data)
        if packet is None:
            return None
        if packet.channel != self.channel:
            # Addressed to another unit on the chain. Silence.
            return None
        if packet.function == m.Function.PROGRAM_DUMP_REQUEST:
            # Like the real unit, the priming request (type byte 0x00)
            # draws silence rather than a dump. Answering it with Bank A
            # here would teach callers the priming step is optional,
            # when against hardware the dump does not work without it.
            if packet.payload == bytes([0x00]):
                return None
            return self._bulk("A", m.Function.ALL_PROGRAM_DUMP, dumps.PROGRAM_RECORD)
        if packet.function == m.Function.COMBINATION_DUMP_REQUEST:
            # Like the real unit, only type byte 0x00 dumps; 0x01 draws
            # "data format error" (see docs/RESOLUTION_NOTES.md §8).
            if packet.payload != bytes([m.COMBINATION_DUMP_ARG]):
                return m.frame(m.Function.DATA_FORMAT_ERROR, channel=self.channel)
            return self._bulk(
                "C", m.Function.ALL_COMBINATION_DUMP, dumps.COMBINATION_RECORD
            )
        # Anything else: say so, as the real machine does rather than
        # ignoring it. The error path is worth exercising.
        return m.frame(m.Function.DATA_FORMAT_ERROR, channel=self.channel)

    def _bulk(self, bank_id: str, function: int, size: int) -> bytes:
        entry = banks.bank(bank_id)
        raw = bytearray()
        for index in range(entry.count):
            record = bytearray(size)
            record[: m.NAME_LEN] = bytes(m.encode_name(demo_name(bank_id, index)))
            # A byte with bit 7 set, so the packing is actually exercised.
            # A fake whose data were all 7-bit would let a broken high-bits
            # implementation pass every test.
            record[m.NAME_LEN] = 0x80 | (index & 0x7F)
            raw.extend(record)
        payload = [0x00] + list(m.pack7(bytes(raw)))
        return m.frame(function, payload, channel=self.channel)

    # --- the operations x5ded uses -------------------------------------------

    def identify(self, *, timeout: Optional[float] = None) -> Optional[dict]:
        """Who this pretends to be. Makes no sound, opens no port.

        The same dict shape `messages.identity_reply_fields` returns, so
        the CLI's `status` and the TUI's `i` take the same path under
        --demo as against hardware. Without it both raised AttributeError:
        the CLI's handler catches LookupError, TimeoutError, ValueError and
        RuntimeError, so it escaped as a traceback, and the TUI's broad
        except reported it as a device error, which it was not.
        """
        self._tick()
        return {
            "channel": self.channel,
            "manufacturer": m.KORG_ID,
            "family": (m.X5_ID, 0x00),
            "member": (0x00, 0x00),
            "is_korg": True,
            "is_x5_family": True,
        }

    def current_program(self, *, timeout: Optional[float] = None) -> bytes:
        """The program the demo is 'on', as a 164-byte record.

        Whatever was last selected, or A000 if nothing has been. The bytes
        are the invented record `_bulk` serves, not a transcription of any
        real instrument's memory.
        """
        self._tick()
        if self._program_edit_buffer is not None:
            return self._program_edit_buffer
        entry = self.selected
        bank_id = entry.bank_id if entry is not None else "A"
        number = entry.program_change if entry is not None else 0
        record = bytearray(dumps.PROGRAM_RECORD)
        record[: m.NAME_LEN] = bytes(m.encode_name(demo_name(bank_id, number)))
        # High bit set, for the reason _bulk gives: a fake whose data were
        # all 7-bit would let a broken packing implementation pass.
        record[m.NAME_LEN] = 0x80 | (number & 0x7F)
        return bytes(record)

    def switch_mode(self, mode: int, *, timeout: Optional[float] = None) -> None:
        self._tick()
        self.modes.append(mode)

    def multi_setup(self, *, timeout: Optional[float] = None):
        parts = tuple(
            bytes(
                self.multi[
                    index * dumps.MULTI_RECORD : (index + 1) * dumps.MULTI_RECORD
                ]
            )
            for index in range(16)
        )
        return dumps.MultiDump(parts=parts, tail=bytes(self.multi[192:]))

    def write_multi_exp(self, body, *, timeout: Optional[float] = None):
        if len(body) != 208:
            raise ValueError(f"multi body must be 208 bytes, got {len(body)}")
        self.multi[:] = body

    def read_bank_names(
        self, bank_id: str, *, timeout: Optional[float] = None
    ) -> Dict[int, str]:
        if bank_id == "G":
            raise LookupError("Bank G cannot be dumped: it is read-only General MIDI.")
        outgoing = (
            m.program_dump_request(self.channel)
            if bank_id == "A"
            else m.combination_dump_request(self.channel)
        )
        reply = self.handle(outgoing)
        packet = m.parse(reply)
        if packet is None or packet.is_error:
            raise RuntimeError("demo device refused its own request")
        _bank, names = dumps.names_from_dump(packet)
        return names

    def select(self, entry: banks.Slot, *, channel: Optional[int] = None) -> None:
        self._tick()
        self.selected = entry
        self.selected_log.append(entry)

    def read_bank_dump(self, bank_id: str, *, timeout: Optional[float] = None):
        self._tick()
        if bank_id == "A":
            record_size = dumps.PROGRAM_RECORD
            function = m.Function.ALL_PROGRAM_DUMP
        elif bank_id == "C":
            record_size = dumps.COMBINATION_RECORD
            function = m.Function.ALL_COMBINATION_DUMP
        else:
            raise LookupError(f"no bank {bank_id!r}; have A, C")
        entry = banks.bank(bank_id)
        records = []
        for index in range(entry.count):
            record = bytearray(record_size)
            record[: m.NAME_LEN] = bytes(m.encode_name(demo_name(bank_id, index)))
            record[m.NAME_LEN] = 0x80 | (index & 0x7F)
            records.append(bytes(record))
        return dumps.BulkDump(
            function=function,
            bank_id=bank_id,
            leading=0,
            record_size=record_size,
            records=tuple(records),
        )

    def multi_setup_data(self, *, timeout: Optional[float] = None) -> bytes:
        self._tick()
        return bytes([0x00]) + m.pack7(bytes(29))

    def global_settings(self, *, timeout: Optional[float] = None) -> bytes:
        self._tick()
        return bytes(33)

    def current_combination(self, *, timeout: Optional[float] = None) -> bytes:
        """The combination the demo is 'on', as a 136-byte record."""
        self._tick()
        if self._combination_edit_buffer is not None:
            return self._combination_edit_buffer
        entry = self.selected
        number = entry.program_change if entry is not None else 0
        record = bytearray(dumps.COMBINATION_RECORD)
        record[: m.NAME_LEN] = bytes(m.encode_name(demo_name("C", number)))
        record[m.NAME_LEN] = 0x80 | (number & 0x7F)
        return bytes(record)

    def load_program_edit_buffer(
        self, record: bytes, *, timeout: Optional[float] = None
    ) -> None:
        self._tick()
        stored = bytes(record)
        if len(stored) != dumps.PROGRAM_RECORD:
            raise ValueError(
                f"program record must be {dumps.PROGRAM_RECORD} bytes, "
                f"got {len(stored)}"
            )
        self.switch_mode(m.Mode.PROGRAM_EDIT, timeout=timeout)
        self._program_edit_buffer = stored
        self.program_edits.append(stored)

    def load_combination_edit_buffer(
        self, record: bytes, *, timeout: Optional[float] = None
    ) -> None:
        self._tick()
        stored = bytes(record)
        if len(stored) != dumps.COMBINATION_RECORD:
            raise ValueError(
                f"combination record must be {dumps.COMBINATION_RECORD} bytes, "
                f"got {len(stored)}"
            )
        self.switch_mode(m.Mode.COMBINATION_EDIT, timeout=timeout)
        self._combination_edit_buffer = stored
        self.combination_edits.append(stored)

    def audition_notes(
        self,
        *,
        notes: tuple[int, ...] = (48, 60, 67, 72),
        velocity: int = 100,
        hold: float = 0.12,
        gap: float = 0.05,
        channel: Optional[int] = None,
    ) -> None:
        self._tick()
        self.audition_log.append(tuple(notes))

    def write_program_record(
        self, record: bytes, destination: int, *, timeout: Optional[float] = None
    ) -> None:
        raise RuntimeError("the demo device is read-only")

    def write_combination_record(
        self, record: bytes, destination: int, *, timeout: Optional[float] = None
    ) -> None:
        raise RuntimeError("the demo device is read-only")
