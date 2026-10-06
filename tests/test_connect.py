# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# x5ded is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 3 of the License, or (at your option) any later
# version.
#
# x5ded is distributed in the hope that it will be useful, but WITHOUT ANY
# WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU General Public License for more
# details.

"""Discovery: the remembered port, and the sweep that is only a fallback.

Ported in the same shape as the sibling rxved's tests/test_connect.py,
which exist because `XvBridge.autodetect` had no test at all -- and while
it had none, it swept every MIDI port on the machine on every single
launch, against a docstring that claimed the remembered port turned the
common case into one round trip.

No hardware and no MIDI ports here: `_try_port` and `list_ports` are
stubbed with what they would have found.
"""

import pytest

from x5 import bridge as b
from x5 import config as cfg

X5_PORT = "U2MIDI Pro:U2MIDI Pro MIDI 1 56:0"
OTHER_PORT = "Scarlett 18i8 USB:Scarlett 18i8 USB MIDI 1 24:0"
THIRD_PORT = "K-2 MK II:K-2 MK II MIDI 1 52:0"


class _FakeBridge:
    """Stands in for an opened bridge. Closes are counted, not needed."""

    def __init__(self, description: str, *, answers: bool) -> None:
        self.description = description
        #: False models a port that stays silent, which on this protocol is
        #: indistinguishable from a unit that is off.
        self.answers = answers
        self.channel = 0
        self.timeout = b.DEFAULT_TIMEOUT
        self.closed = False

    def identify(self, *, timeout=None):
        if not self.answers:
            return None
        return {
            "channel": 2,
            "manufacturer": 0x42,
            "family": (0x36, 0x00),
            "is_korg": True,
            "is_x5_family": True,
        }

    def close(self) -> None:
        self.closed = True


class _Probe:
    """Records what was opened and what answered.

    `answering` maps a port name to whether an X5 answers there. A port
    left out is not even opened for identification; one mapped to False is
    opened and stays silent, which is the case that has to be told apart
    from a hit.
    """

    def __init__(self, answering, *, ports=None):
        self.answering = answering
        self.ports = ports if ports is not None else list(answering)
        self.tried = []
        self.swept = 0
        self.opened = []
        self.made = []

    def install(self, monkeypatch):
        probe = self

        def fake_list_ports():
            return list(probe.ports), list(probe.ports)

        def fake_open(cls, port, *, recv_port=None, channel=0, timeout=None):
            probe.opened.append(port)
            bridge = _FakeBridge(port, answers=bool(probe.answering.get(port)))
            probe.made.append(bridge)
            return bridge

        def fake_try_port(cls, port):
            probe.tried.append(port)
            if not probe.answering.get(port):
                return None
            bridge = fake_open(cls, port)
            return b.DeviceIdentity(port=port, fields=bridge.identify()), bridge

        def fake_sweep(cls, *, config_path, on_try=None):
            # Mirrors the real one so ordering is exercised rather than
            # stubbed away: `_probe_order` decides what comes first.
            probe.swept += 1
            found = []
            for name in cls._probe_order(config_path):
                if on_try is not None:
                    on_try(name)
                probe.tried.append(name)
                if not probe.answering.get(name):
                    continue
                bridge = fake_open(cls, name)
                found.append(
                    (b.DeviceIdentity(port=name, fields=bridge.identify()), bridge)
                )
            return found

        monkeypatch.setattr(b, "list_ports", fake_list_ports)
        monkeypatch.setattr(b.X5Bridge, "open", classmethod(fake_open))
        monkeypatch.setattr(b.X5Bridge, "_try_port", classmethod(fake_try_port))
        monkeypatch.setattr(b.X5Bridge, "_sweep", classmethod(fake_sweep))
        return probe

    def unclosed(self):
        """Bridges that were opened and never closed."""
        return [x.description for x in self.made if not x.closed]


def _config(tmp_path, **settings):
    path = str(tmp_path / "config.toml")
    for key, value in settings.items():
        cfg.update(path, **{key: value})
    return path


# --- the normal path: trust the config ---------------------------------------


