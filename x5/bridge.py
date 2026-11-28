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

import contextlib
import signal
import sys
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

import rtmidi  # noqa: E402

from x5 import banks
from x5 import config as cfg
from x5 import dumps
from x5 import messages as m
from x5 import write

__all__ = [
    "SEND_GAP",
    "DEFAULT_TIMEOUT",
    "DUMP_TIMEOUT",
    "PROBE_TIMEOUT",
    "MidiUnavailable",
    "DeviceError",
    "DeviceRefused",
    "DeviceNotFound",
    "AmbiguousDevice",
    "DeviceIdentity",
    "WriteVerificationError",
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

#: What one port is worth during a sweep. Short on purpose: twenty ports
#: that are not the instrument should not cost forty seconds between them.
#: It is the wrong value for a deliberate "who is there", which is why
#: identify() does not default to it -- discovery passes it, and everyone
#: else gets the session's timeout.
PROBE_TIMEOUT = 0.5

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
            f"and that System Exclusive reception is enabled."
        )


class DeviceNotFound(DeviceError):
    """Nothing answered an Identity Request on any port tried.

    Distinct from :class:`DeviceRefused` for the same reason that is: a
    refusal is proof the cable and the unit are fine.
    """


class WriteVerificationError(DeviceError):
    """The write was acknowledged but the read-back does not match."""


class AmbiguousDevice(DeviceError):
    """More than one X5-family unit answered, and none was pinned.

    Refused rather than resolved. Picking one of two units that both
    answered would send the user a program change to an instrument they did
    not choose, which is the one thing this project will not do quietly.
    """

    def __init__(self, found: List["DeviceIdentity"]) -> None:
        self.found = list(found)
        detail = "; ".join(
            f"{i.port} (global channel {i.fields['channel'] + 1})" for i in self.found
        )
        super().__init__(
            f"{len(self.found)} X5-family units answered: {detail}. Pass "
            f"--port to choose one, or --scan to look again."
        )


