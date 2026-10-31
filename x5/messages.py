# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# The System Exclusive frame layout, the manufacturer and model IDs and the
# function codes are transcribed as data from Korg's X5D/X5DR documentation
# and confirmed against System Exclusive dumps produced by the machine
# itself. The 8-to-7 bit packing was derived from those dumps; see the
# module docstring and docs/RESOLUTION_NOTES.md.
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

"""The Korg X5D / X5DR System Exclusive wire format.

**Partly verified against hardware on 2026-09-12.** The frame layout, the
model ID, the 8-to-7 packing, the record sizes, the Identity Request and
both bulk dump requests were exercised against a real X5DR, which returned
dumps this module decoded into 100 correct names. What is *not* settled is
why those dump requests sometimes answer "data format error" instead --
see TODO.md. DISCLAIMER.md sets out which is which.

Frame::

    F0 42 3n 36 <function> [data ...] F7

* ``42h`` Korg.
* ``3n`` -- format 3, channel *n*. The MIDI channel is **in the same byte**
  as the format nibble, so a global channel of 1 gives ``30`` and of 3
  gives ``32``. Both appear in the dumps to hand.
* ``36h`` identifies the X5 family (X5, X5D, X5DR, 05R/W).

**The packing is the thing to get right.** MIDI data bytes cannot have bit 7
set, so Korg sends eight bytes for every seven of data: a *high-bits* byte
followed by seven data bytes stripped of their top bit, where bit *k* of the
high-bits byte is the top bit of the *k*-th byte after it.

And there is one more byte before any of that. A bulk dump is::

    F0 42 3n 36 <function> <one leading byte> <packed data ...> F7

That leading byte sits **outside** the packing. Missing it costs one byte of
phase, which does not fail -- it silently mangles roughly one byte in eight
and shifts the rest. The symptom is names that are *nearly* right: a dump
whose first program really is called "Black Duck" decodes as "Black .u.k",
which looks like a character-set problem and is not. :func:`unpack7` takes
the data *after* that byte; :func:`split_bulk` does the separating.

The arithmetic is what confirms it. The All Program dump's packed body is
18743 bytes: 2342 whole groups of eight plus a seven-byte tail, which is
2342x7 + 6 = 16400 bytes, and 16400 is exactly 100 programs of 164 bytes
with nothing left over. The All Combination dump gives 13600 = 100 x 136,
also exact. Two different sizes landing exactly is not a coincidence a wrong
reading produces.
"""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

__all__ = [
    "SYSEX_START",
    "SYSEX_END",
    "KORG_ID",
    "X5_ID",
    "FORMAT_NIBBLE",
    "Function",
    "NAME_LEN",
    "ProtocolError",
    "channel_byte",
    "channel_of",
    "pack7",
    "unpack7",
    "frame",
    "parse",
    "Packet",
    "split_bulk",
    "decode_name",
    "encode_name",
    "program_dump_request",
    "current_program_dump_request",
    "combination_parameter_dump_request",
    "identity_request",
    "identity_reply_fields",
    "DUMP_REQUEST_ARG",
    "PROGRAM_DUMP_ARG",
    "COMBINATION_DUMP_ARG",
    "GLOBAL_DUMP_ARG",
    "program_dump_priming_request",
    "combination_dump_request",
    "global_dump_request",
    "multi_dump_request",
    "multi_setup_request",
    "mode_change",
    "Mode",
]

SYSEX_START = 0xF0
SYSEX_END = 0xF7

#: Korg's MIDI manufacturer ID.
KORG_ID = 0x42

#: Model ID of the X5 family: X5, X5D, X5DR and the 05R/W.
X5_ID = 0x36

#: The high nibble of the third byte. The low nibble is the MIDI channel.
FORMAT_NIBBLE = 0x30

#: Program and combination names are 10 characters, space-padded.
NAME_LEN = 10


class ProtocolError(ValueError):
    """A frame is not what it claims to be."""