class TestTheRememberedPort:
    def test_it_is_used_without_sweeping(self, monkeypatch, tmp_path):
        """One Identity Request to the saved port, and nothing else.

        The whole point: a sweep pings every MIDI device on the machine once
        per launch, and takes seconds on a box with thirty ports.
        """
        path = _config(tmp_path, port=X5_PORT)
        probe = _Probe({X5_PORT: True, OTHER_PORT: False}).install(monkeypatch)

        bridge = b.X5Bridge.connect(config_path=path)

        assert probe.swept == 0, "swept every port when the answer was on file"
        assert probe.opened == [X5_PORT], "opened something other than the saved port"
        assert bridge.channel == 2

    def test_it_adopts_the_channel_the_unit_reports(self, monkeypatch, tmp_path):
        """Not the one in the config file, which may be stale."""
        path = _config(tmp_path, port=X5_PORT, channel=0)
        _Probe({X5_PORT: True}).install(monkeypatch)

        bridge = b.X5Bridge.connect(config_path=path)

        assert bridge.channel == 2

    def test_an_explicit_channel_wins(self, monkeypatch, tmp_path):
        path = _config(tmp_path, port=X5_PORT)
        _Probe({X5_PORT: True}).install(monkeypatch)

        bridge = b.X5Bridge.connect(config_path=path, channel=9)

        assert bridge.channel == 9

    def test_it_does_not_rewrite_the_config(self, monkeypatch, tmp_path):
        """The file is this path's *input*.

        Rewriting it unchanged would make a plain launch mutate the thing
        it was asked to trust, and any later change to what is stored would
        be invisible in a diff.
        """
        path = _config(tmp_path, port=X5_PORT)
        _Probe({X5_PORT: True}).install(monkeypatch)

        b.X5Bridge.connect(config_path=path)

        assert cfg.load_last_port(path) == X5_PORT

    def test_the_session_timeout_is_not_the_probe_timeout(self, monkeypatch, tmp_path):
        """A short discovery timeout must not become the working one.

        Otherwise every later request that does not name its own runs at
        half a second, and a slow but working connection looks like a
        timeout on every single call.
        """
        path = _config(tmp_path, port=X5_PORT)
        _Probe({X5_PORT: True}).install(monkeypatch)

        bridge = b.X5Bridge.connect(config_path=path)

        assert bridge.timeout == b.DEFAULT_TIMEOUT
        assert bridge.timeout != b.PROBE_TIMEOUT

    def test_a_dead_remembered_port_errors_naming_scan(self, monkeypatch, tmp_path):
        """Not a licence to sweep.

        Sweeping here would make every later launch silently take the slow
        path for a reason nobody asked about, and would overwrite the file
        that was just found wrong.
        """
        path = _config(tmp_path, port=X5_PORT)
        probe = _Probe({X5_PORT: False, OTHER_PORT: True}).install(monkeypatch)

        with pytest.raises(b.DeviceNotFound) as caught:
            b.X5Bridge.connect(config_path=path)

        assert probe.swept == 0
        assert "--scan" in str(caught.value)
        assert X5_PORT in str(caught.value)

    def test_a_silent_port_leaves_nothing_open(self, monkeypatch, tmp_path):
        path = _config(tmp_path, port=X5_PORT)
        probe = _Probe({X5_PORT: False}).install(monkeypatch)

        with pytest.raises(b.DeviceNotFound):
            b.X5Bridge.connect(config_path=path)

        assert probe.unclosed() == []


# --- the fallback: sweep -----------------------------------------------------


