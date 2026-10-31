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

"""The wire format.

The packing tests are the ones that matter. Everything else in x5ded rests
on getting eight-bytes-to-seven right, and the failure mode is not an
exception -- it is names that are *nearly* correct, which reads as a
character-set problem and is not.

Names here are invented, per CLAUDE.md.
"""

import pytest

from x5 import messages as m


class TestPacking:
    """Eight bytes carry seven. Bit k of the first is the top bit of the
    k-th after it."""

    def test_round_trip(self):
        for data in (
            b"",
            b"\x01",
            bytes(range(7)),
            bytes(range(64)),
            bytes([0xFF] * 20),
            bytes([0x80, 0x00] * 15),
        ):
            assert m.unpack7(m.pack7(data)) == data

    def test_seven_plain_bytes_become_eight(self):
        assert len(m.pack7(bytes(7))) == 8

    def test_the_high_bits_byte_leads(self):
        packed = m.pack7(bytes([0x80, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]))
        assert packed[0] == 0x01  # bit 0 -> first data byte
        assert packed[1] == 0x00  # stripped of its top bit

    def test_the_bit_is_the_one_for_that_position(self):
        packed = m.pack7(bytes([0x00, 0x00, 0x80, 0x00, 0x00, 0x00, 0x00]))
        assert packed[0] == 0x04  # bit 2 -> third data byte

    def test_a_short_final_group_is_fine(self):
        data = bytes(range(10))  # one full group plus three
        assert m.unpack7(m.pack7(data)) == data

    def test_packed_data_with_bit_seven_set_is_refused(self):
        """That cannot have come off a MIDI wire."""
        with pytest.raises(m.ProtocolError):
            m.unpack7(bytes([0x00, 0x80]))


class TestLeadingByte:
    """A bulk dump has one byte before the packing starts.

    Getting this wrong is the project's worst failure mode: it does not
    raise, it shifts the stream by one byte and corrupts roughly one in
    eight. A dump whose first program is "Black Duck" then decodes as
    "Black .u.k", which looks like an encoding problem.
    """

    def test_split_returns_the_byte_and_the_rest(self):
        payload = bytes([0x2A]) + m.pack7(b"Woven Bell")
        leading, data = m.split_bulk(payload)
        assert leading == 0x2A
        assert data[:10] == b"Woven Bell"

    def test_ignoring_it_corrupts_rather_than_failing(self):
        """The point of split_bulk, demonstrated."""
        payload = bytes([0x00]) + m.pack7(b"Woven Bell")
        wrong = m.unpack7(payload)  # the mistake: no split
        assert wrong[:10] != b"Woven Bell"

    def test_an_empty_payload_is_refused(self):
        with pytest.raises(m.ProtocolError):
            m.split_bulk(b"")


class TestChannel:
    """The format nibble and the channel share a byte."""

    def test_the_channel_is_zero_based(self):
        assert m.channel_byte(0) == 0x30
        assert m.channel_byte(2) == 0x32
        assert m.channel_byte(15) == 0x3F

    def test_round_trip(self):
        for channel in range(16):
            assert m.channel_of(m.channel_byte(channel)) == channel

    def test_out_of_range_is_refused_not_masked(self):
        """Masking 16 would give channel 0 and address the wrong unit."""
        for channel in (-1, 16, 100):
            with pytest.raises(m.ProtocolError):
                m.channel_byte(channel)

    def test_a_foreign_format_byte_is_refused(self):
        with pytest.raises(m.ProtocolError):
            m.channel_of(0x40)


class TestFrames:
    def test_the_header_is_the_documented_one(self):
        frame = m.frame(m.Function.CURRENT_PROGRAM_DUMP_REQUEST, channel=2)
        assert frame == bytes([0xF0, 0x42, 0x32, 0x36, 0x10, 0xF7])

    def test_parse_round_trips(self):
        packet = m.parse(m.frame(0x4C, [1, 2, 3], channel=5))
        assert (packet.channel, packet.function) == (5, 0x4C)
        assert packet.payload == bytes([1, 2, 3])

    def test_foreign_traffic_is_none_not_an_error(self):
        assert m.parse([0xF0, 0x41, 0x10, 0x00, 0x10, 0x12, 0xF7]) is None
        assert m.parse([0xF0, 0x42, 0x30, 0x19, 0x40, 0xF7]) is None  # Korg,
        assert m.parse([0x90, 0x40, 0x7F]) is None  # not X5
        assert m.parse([]) is None

    def test_errors_are_recognised(self):
        for code in (0x22, 0x24, 0x26):
            assert m.parse(m.frame(code)).is_error

    def test_a_dump_is_not_an_error(self):
        assert not m.parse(m.frame(m.Function.ALL_PROGRAM_DUMP)).is_error