class Function:
    """Function codes.

    The request/response pairs p2ked-style browsing needs, plus the status
    replies -- which matter because this machine *does* answer a bad
    request, unlike the Roland and E-MU units the sibling projects talk to.
    A "data format error" coming back is far more useful than silence.
    """

    # Requests. The two "all" requests take a type byte -- see
    # DUMP_REQUEST_ARG -- and were confirmed against a real X5DR on
    # 2026-09-12 by the dumps that came back matching, to the byte, the
    # sizes in dump files the machine had produced earlier.
    PROGRAM_DUMP_REQUEST = 0x1C
    COMBINATION_DUMP_REQUEST = 0x1D
    #: Dumps the program currently selected, as function 0x40. Takes no
    #: argument and answered immediately every time it was tried.
    CURRENT_PROGRAM_DUMP_REQUEST = 0x10
    COMBINATION_PARAMETER_DUMP_REQUEST = 0x19
    GLOBAL_DUMP_REQUEST = 0x0E
    MODE_CHANGE = 0x4E

    # The two Multi requests. Both documented, both verified on a real X5DR
    # 2026-10-05; the 0x68 expansion dump is the one this project can
    # already decode. See docs/RESOLUTION_NOTES.md.
    MULTI_SETUP_DUMP_REQUEST = 0x06
    MULTI_SETUP_EXP_DUMP_REQUEST = 0x33

    # Dumps
    PROGRAM_DUMP = 0x40
    PROGRAM_WRITE_REQUEST = 0x11
    COMBINATION_WRITE_REQUEST = 0x1A
    COMBINATION_PARAMETER_DUMP = 0x49
    ALL_PROGRAM_DUMP = 0x4C
    ALL_COMBINATION_DUMP = 0x4D
    GLOBAL_DUMP = 0x51
    DRUM_DUMP = 0x52
    MULTI_SETUP_DUMP = 0x55
    MULTI_DUMP = 0x68
    PARAMETER_CHANGE = 0x41

    # Status replies
    WRITE_COMPLETED = 0x21
    WRITE_ERROR = 0x22
    DATA_LOAD_COMPLETED = 0x23
    DATA_LOAD_ERROR = 0x24
    DATA_FORMAT_ERROR = 0x26

    NAMES = {
        0x06: "multi setup data dump request",
        0x0E: "global dump request",
        0x10: "current program dump request",
        0x11: "program write request",
        0x19: "combination parameter dump request",
        0x1A: "combination write request",
        0x1C: "program dump request",
        0x1D: "combination dump request",
        0x33: "multi setup data (exp) dump request",
        0x40: "program dump",
        0x41: "parameter change",
        0x49: "combination parameter dump",
        0x4C: "all program dump",
        0x4D: "all combination dump",
        0x51: "global dump",
        0x52: "drum dump",
        0x55: "multi setup data dump",
        0x68: "multi dump",
        0x21: "write completed",
        0x22: "write error",
        0x23: "data load completed",
        0x24: "data load error",
        0x26: "data format error",
        0x4E: "mode change",
    }

    #: Replies that mean the unit rejected what it was sent.
    ERRORS = frozenset({0x22, 0x24, 0x26})

    @classmethod
    def name(cls, code: int) -> str:
        return cls.NAMES.get(code, f"function {code:#04x}")


class Mode:
    """Operating modes, as the Mode Change message numbers them.

    **Which mode the unit is in decides what a Program Change does**, the
    same way the sibling projects' synths do: in Combination mode a program
    change selects a combination, in Multi it addresses one of sixteen
    parts. Numbering transcribed from the documentation and *not* verified
    against hardware.
    """

    COMBINATION = 0
    COMBINATION_EDIT = 1
    PROGRAM = 2
    PROGRAM_EDIT = 3
    MULTI = 4
    GLOBAL = 5

    NAMES = {
        COMBINATION: "combination",
        COMBINATION_EDIT: "combination edit",
        PROGRAM: "program",
        PROGRAM_EDIT: "program edit",
        MULTI: "multi",
        GLOBAL: "global",
    }

    @classmethod
    def name(cls, value: int) -> str:
        return cls.NAMES.get(value, f"unknown mode ({value})")


# --- channel -----------------------------------------------------------------


def channel_byte(channel: int) -> int:
    """0-based MIDI channel to the third byte of a frame.

    The format nibble and the channel share a byte, which is the trap: a
    caller that passes 1 meaning "channel 1" gets ``31``, the byte for
    channel *2*. This takes the 0-based wire channel and nothing else, and
    refuses anything outside 0-15 rather than masking it into a byte that
    addresses the wrong unit.
    """
    value = int(channel)
    if not 0 <= value <= 15:
        raise ProtocolError(f"MIDI channel {value} is outside 0-15 (0-based)")
    return FORMAT_NIBBLE | value


