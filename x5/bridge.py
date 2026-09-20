# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# The port-enumeration helpers, the throttled send, the drain-before-request
# discipline and the clean-exit handling are ported from the sibling rxved
# and p2ked projects, which port them from s3ked, eosed, k2kremote and
# mpc2emu:
#   Copyright (C) 2025-2026  mpc2emu contributors    - GPL-2.0-or-later
#   Copyright (C) 2026  k2kremote contributors       - GPL-2.0-or-later
#   Copyright (C) 2026  eosed contributors           - GPL-2.0-or-later
#   Copyright (C) 2026  s3ked contributors           - GPL-2.0-or-later
#   Copyright (C) 2026  rxved contributors           - GPL-2.0-or-later
#   Copyright (C) 2026  p2ked contributors           - GPL-2.0-or-later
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

"""MIDI transport for the Korg X5D / X5DR.

**Partly verified against hardware on 2026-09-12.** Discovery, the Identity
Request, the single-program dump and both bulk dumps were exercised against
a real X5DR. What remains unexplained is that the bulk requests sometimes
answer "data format error" instead of dumping -- see TODO.md. DISCLAIMER.md
sets out which is which.

Two differences from those siblings shape this module.

**This machine answers back.** A Roland XV-2020 or an E-MU Proteus ignores a
request it cannot serve, so a timeout there carries no information. The X5
family replies with ``data format error``, ``data load error`` or ``write
error``. That is worth a great deal: :meth:`XvBridge.request` can
distinguish "it said no" from "nothing is there", and says which.

**There is no request for one name.** A Proteus will name any preset
individually; an X5D dumps all hundred or none. So reading names is a single
large message rather than a sweep -- cheaper, but it also means the unit
must be willing to dump at that moment, and a soundset-sized message needs
an interface that can carry it. Korg's own documentation warns that cheap
USB interfaces drop long System Exclusive; that is the likeliest cause of a
dump that never arrives.
"""

from __future__ import annotations

import signal
import sys
import time
from typing import Callable, Dict, List, Optional, Tuple

import rtmidi  # noqa: E402

from x5 import banks
from x5 import dumps
from x5 import messages as m

__all__ = [
    "SEND_GAP",
    "DEFAULT_TIMEOUT",
    "DUMP_TIMEOUT",
    "MidiUnavailable",
    "DeviceError",
    "DeviceRefused",
    "list_ports",
    "bidirectional_ports",
    "likely_korg_ports",
    "install_clean_exit",
    "X5Bridge",
]

#: Gap enforced after an outgoing message. **A guess**, inherited from the
#: sibling projects; Korg documents no inter-message timing.
SEND_GAP = 0.010

#: How long to wait for an ordinary reply.
DEFAULT_TIMEOUT = 2.0

#: How long to wait for a bulk dump. Generous on purpose: an All Program
#: dump is ~19 kB of System Exclusive, which takes a real fraction of a
#: second on a 31250-baud wire and longer through a slow interface.
DUMP_TIMEOUT = 15.0

_HINTS = ("x5d", "x5dr", "x5 ", "05r", "korg")


class MidiUnavailable(RuntimeError):
    """No MIDI backend on this host at all."""


class DeviceError(RuntimeError):
    """The device answered, but not with what was asked for."""


class DeviceRefused(DeviceError):
    """The device explicitly said no.

    Its own class because it is *good news* compared with a timeout: the
    unit is there, listening, and rejected the request. Callers should say
    so rather than lumping it in with silence.
    """

    def __init__(self, function: int) -> None:
        self.function = function
        super().__init__(
            f"the unit replied {m.Function.name(function)!r}. It is "
            f"connected and refused the request -- check the global channel "
            f"and that System Exclusive reception is enabled.")


def _client(kind: str):
    try:
        return rtmidi.MidiIn() if kind == "in" else rtmidi.MidiOut()
    except Exception as exc:  # pragma: no cover - depends on the host
        raise MidiUnavailable(
            f"no MIDI backend available ({exc}). On Linux this needs an ALSA "
            f"sequencer; in a container it must be passed through."
        ) from exc


def list_ports() -> Tuple[List[str], List[str]]:
    """``(inputs, outputs)``, with both clients closed before returning."""
    midi_in = _client("in")
    midi_out = _client("out")
    try:
        return (list(midi_in.get_ports()), list(midi_out.get_ports()))
    finally:
        midi_in.delete()
        midi_out.delete()


