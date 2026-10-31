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

"""Pure frame builders for the write path."""

import pytest

from x5 import dumps, write
from x5 import messages as m


class TestWritePath:
    def test_program_parameter_dump_round_trip(self):
        record = bytearray(dumps.PROGRAM_RECORD)
        record[: m.NAME_LEN] = bytes(m.encode_name("WriteTest"))
        frame = write.program_parameter_dump(bytes(record), channel=0)
        # F0 42 ch 36 40 + 188 bytes packed + F7
        assert len(frame) == 1 + 4 + 188 + 1  # 194
        packet = m.parse(frame)
        assert packet is not None
        assert packet.function == m.Function.PROGRAM_DUMP
        unpacked = m.unpack7(packet.payload)
        assert unpacked == bytes(record)
        assert len(unpacked) == dumps.PROGRAM_RECORD

    def test_combination_parameter_dump_round_trip(self):
        record = bytearray(dumps.COMBINATION_RECORD)
        record[: m.NAME_LEN] = bytes(m.encode_name("CombTest"))
        frame = write.combination_parameter_dump(bytes(record), channel=0)
        packet = m.parse(frame)
        assert packet is not None
        assert packet.function == m.Function.COMBINATION_PARAMETER_DUMP
        # packed size 156 bytes
        assert len(packet.payload) == 156
        unpacked = m.unpack7(packet.payload)
        assert unpacked == bytes(record)
        assert len(unpacked) == dumps.COMBINATION_RECORD

    def test_program_write_request_exact_bytes(self):
        frame = write.program_write_request(99, channel=0)
        assert bytes(frame) == bytes([0xF0, 0x42, 0x30, 0x36, 0x11, 0x00, 0x63, 0xF7])
        with pytest.raises((m.ProtocolError, ValueError)):
            write.program_write_request(100)
        with pytest.raises((m.ProtocolError, ValueError)):
            write.program_write_request(-1)

    def test_combination_write_request_exact_bytes(self):
        frame = write.combination_write_request(0, channel=0)
        assert bytes(frame) == bytes([0xF0, 0x42, 0x30, 0x36, 0x1A, 0x00, 0x00, 0xF7])
        with pytest.raises((m.ProtocolError, ValueError)):
            write.combination_write_request(100)

    def test_multi_setup_dump_from_data_round_trip(self):
        leading = 0
        data = bytes([i & 0x7F for i in range(29)])
        frame = write.multi_setup_dump_from_data(leading, data, channel=0)
        packet = m.parse(frame)
        assert packet is not None
        assert packet.function == m.Function.MULTI_SETUP_DUMP
        assert len(packet.payload) == 35  # 1 leading + 34 packed
        lead, unpacked = m.split_bulk(packet.payload)
        assert lead == leading
        assert unpacked == data

    def test_multi_exp_dump_round_trip(self):
        body = bytes([i & 0x7F for i in range(208)])
        frame = write.multi_exp_dump(body, channel=0)
        packet = m.parse(frame)
        assert packet is not None
        assert packet.function == m.Function.MULTI_DUMP
        assert len(packet.payload) == 238  # 208 bytes packed = 238
        unpacked = m.unpack7(packet.payload)
        assert unpacked == body

    def test_wrong_record_sizes_are_refused(self):
        with pytest.raises((m.ProtocolError, ValueError)):
            write.program_parameter_dump(bytes(163))
        with pytest.raises((m.ProtocolError, ValueError)):
            write.program_parameter_dump(bytes(165))
        with pytest.raises((m.ProtocolError, ValueError)):
            write.combination_parameter_dump(bytes(135))
        with pytest.raises((m.ProtocolError, ValueError)):
            write.combination_parameter_dump(bytes(137))

    def test_parameter_change_frame_exact(self):
        frame = write.parameter_change(0, 0, channel=0)
        assert bytes(frame) == bytes(
            [0xF0, 0x42, 0x30, 0x36, 0x41, 0x00, 0x00, 0x00, 0x00, 0xF7]
        )

    def test_parameter_change_payloads(self):
        frame = write.parameter_change(0x1234, 0x0055, channel=0)
        packet = m.parse(frame)
        assert packet is not None
        assert packet.function == m.Function.PARAMETER_CHANGE
        assert list(packet.payload) == [0x34, 0x24, 0x55, 0x00]

    def test_parameter_change_negative_one(self):
        frame = write.parameter_change(0, -1, channel=0)
        packet = m.parse(frame)
        assert packet is not None
        assert list(packet.payload)[2:4] == [0x7F, 0x7F]

    def test_parameter_change_out_of_range(self):
        with pytest.raises(ValueError):
            write.parameter_change(0x4000, 0)
        with pytest.raises(ValueError):
            write.parameter_change(-1, 0)
        with pytest.raises(ValueError):
            write.parameter_change(0, -8193)
        with pytest.raises(ValueError):
            write.parameter_change(0, 8192)

    def test_parameter_change_positive_max(self):
        frame = write.parameter_change(0, 8191, channel=0)
        packet = m.parse(frame)
        assert packet is not None
        assert list(packet.payload)[2:4] == [0x7F, 0x3F]

    def test_parameter_change_parse_back(self):
        frame = write.parameter_change(0x0001, 1234, channel=0)
        packet = m.parse(frame)
        assert packet is not None
        assert packet.function == m.Function.PARAMETER_CHANGE
        assert len(packet.payload) == 4