class TestTheSweep:
    def test_it_runs_when_nothing_is_remembered(self, monkeypatch, tmp_path):
        path = _config(tmp_path)
        probe = _Probe({OTHER_PORT: True, X5_PORT: True}).install(monkeypatch)

        with pytest.raises(b.AmbiguousDevice):
            b.X5Bridge.connect(config_path=path)

        assert probe.swept == 1
        assert set(probe.tried) == {OTHER_PORT, X5_PORT}

    def test_it_runs_when_asked_for(self, monkeypatch, tmp_path):
        """--scan: needed after the unit moves to a renumbered port."""
        path = _config(tmp_path, port=X5_PORT)
        probe = _Probe({X5_PORT: True, OTHER_PORT: False}).install(monkeypatch)

        b.X5Bridge.connect(config_path=path, scan=True)

        assert probe.swept == 1
        assert set(probe.tried) == {X5_PORT, OTHER_PORT}

    def test_it_remembers_what_it_found(self, monkeypatch, tmp_path):
        path = _config(tmp_path)
        _Probe({X5_PORT: True}, ports=[OTHER_PORT, X5_PORT]).install(monkeypatch)

        b.X5Bridge.connect(config_path=path)

        assert cfg.load_last_port(path) == X5_PORT

    def test_the_next_launch_does_not_sweep(self, monkeypatch, tmp_path):
        """The end the whole thing is for: one sweep, then never again."""
        path = _config(tmp_path)
        first = _Probe({X5_PORT: True}, ports=[OTHER_PORT, X5_PORT])
        first.install(monkeypatch)
        b.X5Bridge.connect(config_path=path)
        assert first.swept == 1

        second = _Probe({X5_PORT: True}, ports=[OTHER_PORT, X5_PORT])
        second.install(monkeypatch)
        b.X5Bridge.connect(config_path=path)

        assert second.swept == 0
        assert second.opened == [X5_PORT]

    def test_the_remembered_port_is_tried_first(self, monkeypatch, tmp_path):
        """Cheapest first, so a hit costs one probe rather than twenty."""
        path = _config(tmp_path, port=THIRD_PORT)
        probe = _Probe({X5_PORT: True, THIRD_PORT: True}, ports=None)
        probe.ports = [OTHER_PORT, X5_PORT, THIRD_PORT]
        probe.install(monkeypatch)

        with pytest.raises(b.AmbiguousDevice):
            b.X5Bridge.connect(config_path=path, scan=True)

        assert probe.tried[0] == THIRD_PORT

    def test_a_name_hint_orders_the_sweep(self, monkeypatch, tmp_path):
        """Korg-ish names go before the rest. They never decide."""
        path = _config(tmp_path)
        korgish = "Korg Korg MIDI 1 30:0"
        probe = _Probe({}, ports=[OTHER_PORT, korgish])
        probe.install(monkeypatch)

        with pytest.raises(b.DeviceNotFound):
            b.X5Bridge.connect(config_path=path)

        assert probe.tried == [korgish, OTHER_PORT]

    def test_nothing_answered(self, monkeypatch, tmp_path):
        path = _config(tmp_path)
        _Probe({OTHER_PORT: False}).install(monkeypatch)

        with pytest.raises(b.DeviceNotFound):
            b.X5Bridge.connect(config_path=path)

    def test_two_units_is_refused_rather_than_guessed(self, monkeypatch, tmp_path):
        """Picking one of two would send a program change to an
        instrument the user did not choose."""
        path = _config(tmp_path)
        probe = _Probe({X5_PORT: True, OTHER_PORT: True}).install(monkeypatch)

        with pytest.raises(b.AmbiguousDevice) as caught:
            b.X5Bridge.connect(config_path=path)

        assert len(caught.value.found) == 2
        assert "--port" in str(caught.value)
        assert probe.unclosed() == [], "a refusal left MIDI ports open"


class TestProbeOrder:
    def test_the_remembered_port_goes_first(self, monkeypatch, tmp_path):
        path = _config(tmp_path, port=THIRD_PORT)
        _Probe({}, ports=[OTHER_PORT, X5_PORT, THIRD_PORT]).install(monkeypatch)

        assert b.X5Bridge._probe_order(path) == [
            THIRD_PORT,
            OTHER_PORT,
            X5_PORT,
        ]

    def test_nothing_is_remembered_on_a_first_run(self, monkeypatch, tmp_path):
        path = _config(tmp_path)
        _Probe({}, ports=[OTHER_PORT, X5_PORT]).install(monkeypatch)

        assert b.X5Bridge._probe_order(path) == [OTHER_PORT, X5_PORT]

    def test_a_stale_remembered_port_is_not_probed(self, monkeypatch, tmp_path):
        """A port name that no longer exists is dropped, not sent to
        open_port and raised on."""
        path = _config(tmp_path, port="Gone:Gone MIDI 1 99:0")
        _Probe({}, ports=[OTHER_PORT]).install(monkeypatch)

        assert b.X5Bridge._probe_order(path) == [OTHER_PORT]

    def test_output_only_ports_are_left_out(self, monkeypatch, tmp_path):
        """A port we can send to but not hear from cannot answer, and asking
        it would waste the probe timeout."""
        path = _config(tmp_path)

        def ports():
            return [OTHER_PORT], [OTHER_PORT, "Out Only:Out 1"]

        monkeypatch.setattr(b, "list_ports", ports)
        assert b.X5Bridge._probe_order(path) == [OTHER_PORT]