def channel_of(byte: int) -> int:
    """The 0-based channel a frame's third byte carries."""
    if byte & 0xF0 != FORMAT_NIBBLE:
        raise ProtocolError(
            f"{byte:#04x} is not a format-3 byte; x5ded speaks format 3 only"
        )
    return byte & 0x0F


# --- the 8-to-7 packing ------------------------------------------------------


def unpack7(data: Sequence[int]) -> bytes:
    """Korg's packed form to plain bytes.

    Groups of eight: one high-bits byte, then seven data bytes. Bit *k* of
    the high-bits byte is the top bit of the *k*-th byte after it. A final
    short group is normal and carries however many bytes it has.

    Pass the data **after** any leading byte -- see :func:`split_bulk`. One
    byte of phase error here does not raise; it produces names that are
    almost right, which is the worst kind of wrong.
    """
    out = bytearray()
    for start in range(0, len(data), 8):
        group = data[start : start + 8]
        if not group:
            break
        high = group[0]
        # The high-bits byte carries seven flags, so bit 7 is unused and a
        # real one never has it set. It was the one byte in the group not
        # checked, and an unchecked value here is the worst place for one:
        # it silently decides the top bit of the next seven bytes, which
        # produces names that are almost right rather than an error.
        if not 0 <= high <= 0x7F:
            raise ProtocolError(f"{high:#04x} has bit 7 set; a high-bits byte must not")
        for index, byte in enumerate(group[1:]):
            if not 0 <= byte <= 0x7F:
                raise ProtocolError(f"{byte:#04x} has bit 7 set; packed data must not")
            out.append(byte | (0x80 if high & (1 << index) else 0))
    return bytes(out)


def pack7(data: Sequence[int]) -> bytes:
    """Plain bytes to Korg's packed form. The inverse of :func:`unpack7`."""
    out = bytearray()
    for start in range(0, len(data), 7):
        chunk = bytes(data[start : start + 7])
        high = 0
        for index, byte in enumerate(chunk):
            if byte & 0x80:
                high |= 1 << index
        out.append(high)
        out.extend(byte & 0x7F for byte in chunk)
    return bytes(out)


# --- frames ------------------------------------------------------------------


class Packet:
    """A parsed X5 System Exclusive message."""

    __slots__ = ("channel", "function", "payload")

    def __init__(self, channel: int, function: int, payload: bytes) -> None:
        self.channel = channel
        self.function = function
        self.payload = payload

    @property
    def is_error(self) -> bool:
        return self.function in Function.ERRORS

    @property
    def function_name(self) -> str:
        return Function.name(self.function)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (
            f"Packet(channel={self.channel}, "
            f"function={self.function:#04x} {self.function_name!r}, "
            f"{len(self.payload)} bytes)"
        )

    def __eq__(self, other) -> bool:
        return (
            isinstance(other, Packet)
            and other.channel == self.channel
            and other.function == self.function
            and other.payload == self.payload
        )


def frame(function: int, payload: Sequence[int] = (), *, channel: int = 0) -> bytes:
    """Build an X5 System Exclusive message."""
    for byte in payload:
        if not 0 <= byte <= 0x7F:
            raise ProtocolError(
                f"{byte:#04x} is not a 7-bit data byte; every byte between "
                f"F0 and F7 must have bit 7 clear"
            )
    if not 0 <= function <= 0x7F:
        raise ProtocolError(f"function {function:#04x} is not a 7-bit value")
    return bytes(
        [
            SYSEX_START,
            KORG_ID,
            channel_byte(channel),
            X5_ID,
            function,
            *payload,
            SYSEX_END,
        ]
    )


def parse(message: Sequence[int]) -> Optional[Packet]:
    """Parse one X5 message, or ``None`` if it is not one.

    ``None`` rather than an exception for foreign traffic: a shared MIDI
    port carries other manufacturers' messages and other Korg models', and
    none of those are errors.
    """
    data = bytes(message)
    if len(data) < 6:
        return None
    if data[0] != SYSEX_START or data[-1] != SYSEX_END:
        return None
    if data[1] != KORG_ID or data[3] != X5_ID:
        return None
    if data[2] & 0xF0 != FORMAT_NIBBLE:
        return None
    return Packet(channel=data[2] & 0x0F, function=data[4], payload=data[5:-1])