def bidirectional_ports() -> List[str]:
    ins, outs = list_ports()
    return [name for name in ins if name in outs]


def likely_korg_ports() -> List[str]:
    lowered = [(name, name.lower()) for name in bidirectional_ports()]
    return [name for name, low in lowered if any(h in low for h in _HINTS)]


def install_clean_exit(on_exit: Optional[Callable[[], None]] = None) -> None:
    def handler(signum, _frame):  # pragma: no cover - signal path
        if on_exit is not None:
            try:
                on_exit()
            except Exception:
                pass
        sys.exit(128 + signum)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError):  # pragma: no cover - not main thread
            pass


class X5Bridge:
    """One open conversation with one X5D."""

    def __init__(self, midi_in, midi_out, *, channel: int = 0,
                 description: str = "",
                 timeout: float = DEFAULT_TIMEOUT) -> None:
        self._in = midi_in
        self._out = midi_out
        #: 0-based global channel. The unit answers only on its own.
        self.channel = channel
        self.description = description
        self.timeout = timeout
        self._in.ignore_types(sysex=False, timing=True, active_sense=True)

    @classmethod
    def open(cls, port: str, *, recv_port: Optional[str] = None,
             channel: int = 0,
             timeout: float = DEFAULT_TIMEOUT) -> "X5Bridge":
        ins, outs = list_ports()
        listen = recv_port or port
        if port not in outs:
            raise DeviceError(f"no output port named {port!r}; have {outs}")
        if listen not in ins:
            raise DeviceError(f"no input port named {listen!r}; have {ins}")
        midi_out = _client("out")
        midi_in = _client("in")
        try:
            # If the second open_port raises -- the port vanished between
            # the listing and here, or another program took it -- the first
            # client is already open and nothing would ever close it.
            midi_out.open_port(outs.index(port))
            midi_in.open_port(ins.index(listen))
        except Exception:
            for client in (midi_in, midi_out):
                try:
                    client.close_port()
                    client.delete()
                except Exception:
                    pass
            raise
        return cls(midi_in, midi_out, channel=channel,
                   description=f"{port} -> {listen}", timeout=timeout)

    def close(self) -> None:
        for client in (self._in, self._out):
            try:
                client.close_port()
                client.delete()
            except Exception:  # pragma: no cover - teardown
                pass

    # --- the wire ------------------------------------------------------------

    def _drain(self) -> None:
        while self._in.get_message() is not None:
            pass

    def _send(self, data: bytes) -> None:
        self._out.send_message(list(data))
        time.sleep(SEND_GAP)

    def request(self, outgoing: bytes, wanted: int, *,
                timeout: Optional[float] = None) -> m.Packet:
        """Send a request and wait for function ``wanted``.

        An error reply raises :class:`DeviceRefused` immediately rather than
        being ignored until the timeout expires. Waiting out a clock after
        the unit has already said no wastes the one piece of diagnostic
        information this protocol gives that the siblings' do not.
        """
        self._drain()
        self._send(outgoing)
        deadline = time.time() + (self.timeout if timeout is None else timeout)
        while time.time() < deadline:
            message = self._in.get_message()
            if message is None:
                time.sleep(0.002)
                continue
            packet = m.parse(message[0])
            if packet is None:
                continue          # someone else's traffic on a shared port
            if packet.channel != self.channel:
                continue
            if packet.is_error:
                raise DeviceRefused(packet.function)
            if packet.function == wanted:
                return packet
        raise TimeoutError(
            f"no {m.Function.name(wanted)} came back. The unit did not "
            f"refuse it either, so this means one of: powered off, wrong "
            f"port, wrong global channel (x5ded is using "
            f"{self.channel + 1}), System Exclusive reception disabled, or "
            f"-- for a bulk dump -- a MIDI interface that cannot carry a "
            f"message that long, which Korg's own documentation warns "
            f"about."
        )

    # --- discovery -----------------------------------------------------------

    #: What one port is worth during a sweep. Short on purpose: twenty
    #: ports that are not the instrument should not cost forty seconds
    #: between them. It is the wrong value for a deliberate "who is
    #: there", which is why identify() no longer defaults to it --
    #: autodetect passes it, and everyone else gets the session's timeout.
    PROBE_TIMEOUT = 0.5

    def identify(self, *, timeout: Optional[float] = None) -> Optional[dict]:
        """Ask who is there. Costs one small message and makes no sound.

        The reply carries the unit's **global channel**, which is the one
        thing a caller cannot guess and without which every other request is
        answered with silence. Discovery therefore ends knowing what to
        address rather than sweeping sixteen channels.
        """
        self._drain()
        self._out.send_message(list(m.identity_request()))
        deadline = time.time() + (self.timeout if timeout is None else timeout)
        while time.time() < deadline:
            message = self._in.get_message()
            if message is None:
                time.sleep(0.002)
                continue
            fields = m.identity_reply_fields(message[0])
            if fields is not None:
                return fields
        return None

    @classmethod
    def autodetect(cls, *, timeout: float = PROBE_TIMEOUT,
                   on_try: Optional[Callable[[str], None]] = None
                   ) -> "X5Bridge":
        """Find an X5-family unit and adopt the channel it reports.

        Name hints only order the sweep; the Identity Reply decides. An
        X5DR on a DIN cable sits behind an interface whose name says
        nothing about it, which is how the one this was written against is
        connected.
        """
        hinted = likely_korg_ports()
        candidates = hinted + [p for p in bidirectional_ports()
                               if p not in hinted]
        for port in candidates:
            if "Midi Through" in port:
                continue
            if on_try is not None:
                on_try(port)
            try:
                bridge = cls.open(port, timeout=timeout)
            except Exception:
                continue
            try:
                fields = bridge.identify(timeout=timeout)
            except Exception:
                fields = None
            if fields is not None and fields.get("is_x5_family"):
                bridge.channel = fields["channel"]
                # The discovery timeout is short on purpose -- a port
                # that is not the instrument should cost as little as
                # possible -- but it must not become the session's. Every
                # later request that does not name its own would run at
                # the probe's timeout rather than the working one.
                bridge.timeout = DEFAULT_TIMEOUT
                return bridge
            bridge.close()
        raise DeviceError(
            "no X5-family unit answered an Identity Request on any port. "
            "Check the cable, that the unit is on, and that its System "
            "Exclusive reception is enabled.")

    def current_program(self, *, timeout: Optional[float] = None) -> bytes:
        """The 164 bytes of the program the unit is on. Silent.

        The most dependable request on this machine: it answered every time
        it was tried, where the bulk dumps sometimes refuse.
        """
        packet = self.request(
            m.current_program_dump_request(self.channel),
            m.Function.PROGRAM_DUMP, timeout=timeout)
        return dumps.parse_program_dump(packet)

    # --- operations ----------------------------------------------------------

    def read_bank_names(self, bank_id: str, *,
                        timeout: Optional[float] = None) -> Dict[int, str]:
        """Every name in a bank. Read-only, and **makes no sound**.

        One message for the whole bank; there is no way to ask for a single
        name. Bank G is General MIDI and is not dumped -- its names are the
        GM set and do not change, so asking would gain nothing even if the
        machine offered it.
        """
        entry = banks.bank(bank_id)
        if bank_id == "A":
            # The priming request first. Without it the unit answers "data
            # format error" every single time; with it, every single time it
            # dumps. It draws no reply of its own, so nothing waits for one.
            self._send(m.program_dump_priming_request(self.channel))
            outgoing = m.program_dump_request(self.channel)
            wanted = m.Function.ALL_PROGRAM_DUMP
        elif bank_id == "C":
            outgoing = m.combination_dump_request(self.channel)
            wanted = m.Function.ALL_COMBINATION_DUMP
        else:
            raise LookupError(
                f"{entry.label} cannot be dumped: it is read-only General "
                f"MIDI, and the X5D offers no request for it. Its names are "
                f"the standard GM set.")
        packet = self.request(
            outgoing, wanted,
            timeout=DUMP_TIMEOUT if timeout is None else timeout)
        _bank, names = dumps.names_from_dump(packet)
        return names

    def select(self, entry: banks.Slot, *, channel: Optional[int] = None) -> None:
        """Select a program or combination. **This changes the sound.**

        A bare Program Change. Note what is *not* sent: a Bank Select. The
        X5D's banks are not reached that way -- the bank is chosen on the
        unit, and a freshly powered X5D sits in Bank G whatever a sequencer
        sends. x5ded therefore sends the program change and says which bank
        it assumed, rather than sending a bank select that would do nothing
        and reporting success.
        """
        target = self.channel if channel is None else channel
        if not 0 <= target <= 15:
            raise ValueError(f"channel {target} is outside 0-15")
        self._out.send_message([0xC0 | target, entry.program_change])
        time.sleep(SEND_GAP)