class TestRequests:
    def test_the_two_bulk_requests_carry_different_type_bytes(self):
        """They are not the same byte, and assuming they were hid a bug.

        x5ded sent 0x01 for both, so every combination dump was refused by
        the unit from the first commit until 2026-09-12. The test that used
        to be here asserted the two were equal, which is how the bug
        survived a green suite.
        """
        assert m.PROGRAM_DUMP_ARG != m.COMBINATION_DUMP_ARG
        assert m.parse(m.program_dump_request(2)).payload == bytes([m.PROGRAM_DUMP_ARG])
        assert m.parse(m.combination_dump_request(2)).payload == bytes(
            [m.COMBINATION_DUMP_ARG]
        )

    def test_the_global_dump_request_carries_its_type_byte(self):
        """Sent bare it is always refused.

        Measured on a real X5DR, 2026-10-02: `0x0E` on its own draws "data
        format error"; `0x0E 0x01` and `0x0E 0x02` draw it too; `0x0E 0x00`
        returns the global dump, 39 bytes, three times out of three -- the
        size manual p154 documents. The request is useless without the byte,
        which is exactly the bug docs/RESOLUTION_NOTES.md §8 found in the
        combination request.
        """
        packet = m.parse(m.global_dump_request(2))
        assert packet.function == m.Function.GLOBAL_DUMP_REQUEST
        assert packet.payload == bytes([m.GLOBAL_DUMP_ARG])
        assert packet.payload != b""

    def test_the_priming_request_is_the_program_request_with_zero(self):
        """It draws silence, and the program dump does not work without it."""
        packet = m.parse(m.program_dump_priming_request(2))
        assert packet.function == m.Function.PROGRAM_DUMP_REQUEST
        assert packet.payload == bytes([0x00])
        assert packet.payload != bytes([m.PROGRAM_DUMP_ARG])

    def test_the_current_program_request_carries_nothing(self):
        assert m.parse(m.current_program_dump_request(2)).payload == b""

    def test_identity_request_is_not_a_korg_message(self):
        assert m.identity_request() == bytes([0xF0, 0x7E, 0x7F, 0x06, 0x01, 0xF7])

    def test_our_own_request_is_not_taken_for_a_reply(self):
        """The sub-ID differs, which defeats a MIDI-Thru loop."""
        assert m.identity_reply_fields(m.identity_request()) is None

    def test_an_identity_reply_gives_the_global_channel(self):
        reply = bytes(
            [
                0xF0,
                0x7E,
                0x02,
                0x06,
                0x02,
                0x42,
                0x36,
                0x00,
                0x14,
                0x00,
                0x0C,
                0x00,
                0x01,
                0x00,
                0xF7,
            ]
        )
        fields = m.identity_reply_fields(reply)
        assert fields["channel"] == 2
        assert fields["is_korg"] and fields["is_x5_family"]

    def test_another_korg_is_not_an_x5(self):
        reply = bytes(
            [
                0xF0,
                0x7E,
                0x00,
                0x06,
                0x02,
                0x42,
                0x19,
                0x00,
                0x00,
                0x00,
                0x00,
                0x00,
                0x00,
                0x00,
                0xF7,
            ]
        )
        fields = m.identity_reply_fields(reply)
        assert fields["is_korg"] and not fields["is_x5_family"]


class TestNames:
    def test_names_are_ten_bytes_space_padded(self):
        assert len(m.encode_name("short")) == m.NAME_LEN

    def test_a_long_name_is_truncated(self):
        assert len(m.encode_name("x" * 40)) == m.NAME_LEN

    def test_only_trailing_space_is_stripped(self):
        assert m.decode_name(m.encode_name(" Lead")) == " Lead"

    def test_round_trip(self):
        assert m.decode_name(m.encode_name("Woven Bell")) == "Woven Bell"


class TestMultiDumpRequests:
    """The Multi request codes, from the Owner's Manual.

    TODO item 5 recorded for months that no request code for the multi
    dump was known and that guessing one was refused. It was in fact
    documented all along, in the X5/X5D Owner's Manual Appendix ("MIDI Data
    Format"), which the online edition of the manual omits.
    """

    def test_the_expansion_request_is_0x33_with_a_zero_argument(self):
        # F0 42 3n 36 33 00 F7
        assert list(m.multi_dump_request(channel=2)) == [
            0xF0,
            0x42,
            0x32,
            0x36,
            0x33,
            0x00,
            0xF7,
        ]

    def test_the_setup_request_is_0x06_with_a_zero_argument(self):
        assert list(m.multi_setup_request(channel=2)) == [
            0xF0,
            0x42,
            0x32,
            0x36,
            0x06,
            0x00,
            0xF7,
        ]

    def test_neither_is_the_dump_code(self):
        """0x68 is what the unit *sends*. Sending it as a request would
        have been the guess this project refused to make."""
        assert m.Function.MULTI_DUMP != m.Function.MULTI_SETUP_EXP_DUMP_REQUEST
        assert m.Function.MULTI_DUMP != m.Function.MULTI_SETUP_DUMP_REQUEST

    def test_both_codes_are_named(self):
        # A refusal from the unit is only actionable if the code it was
        # answering can be named back to the user.
        assert "multi setup data (exp) dump request" in m.Function.NAMES.values()
        assert "multi setup data dump" in m.Function.NAMES.values()
        assert m.Function.name(0x33) == "multi setup data (exp) dump request"
        assert m.Function.name(0x55) == "multi setup data dump"


def test_combination_parameter_dump_request_frame() -> None:
    assert m.combination_parameter_dump_request(0) == bytes(
        [0xF0, 0x42, 0x30, 0x36, 0x19, 0xF7]
    )


def test_current_combination_unpacks_136_bytes() -> None:
    from x5 import bridge, dumps

    class Fake:
        channel = 0

        def request(self, outgoing, wanted, *, timeout=None):
            payload = m.pack7(bytes(dumps.COMBINATION_RECORD))
            return m.Packet(0, m.Function.COMBINATION_PARAMETER_DUMP, payload)

    fake = Fake()
    data = bridge.X5Bridge.current_combination(fake)
    assert len(data) == dumps.COMBINATION_RECORD