@dataclass(frozen=True)
class DeviceIdentity:
    """What an Identity Reply said, and which port produced it."""

    port: str
    #: The reply fields, which carry the global channel. Kept whole rather
    #: than flattened, because :meth:`X5Bridge.identify` hands the same dict
    #: to the ``i`` screen and two shapes would drift.
    fields: Dict[str, Any]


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

    def __init__(
        self,
        midi_in,
        midi_out,
        *,
        channel: int = 0,
        description: str = "",
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self._in = midi_in
        self._out = midi_out
        #: 0-based global channel. The unit answers only on its own.
        self.channel = channel
        self.description = description
        self.timeout = timeout
        self._in.ignore_types(sysex=False, timing=True, active_sense=True)

    @classmethod
    def open(
        cls,
        port: str,
        *,
        recv_port: Optional[str] = None,
        channel: int = 0,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> "X5Bridge":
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
        return cls(
            midi_in,
            midi_out,
            channel=channel,
            description=f"{port} -> {listen}",
            timeout=timeout,
        )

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

    def request(
        self, outgoing: bytes, wanted: int, *, timeout: Optional[float] = None
    ) -> m.Packet:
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
                continue  # someone else's traffic on a shared port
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

    #: Kept as a class attribute for callers that reach for it here; the
    #: value itself lives at module level so a default argument can use it.
    PROBE_TIMEOUT = PROBE_TIMEOUT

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
    def connect(
        cls,
        *,
        config_path: str = cfg.DEFAULT_PATH,
        channel: Optional[int] = None,
        scan: bool = False,
        on_try: Optional[Callable[[str], None]] = None,
    ) -> "X5Bridge":
        """Open the unit, sweeping every port only when that is necessary.

        The normal path is **one** Identity Request, to the port remembered
        in ``config_path``. That is not only an optimisation. A sweep sends
        an Identity Request to *every* bidirectional port on the machine,
        which on a studio box with thirty of them takes seconds, prints
        thirty lines, and pings every piece of hardware on the chain once
        per launch -- and once the answer is known there is nothing left to
        learn from asking again.

        So: use the remembered port if there is one, sweep if there is not,
        and sweep on request. ``scan=True`` is what ``--scan`` reaches,
        which is what is needed after the unit moves to another port --
        USB re-enumeration renumbers ALSA clients out from under a saved
        name.

        A remembered port that does not answer is an **error**, not a
        licence to sweep. The guess is gone, but sweeping anyway would make
        a launch silently take the slow path for a reason the user did not
        ask about, and would then quietly overwrite the file it was asked to
        trust. Naming ``--scan`` says what happened and what to do about it.

        Ported from the sibling rxved's ``XvBridge.connect``, which was
        written the hard way: its first version called the sweep on every
        launch and its docstring claimed otherwise.
        """
        if not scan:
            remembered = cfg.load_last_port(config_path)
            if remembered:
                return cls._open_remembered(
                    remembered,
                    config_path=config_path,
                    channel=channel,
                    on_try=on_try,
                )
        return cls.autodetect(config_path=config_path, channel=channel, on_try=on_try)

    @classmethod
    def _open_remembered(
        cls,
        remembered: str,
        *,
        config_path: str,
        channel: Optional[int],
        on_try: Optional[Callable[[str], None]],
    ) -> "X5Bridge":
        """One round trip to the saved port. Never writes to the config.

        It does not re-save what is already there. The file is this
        function's *input*, so writing to it would make a plain launch
        mutate the thing it is being asked to trust.
        """
        if on_try is not None:
            on_try(remembered)
        try:
            bridge = cls.open(remembered, timeout=PROBE_TIMEOUT)
        except Exception:
            bridge = None
        if bridge is not None:
            try:
                fields = bridge.identify(timeout=PROBE_TIMEOUT)
            except Exception:
                fields = None
            if fields is not None and fields.get("is_x5_family"):
                return cls._finish(bridge, fields, channel)
            bridge.close()
        raise DeviceNotFound(
            f"nothing answered an Identity Request on the remembered port\n"
            f"  {remembered}\n"
            f"which {config_path} says is the X5. It may be powered off, on "
            f"a different port now (USB renumbers MIDI ports), or busy. "
            f"Re-run with --scan to probe every port and update {config_path}."
        )

    @classmethod
    def autodetect(
        cls,
        *,
        config_path: str = cfg.DEFAULT_PATH,
        channel: Optional[int] = None,
        on_try: Optional[Callable[[str], None]] = None,
    ) -> "X5Bridge":
        """Find an X5-family unit by asking every port, and remember it.

        Ports are tried best bet first: the one remembered from last time,
        then ports whose name mentions Korg or an X5, then the rest. Name
        hints only *order* the sweep -- the Identity Reply decides, because
        an X5DR on a DIN cable sits behind an interface whose name says
        nothing about it, which is how the one this was written against is
        connected.

        Every port is tried **even after one answers**, because two X5s on
        one chain is worth refusing over rather than picking one silently.

        This is what :meth:`connect` falls back to and what ``--scan``
        forces. The answer is saved, so the next launch need not repeat it.
        """
        found = cls._sweep(config_path=config_path, on_try=on_try)
        try:
            if not found:
                raise DeviceNotFound(
                    "no X5-family unit answered an Identity Request on any "
                    "port. Check the cable, that the unit is on, and that its "
                    "System Exclusive reception is enabled."
                )
            if len(found) > 1:
                raise AmbiguousDevice([identity for identity, _ in found])
            identity, bridge = found[0]
            found = []  # ownership of this one passes to the caller
            connected = cls._finish(bridge, identity.fields, channel)
        finally:
            # Every bridge still in `found` is a loser, or the winner on an
            # error path. Closing them here rather than at each raise is what
            # keeps a refusal from leaving MIDI ports open on the way out.
            for _identity, leftover in found:
                leftover.close()
        cfg.save_last_port(identity.port, config_path)
        return connected

    @classmethod
    def _sweep(
        cls,
        *,
        config_path: str,
        on_try: Optional[Callable[[str], None]],
    ) -> List[Tuple["DeviceIdentity", "X5Bridge"]]:
        """Ask every port, best bet first, and return what answered."""
        found: List[Tuple[DeviceIdentity, X5Bridge]] = []
        for port in cls._probe_order(config_path):
            if on_try is not None:
                on_try(port)
            hit = cls._try_port(port)
            if hit is not None:
                found.append(hit)
        return found

    @staticmethod
    def _probe_order(config_path: str) -> List[str]:
        """Ports to try, best bet first.

        One enumeration, not three: ``bidirectional_ports`` and
        ``likely_korg_ports`` each open their own pair of clients, and a
        sweep that enumerated the ALSA ports once per candidate would make
        the slow path slower still.
        """
        ins, outs = list_ports()
        both = set(ins) & set(outs)
        order: List[str] = []

        def add(name: str) -> None:
            if name in both and name not in order:
                order.append(name)

        remembered = cfg.load_last_port(config_path)
        if remembered:
            add(remembered)
        for name in outs:
            if any(hint in name.lower() for hint in _HINTS):
                add(name)
        for name in outs:
            add(name)
        return order

    @classmethod
    def _try_port(cls, port: str) -> Optional[Tuple["DeviceIdentity", "X5Bridge"]]:
        """One Identity Request on one port.

        Every failure becomes "nothing here", because during a sweep that
        is right: ports get taken by other applications, vanish between
        enumeration and open, or belong to hardware that dislikes being
        written to, and none of that should stop the search.
        """
        if "Midi Through" in port:
            # A MIDI-Thru port hands our own bytes back. Matching an
            # Identity *Reply* already rejects that, and skipping it here
            # saves opening it at all.
            return None
        try:
            bridge = cls.open(port, timeout=PROBE_TIMEOUT)
        except Exception:
            return None
        try:
            fields = bridge.identify(timeout=PROBE_TIMEOUT)
        except Exception:
            fields = None
        if fields is None or not fields.get("is_x5_family"):
            bridge.close()
            return None
        # Left open: the caller needs a working bridge, and reopening the
        # port it just proved is the instrument would be a second round of
        # open/close for nothing.
        return DeviceIdentity(port=port, fields=fields), bridge

    @staticmethod
    def _finish(bridge: "X5Bridge", fields: dict, channel: Optional[int]) -> "X5Bridge":
        """A bridge aimed at the unit that just identified itself.

        The global channel is set here rather than only when the caller
        gave none: an explicit ``--midi-channel`` has to be applied on the
        remembered path too, where ``open()`` was called without one and
        the bridge is still sitting on its default of channel 0. Leaving
        it to ``open``'s argument dropped the override on exactly the path
        that does not sweep.

        The discovery timeout is short on purpose -- a port that is not the
        instrument should cost as little as possible -- but it must not
        become the session's. Every later request that does not name its own
        would otherwise run at the probe's timeout rather than the working
        one.
        """
        bridge.timeout = DEFAULT_TIMEOUT
        bridge.channel = fields["channel"] if channel is None else channel
        return bridge

    def current_program(self, *, timeout: Optional[float] = None) -> bytes:
        """The 164 bytes of the program the unit is on. Silent.

        The most dependable request on this machine: it answered every time
        it was tried, where the bulk dumps sometimes refuse.
        """
        packet = self.request(
            m.current_program_dump_request(self.channel),
            m.Function.PROGRAM_DUMP,
            timeout=timeout,
        )
        return dumps.parse_program_dump(packet)

    def current_combination(self, *, timeout: Optional[float] = None) -> bytes:
        """The 136 bytes of the combination edit buffer. Silent."""
        packet = self.request(
            m.combination_parameter_dump_request(self.channel),
            m.Function.COMBINATION_PARAMETER_DUMP,
            timeout=timeout,
        )
        data = m.unpack7(packet.payload)
        if len(data) != dumps.COMBINATION_RECORD:
            raise ValueError(
                f"combination edit buffer is {len(data)} bytes, not "
                f"{dumps.COMBINATION_RECORD}"
            )
        return data

    # --- operations ----------------------------------------------------------

    def multi_setup(self, *, timeout: Optional[float] = None) -> "dumps.MultiDump":
        """The 16-part multi setup. Read-only, and **makes no sound**.

        Asked for with function 0x33, which the X5/X5D Owner's Manual
        documents and which a real X5DR answered on 2026-10-05 -- so this
        is no longer the thing TODO item 5 said was unreachable without
        knowing the request code. See ``docs/RESOLUTION_NOTES.md``.

        Not offered by the browser: a multi setup is a routing table for
        sixteen MIDI channels, not a sound, and x5ded's two panes are
        banks and slots. It is here because it is now reachable and
        somebody will want it.
        """
        packet = self.request(
            m.multi_dump_request(self.channel),
            m.Function.MULTI_DUMP,
            timeout=timeout,
        )
        return dumps.parse_multi(packet)

    def global_settings(self, *, timeout: Optional[float] = None) -> bytes:
        """The 33-byte global settings payload. Read-only, silent."""
        packet = self.request(
            m.global_dump_request(self.channel),
            m.Function.GLOBAL_DUMP,
            timeout=timeout,
        )
        if len(packet.payload) != 33:
            raise ValueError(
                f"global settings payload is {len(packet.payload)} bytes, not 33"
            )
        return bytes(packet.payload)

    def multi_setup_data(self, *, timeout: Optional[float] = None) -> bytes:
        """The 35-byte multi setup data payload. Read-only, silent."""
        packet = self.request(
            m.multi_setup_request(self.channel),
            m.Function.MULTI_SETUP_DUMP,
            timeout=timeout,
        )
        if len(packet.payload) != 35:
            raise ValueError(
                f"multi setup data payload is {len(packet.payload)} bytes, not 35"
            )
        return bytes(packet.payload)

    def read_bank_dump(
        self, bank_id: str, *, timeout: Optional[float] = None
    ) -> dumps.BulkDump:
        """The raw records of a bank dump, read-only and silent.

        Refuses Bank G before reading. This is the one read the backup and
        the name path share, so they cannot drift.
        """
        entry = banks.bank(bank_id)
        if bank_id == "G":
            raise LookupError(
                f"{entry.label} cannot be dumped: it is read-only General "
                f"MIDI, and the X5D offers no request for it. Its names are "
                f"the standard GM set."
            )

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
                f"no bank {bank_id!r}; have {', '.join(banks.bank_ids())}"
            )
        packet = self.request(
            outgoing, wanted, timeout=DUMP_TIMEOUT if timeout is None else timeout
        )
        return dumps.parse_bulk(packet)

    def read_bank_names(
        self, bank_id: str, *, timeout: Optional[float] = None
    ) -> Dict[int, str]:
        """Every name in a bank. Read-only, and **makes no sound**.

        One message for the whole bank; there is no way to ask for a single
        name. Bank G is General MIDI and is not dumped -- its names are the
        GM set and do not change, so asking would gain nothing even if the
        machine offered it.
        """
        return self.read_bank_dump(bank_id, timeout=timeout).names()

    def select(self, entry: banks.Slot, *, channel: Optional[int] = None) -> None:
        """Select a program or combination. **This changes the sound.**

        The unit is switched to the matching play mode first, since it does
        not report its mode: Program Play (2) for Bank A/G, Combination Play
        (0) for combinations. Then Bank Select (CC#0/CC#32) is sent for
        programs per the Owner's Manual table before the Program Change.
        Combinations use a bare Program Change. A refused mode switch aborts
        before anything audible is sent.
        """
        target = self.channel if channel is None else channel
        if not 0 <= target <= 15:
            raise ValueError(f"channel {target} is outside 0-15")
        self._set_mode(
            m.Mode.PROGRAM if entry.bank.kind == "program" else m.Mode.COMBINATION
        )
        sel = banks.bank_select(entry)
        if sel is None:
            self._out.send_message([0xC0 | target, entry.program_change])
            time.sleep(SEND_GAP)
            return
        cc0, cc32, pc = sel
        self._out.send_message([0xB0 | target, 0x00, cc0])
        time.sleep(SEND_GAP)
        self._out.send_message([0xB0 | target, 0x20, cc32])
        time.sleep(SEND_GAP)
        self._out.send_message([0xC0 | target, pc])
        time.sleep(SEND_GAP)

    # --- write-side operations -------------------------------------------------

    def switch_mode(self, mode: int, *, timeout: Optional[float] = None) -> None:
        """Switch the unit's operating mode.

        Accepts only COMBINATION (0), PROGRAM (2), MULTI (4). The unit does
        not report its current mode.
        """
        accepted = {m.Mode.COMBINATION, m.Mode.PROGRAM, m.Mode.MULTI}
        if mode not in accepted:
            raise ValueError(
                "mode must be one of COMBINATION (0), PROGRAM (2), MULTI (4)"
            )
        self._set_mode(mode, timeout=timeout)

    def _set_mode(self, mode: int, *, timeout: Optional[float] = None) -> None:
        """Ask the unit to switch mode; the reply is DATA LOAD COMPLETED.

        The write requests are accepted only in the matching edit mode:
        Program Edit (3) for programs, Combination Edit (1) for combinations,
        Multi (4) for the Multi setup. The mode change is part of the write
        fence, not a data write.
        """
        self.request(
            m.mode_change(mode, self.channel),
            m.Function.DATA_LOAD_COMPLETED,
            timeout=timeout,
        )

    def write_program_record(
        self, record: bytes, destination: int, *, timeout: Optional[float] = None
    ) -> None:
        """Write a program record to internal memory at ``destination`` (0-99).

        The two-message write sequence:

        1. PROGRAM PARAMETER DUMP (0x40) → DATA LOAD COMPLETED (0x23) / ERROR (0x24)
        2. PROGRAM WRITE REQUEST (0x11) → WRITE COMPLETED (0x21) / ERROR (0x22)

        Then read back and verify the write.
        """
        if not 0 <= destination <= 99:
            raise ValueError(f"program destination must be 0-99, got {destination}")
        if len(record) != dumps.PROGRAM_RECORD:
            raise ValueError(
                f"program record must be {dumps.PROGRAM_RECORD} bytes, "
                f"got {len(record)}"
            )

        self._set_mode(m.Mode.PROGRAM_EDIT, timeout=timeout)
        try:
            # Message 1: dump into edit buffer
            dump_frame = write.program_parameter_dump(record, self.channel)
            self.request(dump_frame, m.Function.DATA_LOAD_COMPLETED, timeout=timeout)

            # Message 2: write to internal memory
            write_frame = write.program_write_request(destination, self.channel)
            self.request(write_frame, m.Function.WRITE_COMPLETED, timeout=timeout)
        finally:
            # The panel's play mode is the useful state to leave behind.
            with contextlib.suppress(Exception):
                self._set_mode(m.Mode.PROGRAM, timeout=timeout)

        # Read back and verify
        bulk = self.read_bank_dump("A", timeout=timeout)
        if bulk.record_size != dumps.PROGRAM_RECORD:
            raise WriteVerificationError("read-back bank has wrong record size")
        if destination >= len(bulk.records):
            raise WriteVerificationError(
                f"read-back bank has only {len(bulk.records)} records"
            )

        read_record = bulk.records[destination]
        if len(read_record) != len(record):
            raise WriteVerificationError(
                f"record[{destination}] length mismatch: "
                f"sent {len(record)} bytes, read {len(read_record)}"
            )
        if read_record != record:
            # Find first differing byte
            for i, (a, b) in enumerate(zip(record, read_record, strict=True)):
                if a != b:
                    raise WriteVerificationError(
                        f"record[{destination}] byte {i} differs: "
                        f"sent {a:#04x} != read {b:#04x}"
                    )
            # If all bytes match but lengths differ
            raise WriteVerificationError(f"record[{destination}] length mismatch")

    def write_combination_record(
        self, record: bytes, destination: int, *, timeout: Optional[float] = None
    ) -> None:
        """Write a combination record to internal memory at ``destination`` (0-99).

        Similar to :meth:`write_program_record` but for combination data.
        """
        if not 0 <= destination <= 99:
            raise ValueError(f"combination destination must be 0-99, got {destination}")
        if len(record) != dumps.COMBINATION_RECORD:
            raise ValueError(
                f"combination record must be {dumps.COMBINATION_RECORD} bytes, "
                f"got {len(record)}"
            )

        self._set_mode(m.Mode.COMBINATION_EDIT, timeout=timeout)
        try:
            # Message 1: dump into edit buffer
            dump_frame = write.combination_parameter_dump(record, self.channel)
            self.request(dump_frame, m.Function.DATA_LOAD_COMPLETED, timeout=timeout)

            # Message 2: write to internal memory
            write_frame = write.combination_write_request(destination, self.channel)
            self.request(write_frame, m.Function.WRITE_COMPLETED, timeout=timeout)
        finally:
            with contextlib.suppress(Exception):
                self._set_mode(m.Mode.COMBINATION, timeout=timeout)

        # Read back and verify
        bulk = self.read_bank_dump("C", timeout=timeout)
        if bulk.record_size != dumps.COMBINATION_RECORD:
            raise WriteVerificationError("read-back bank has wrong record size")
        if destination >= len(bulk.records):
            raise WriteVerificationError(
                f"read-back bank has only {len(bulk.records)} records"
            )

        read_record = bulk.records[destination]
        if len(read_record) != len(record):
            raise WriteVerificationError(
                f"combination record[{destination}] length mismatch: "
                f"sent {len(record)} bytes, read {len(read_record)}"
            )
        if read_record != record:
            for i, (a, b) in enumerate(zip(record, read_record, strict=True)):
                if a != b:
                    raise WriteVerificationError(
                        f"combination record[{destination}] byte {i} differs: "
                        f"sent {a:#04x} != read {b:#04x}"
                    )
            raise WriteVerificationError(
                f"combination record[{destination}] length mismatch"
            )

    def load_program_edit_buffer(
        self, record: bytes, *, timeout: Optional[float] = None
    ) -> None:
        """Load a program record into the edit buffer (message 1 only).

        Mode Change into ``Mode.PROGRAM_EDIT``, then
        ``write.program_parameter_dump`` (0x40), expecting
        ``Function.DATA_LOAD_COMPLETED``.  ``DeviceRefused`` propagates:
        the unit answered, which is information.  Nothing is stored (no
        ``0x11`` write request) and the play mode is **not** restored --
        the caller owns the fence.  Whether ``current_program()`` reads
        back what was loaded is not established (decision 4); callers
        compare and name offsets, never claiming success over an
        untrusted read-back.
        """
        if len(record) != dumps.PROGRAM_RECORD:
            raise ValueError(
                f"program record must be {dumps.PROGRAM_RECORD} bytes, "
                f"got {len(record)}"
            )
        self._set_mode(m.Mode.PROGRAM_EDIT, timeout=timeout)
        dump_frame = write.program_parameter_dump(record, self.channel)
        self.request(dump_frame, m.Function.DATA_LOAD_COMPLETED, timeout=timeout)

    def load_combination_edit_buffer(
        self, record: bytes, *, timeout: Optional[float] = None
    ) -> None:
        """Load a combination record into the edit buffer (message 1 only).

        Mode Change into ``Mode.COMBINATION_EDIT``, then
        ``write.combination_parameter_dump`` (0x49), expecting
        ``Function.DATA_LOAD_COMPLETED``.  ``DeviceRefused`` propagates.
        Nothing is stored (no ``0x1A`` write request) and the play mode
        is **not** restored -- the caller owns the fence.  The read-back
        is settled here: ``current_combination`` reads the combination
        edit buffer.
        """
        if len(record) != dumps.COMBINATION_RECORD:
            raise ValueError(
                f"combination record must be {dumps.COMBINATION_RECORD} bytes, "
                f"got {len(record)}"
            )
        self._set_mode(m.Mode.COMBINATION_EDIT, timeout=timeout)
        dump_frame = write.combination_parameter_dump(record, self.channel)
        self.request(dump_frame, m.Function.DATA_LOAD_COMPLETED, timeout=timeout)

    def audition_notes(
        self,
        *,
        notes: Tuple[int, ...] = (48, 60, 67, 72),
        velocity: int = 100,
        hold: float = 0.12,
        gap: float = 0.05,
    ) -> None:
        """Play the audition phrase C3/C4/G4/C5.

        Channel Voice note-ons/offs on :attr:`channel`, velocity 100,
        short holds, then -- in a ``finally`` -- every note-off plus
        CC 123 (all notes off).  ``SEND_GAP`` is used between messages.
        """
        use = self.channel
        if not 0 <= use <= 15:
            raise ValueError(f"channel {use} is outside 0-15")
        on_status = 0x90 | use
        off_status = 0x80 | use
        cc_status = 0xB0 | use
        try:
            for note in notes:
                self._send(bytes([on_status, note & 0x7F, velocity & 0x7F]))
                time.sleep(hold)
                self._send(bytes([off_status, note & 0x7F, 0]))
                time.sleep(gap)
        finally:
            for note in notes:
                self._send(bytes([off_status, note & 0x7F, 0]))
            self._send(bytes([cc_status, 123, 0]))

    def write_multi_setup(
        self, payload: bytes, *, timeout: Optional[float] = None
    ) -> None:
        """Write a Multi Setup payload (35 bytes) into the edit buffer.

        **No internal storage:** the X5DR does not write Multi setups to memory.
        This loads the data into the edit buffer for later upload via the unit.
        """
        if len(payload) != 35:
            raise ValueError(
                f"multi setup payload must be 35 bytes, got {len(payload)}"
            )

        self._set_mode(m.Mode.MULTI, timeout=timeout)
        # Message 1: dump into edit buffer
        dump_frame = write.multi_setup_dump(payload, self.channel)
        self.request(dump_frame, m.Function.DATA_LOAD_COMPLETED, timeout=timeout)

        # Read back and verify
        packet = self.request(
            m.multi_setup_request(self.channel),
            m.Function.MULTI_SETUP_DUMP,
            timeout=timeout,
        )
        read_payload = packet.payload
        if read_payload != payload:
            raise WriteVerificationError("multi setup read-back mismatch")

    def write_multi_exp(self, body: bytes, *, timeout: Optional[float] = None) -> None:
        """Write a Multi Expansion payload (208 bytes) into the edit buffer.

        **No internal storage:** the X5DR does not write Multi setups to memory.
        This loads the data into the edit buffer for later upload via the unit.
        """
        if len(body) != 208:
            raise ValueError(f"multi exp body must be 208 bytes, got {len(body)}")

        self._set_mode(m.Mode.MULTI, timeout=timeout)
        # Message 1: dump into edit buffer
        dump_frame = write.multi_exp_dump(body, self.channel)
        self.request(dump_frame, m.Function.DATA_LOAD_COMPLETED, timeout=timeout)

        # Read back and verify
        packet = self.request(
            m.multi_dump_request(self.channel), m.Function.MULTI_DUMP, timeout=timeout
        )
        read_data = m.unpack7(packet.payload)
        if len(read_data) != 208:
            raise WriteVerificationError(
                f"multi exp read-back has wrong size: {len(read_data)}"
            )
        if read_data != body:
            raise WriteVerificationError("multi exp read-back mismatch")