def split_bulk(payload: Sequence[int]) -> Tuple[int, bytes]:
    """A bulk dump's payload as ``(leading byte, unpacked data)``.

    The leading byte sits outside the packing. What it means is not
    established -- on the dumps to hand it is zero -- so it is returned
    rather than discarded or interpreted.

    **This function exists because getting it wrong is not an error.** Feed
    the whole payload to :func:`unpack7` and every eighth byte is taken for
    a high-bits byte that is really data; the dump still decodes, into text
    that is almost right.
    """
    data = bytes(payload)
    if not data:
        raise ProtocolError("bulk dump payload is empty")
    return data[0], unpack7(data[1:])


# --- names -------------------------------------------------------------------


def decode_name(data: Sequence[int]) -> str:
    """Ten bytes to a string, trailing spaces removed.

    Only trailing: a name may begin with a space, and stripping both ends
    would silently change it.
    """
    return "".join(chr(byte) if 32 <= byte <= 126 else " " for byte in data).rstrip()


def encode_name(name: str) -> List[int]:
    """A string to exactly :data:`NAME_LEN` bytes, space-padded."""
    trimmed = name[:NAME_LEN].ljust(NAME_LEN)
    return [ord(c) if 32 <= ord(c) <= 126 else 32 for c in trimmed]


# --- requests ----------------------------------------------------------------


#: The type byte the program dump request carries. **The two requests do
#: not take the same value**, which is what made the bulk dumps look
#: intermittent for so long: 0x01 works for programs and always draws a
#: format error for combinations.
PROGRAM_DUMP_ARG = 0x01

#: The type byte the combination dump request carries.
COMBINATION_DUMP_ARG = 0x00

#: The type byte the global dump request carries. **It is required.** Sent bare,
# ``0x0E`` draws "data format error" on a real X5DR, every time; sent with this
# byte it returns the global dump. Measured 2026-10-02: ``0x0E`` and
# ``0x0E 0x01``/``0x02`` all refuse, ``0x0E 0x00`` answers, three times out of
# three, with a 39-byte message -- the size manual p154 documents for Global.
# Same shape as the combination type byte in docs/RESOLUTION_NOTES.md §8: a
# request that takes an argument, sent without it.
GLOBAL_DUMP_ARG = 0x00

#: Kept for callers that used the old single constant. It is the program
#: value, which is what it always was in practice.
DUMP_REQUEST_ARG = PROGRAM_DUMP_ARG


def program_dump_priming_request(channel: int = 0) -> bytes:
    """The request that has to come **first**, and answers with silence.

    A bare ``0x1C 0x01`` is answered "data format error" every time on a
    freshly opened port. Send ``0x1C 0x00`` first -- which draws no reply at
    all -- and the very next ``0x1C 0x01`` dumps Bank A. Measured on a real
    X5DR on 2026-09-12: 5 of 5 refused without it, 5 of 5 dumped with it,
    and refusing again as soon as it was left out.

    What the unit thinks it is doing is not established. It is recorded as a
    rule because it is reproducible, not because it is understood, and the
    silence is the expected answer rather than a failure -- see
    docs/RESOLUTION_NOTES.md.
    """
    return frame(Function.PROGRAM_DUMP_REQUEST, [0x00], channel=channel)


def program_dump_request(channel: int = 0) -> bytes:
    """Ask for all 100 Bank A programs. Read-only, makes no sound.

    Must be preceded by :func:`program_dump_priming_request`.
    """
    return frame(Function.PROGRAM_DUMP_REQUEST, [PROGRAM_DUMP_ARG], channel=channel)


def combination_dump_request(channel: int = 0) -> bytes:
    """Ask for all 100 combinations. Read-only, makes no sound.

    Needs no priming request, and takes a **different** type byte from the
    program request.
    """
    return frame(
        Function.COMBINATION_DUMP_REQUEST, [COMBINATION_DUMP_ARG], channel=channel
    )


def combination_parameter_dump_request(channel: int = 0) -> bytes:
    """Ask for the combination edit buffer as 0x49. Read-only, silent.

    Manual p. 178 (14) lists ``19`` as COMBINATION PARAMETER DUMP REQUEST.
    The reply is function 0x49 and unpacks to exactly 136 bytes.
    """
    return frame(Function.COMBINATION_PARAMETER_DUMP_REQUEST, channel=channel)


def current_program_dump_request(channel: int = 0) -> bytes:
    """Ask for the program the unit is on. Read-only, makes no sound.

    The most reliable request on this machine: it answered every time it was
    tried, where the bulk requests depend on something not yet identified.
    Its reply unpacks to exactly 164 bytes, which is where the program
    record size is confirmed from hardware rather than arithmetic.
    """
    return frame(Function.CURRENT_PROGRAM_DUMP_REQUEST, channel=channel)


def identity_request() -> bytes:
    """``F0 7E 7F 06 01 F7`` -- not a Korg message at all.

    The Universal Non-real-time Identity Request. An X5DR answers it, which
    is not a given for a 1994 instrument, and the reply carries both the
    Korg manufacturer ID and the **global channel the unit is set to** --
    so discovery ends knowing what channel to address instead of sweeping
    sixteen.
    """
    return bytes([SYSEX_START, 0x7E, 0x7F, 0x06, 0x01, SYSEX_END])


def identity_reply_fields(message: Sequence[int]) -> Optional[dict]:
    """Fields of an Identity Reply, or ``None``.

    Matching the reply sub-ID (``02``) and never the request (``01``) is
    what stops a MIDI-Thru loop being taken for a device.
    """
    data = bytes(message)
    if len(data) < 12 or data[0] != SYSEX_START or data[-1] != SYSEX_END:
        return None
    if data[1] != 0x7E or data[3] != 0x06 or data[4] != 0x02:
        return None
    return {
        "channel": data[2],
        "manufacturer": data[5],
        "family": (data[6], data[7]),
        "member": (data[8], data[9]),
        "is_korg": data[5] == KORG_ID,
        "is_x5_family": data[5] == KORG_ID and data[6] == X5_ID,
    }


def global_dump_request(channel: int = 0) -> bytes:
    """Ask for the global settings. Read-only, makes no sound.

    Takes the type byte, which is not optional: sent bare the unit answers
    "data format error" and never dumps. See :data:`GLOBAL_DUMP_ARG`.
    """
    return frame(Function.GLOBAL_DUMP_REQUEST, [GLOBAL_DUMP_ARG], channel=channel)


def multi_dump_request(channel: int = 0) -> bytes:
    """Ask for the 16-part multi setup, as function 0x68. Read-only.

    The **expansion** dump -- the one carrying the sixteen twelve-byte part
    records and the sixteen pitch-bend ranges that
    :func:`x5.dumps.parse_multi` reads.

    The request code is 0x33 and it is documented, not guessed: the X5/X5D
    Owner's Manual, Appendix, "MIDI Data Format", lists
    ``33 00`` MULTI SETUP DATA(exp) DUMP REQUEST. Sending it on a real
    X5DR returns the 0x68 dump, 244 bytes whole.

    Takes the ``00`` argument the manual prints. Unlike the 0x1C and 0x1D
    bulk requests, ``01`` here draws "data format error" -- so the type
    byte's meaning is per-message, and the manual is right for this one
    where it was wrong for those.
    """
    return frame(Function.MULTI_SETUP_EXP_DUMP_REQUEST, [0x00], channel=channel)


def multi_setup_request(channel: int = 0) -> bytes:
    """Ask for the 0x55 "Multi Setup Data" dump. Read-only, **undecoded**.

    The other half of what the front panel's DATA DUMP sends. 29 bytes of
    Korg data in 34 packed bytes plus one leading byte, per the manual's
    NOTE 6; the field layout needs that manual's TABLE 3, which is still
    unread. Not used by the browser: there is nothing to show for a multi
    setup, only to send.
    """
    return frame(Function.MULTI_SETUP_DUMP_REQUEST, [0x00], channel=channel)


def mode_change(mode: int, channel: int = 0) -> bytes:
    """**Changes what the unit is doing.**

    Called by ``X5Bridge._set_mode`` as part of the write fence: Program
    Edit (3) for the 0x40/0x11 program write, Combination Edit (1) for the
    0x49/0x1A combination write, and Multi (4) for the 0x55/0x68 Multi
    writes; the play mode is restored afterwards. A received mode change is
    also worth recognising, which is why the encoder lives here.
    """
    return frame(Function.MODE_CHANGE, [mode, 0x00], channel=channel)
