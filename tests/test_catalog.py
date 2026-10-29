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

"""The cache of names read off a unit."""

import json

from vinsynlib.catalog import make_key, split_key
from x5 import catalog as cat


class TestLiveRoundTrip:
    def test_names_survive_a_write_and_a_read(self, tmp_path):
        path = str(tmp_path / "live.json")
        first = cat.empty()
        first.set_live_name("A", 0, "First")
        first.set_live_name("A", 99, "Last")
        first.set_live_name("C", 3, "Combi Three")
        first.save_live(path)

        second = cat.empty()
        assert second.apply_live(cat.load_live(path)) == 3
        assert second.live_name("A", 0) == "First"
        assert second.live_name("A", 99) == "Last"
        assert second.live_name("C", 3) == "Combi Three"

    def test_keys_are_program_changes_not_displayed_numbers(self, tmp_path):
        """The Bank G trap, in the cache.

        G001 is *number* 1 and *program change* 0. A cache keyed on the
        displayed number would put a name read off G001 into slot G002 on
        the next start, silently, and nothing would say so.
        """
        path = str(tmp_path / "live.json")
        source = cat.empty()
        source.set_live_name("G", 0, "Acoustic Grand")
        source.save_live(path)

        reloaded = cat.empty()
        reloaded.apply_live(cat.load_live(path))
        assert reloaded.live_name("G", 0) == "Acoustic Grand"
        assert reloaded.live_name("G", 1) is None

    def test_a_reload_does_not_lose_the_printed_catalog(self, tmp_path):
        """The two sources stay separate across a save."""
        path = str(tmp_path / "live.json")
        source = cat.Catalog([cat.Entry("A", 0, "Printed")])
        source.set_live_name("A", 0, "Live")
        source.save_live(path)

        reloaded = cat.Catalog([cat.Entry("A", 0, "Printed")])
        reloaded.apply_live(cat.load_live(path))
        # The disagreement is the useful part, so it has to survive.
        assert reloaded.name("A", 0) == "Printed"
        assert reloaded.live_name("A", 0) == "Live"
        assert reloaded.differs("A", 0)

    def test_the_directory_is_created(self, tmp_path):
        path = str(tmp_path / "nested" / "deeper" / "live.json")
        source = cat.empty()
        source.set_live_name("A", 1, "Something")
        assert source.save_live(path) == path
        assert cat.load_live(path) == {"A": {1: "Something"}}

    def test_no_temporary_file_is_left_behind(self, tmp_path):
        """The write is atomic, so nothing partial survives it."""
        path = tmp_path / "live.json"
        source = cat.empty()
        source.set_live_name("A", 0, "One")
        source.save_live(str(path))
        source.set_live_name("A", 0, "Two")
        source.save_live(str(path))
        assert [p.name for p in tmp_path.iterdir()] == ["live.json"]

    def test_it_records_when_it_was_saved(self, tmp_path):
        path = tmp_path / "live.json"
        source = cat.empty()
        source.set_live_name("A", 0, "One")
        source.save_live(str(path))
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["saved"]
        # The cache holds Korg's names read off the user's own instrument,
        # so it says so on its face rather than looking like shipped data.
        assert "Not distributed" in payload["note"]


class TestLiveIsOptional:
    def test_a_missing_cache_is_not_an_error(self, tmp_path):
        assert cat.load_live(str(tmp_path / "absent.json")) == {}

    def test_a_damaged_cache_is_reported_and_ignored(self, tmp_path, capsys):
        path = tmp_path / "live.json"
        path.write_text("{not json", encoding="utf-8")
        assert cat.load_live(str(path)) == {}
        assert "could not be read" in capsys.readouterr().err

    def test_one_bad_row_costs_one_name_not_the_cache(self, tmp_path, capsys):
        path = tmp_path / "live.json"
        path.write_text(
            json.dumps({"banks": {"A": [{"pc": 0, "name": "Good"}, {"nope": 1}]}}),
            encoding="utf-8",
        )
        assert cat.load_live(str(path)) == {"A": {0: "Good"}}
        assert "unreadable row" in capsys.readouterr().err

    def test_a_file_holding_the_wrong_shape_is_ignored(self, tmp_path, capsys):
        path = tmp_path / "live.json"
        path.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")
        assert cat.load_live(str(path)) == {}
        assert "does not hold" in capsys.readouterr().err


class TestHasLive:
    def test_it_answers_per_bank(self):
        source = cat.empty()
        source.set_live_name("A", 0, "One")
        assert source.has_live("A")
        assert not source.has_live("C")


class TestStaleness:
    """A catalog built from some other soundset, not a renamed patch.

    Both facts used to look identical on screen -- a `*` on the row -- and
    they call for opposite responses. One says "you changed this"; the
    other says "this list was never about this instrument", and marking a
    hundred rows for the second looks like a fault in the read path.
    """

    def _two_sources(self, printed, live, **kw):
        catalog = cat.Catalog([cat.Entry("A", pc, name) for pc, name in printed], **kw)
        for pc, name in live:
            catalog.set_live_name("A", pc, name)
        return catalog

    def test_a_whole_bank_of_differences_is_stale(self):
        catalog = self._two_sources(
            [(pc, f"Printed{pc}") for pc in range(10)],
            [(pc, f"Live{pc}") for pc in range(10)],
        )
        assert catalog.check_staleness("A").stale
        assert catalog.is_stale("A")

    def test_the_real_case(self, tmp_path):
        """The owner's situation, shaped exactly: a full catalog from some
        other dump, and a unit whose every name differs."""
        source = "A=JayB_X5D.syx; C=JayB_X5D.syx"
        catalog = cat.Catalog(
            [cat.Entry("A", pc, f"Printed{pc:03d}") for pc in range(100)],
            source=source,
        )
        for pc in range(100):
            catalog.set_live_name("A", pc, f"Live{pc:03d}")
        result = catalog.check_staleness("A", bank_size=100)
        assert result.stale
        text = result.describe()
        assert "100 of 100" in text
        assert "JayB_X5D.syx" in text
        assert text.count("JayB_X5D.syx") == 1

    def test_a_stale_bank_reports_no_per_slot_disagreement(self):
        catalog = self._two_sources(
            [(pc, f"Printed{pc}") for pc in range(10)],
            [(pc, f"Live{pc}") for pc in range(10)],
        )
        catalog.check_staleness("A")
        assert not any(catalog.differs("A", pc) for pc in range(10))

    def test_a_few_differences_stay_per_slot(self):
        """The interesting case must keep working."""
        catalog = self._two_sources(
            [(pc, f"Name{pc}") for pc in range(100)],
            [(pc, "Renamed" if pc in (4, 17) else f"Name{pc}") for pc in range(100)],
        )
        result = catalog.check_staleness("A")
        assert not result.stale
        assert result.different == 2 and result.comparable == 100
        assert catalog.differs("A", 4) and catalog.differs("A", 17)
        assert not catalog.differs("A", 5)

    def test_nothing_to_compare_is_not_stale(self):
        """A catalog with no entry for the bank must not claim staleness.

        This is the Bank C case: no printed names at all, so there is
        nothing to be wrong about.
        """
        catalog = cat.Catalog()
        for pc in range(10):
            catalog.set_live_name("A", pc, f"Live{pc}")
        result = catalog.check_staleness("A")
        assert not result.stale and result.comparable == 0
        assert "no printed names" in result.describe()

    def test_unread_slots_are_not_counted_as_agreements(self):
        """Only slots both sources speak about can disagree."""
        catalog = self._two_sources(
            [(pc, f"Printed{pc}") for pc in range(10)], [(0, "Different")]
        )
        result = catalog.check_staleness("A")
        assert result.comparable == 1 and result.different == 1

    def test_a_catalog_too_thin_to_judge_is_not_stale(self):
        """The bug this guard exists for.

        A list holding one name out of a hundred, and that one name
        differing, is not "a catalog from another soundset" -- it is a
        catalog holding one name. Calling it stale would silence the only
        row it could speak about, and then claim it had said nothing.
        """
        catalog = self._two_sources([(0, "Printed")], [(0, "Live")])
        result = catalog.check_staleness("A", bank_size=100)
        assert not result.stale
        assert result.covers is False
        assert catalog.differs("A", 0), "the one comparable slot lost its mark"
        assert "not enough of it" in result.describe()

    def test_half_the_bank_is_enough_to_judge(self):
        catalog = self._two_sources(
            [(pc, f"Printed{pc}") for pc in range(50)],
            [(pc, f"Live{pc}") for pc in range(50)],
        )
        assert catalog.check_staleness("A", bank_size=100).stale

    def test_just_under_half_the_bank_is_too_thin(self):
        catalog = self._two_sources(
            [(pc, f"Printed{pc}") for pc in range(49)],
            [(pc, f"Live{pc}") for pc in range(49)],
        )
        result = catalog.check_staleness("A", bank_size=100)
        assert result.comparable == 49 and result.different == 49
        assert not result.stale and not result.covers

    def test_it_is_self_healing(self):
        """Rebuild the catalog to match and the marks come back."""
        catalog = self._two_sources(
            [(pc, f"Printed{pc}") for pc in range(10)],
            [(pc, f"Live{pc}") for pc in range(10)],
        )
        assert catalog.check_staleness("A").stale
        for pc in range(10):
            catalog.set_live_name("A", pc, f"Printed{pc}")
        assert not catalog.check_staleness("A").stale
        assert not catalog.is_stale("A")

    def test_it_is_off_until_checked(self):
        """The safe direction: an unchecked bank looks as it always did."""
        catalog = self._two_sources(
            [(pc, f"Printed{pc}") for pc in range(10)],
            [(pc, f"Live{pc}") for pc in range(10)],
        )
        assert not catalog.is_stale("A")
        assert catalog.differs("A", 0)

    def test_exactly_half_is_not_stale(self):
        catalog = self._two_sources(
            [(pc, f"Name{pc}") for pc in range(10)],
            [(pc, "Changed" if pc < 5 else f"Name{pc}") for pc in range(10)],
        )
        assert not catalog.check_staleness("A").stale


class TestStalenessWording:
    def _report(self, **kw):
        catalog = cat.Catalog([cat.Entry("A", pc, f"Printed{pc}") for pc in range(4)])
        for pc in range(4):
            catalog.set_live_name("A", pc, f"Live{pc}")
        catalog.source = kw.get("source", "")
        return catalog.check_staleness("A").describe()

    def test_it_names_the_source_file(self):
        text = self._report(source="A=JayB_X5D.syx; C=JayB_X5D.syx")
        assert "JayB_X5D.syx" in text
        assert text.count("JayB_X5D.syx") == 1, "the same file was named twice"
        assert "different soundset" in text

    def test_it_survives_a_catalog_with_no_recorded_source(self):
        text = self._report()
        assert "different soundset" in text
        assert "was built from" not in text

    def test_a_partial_mismatch_reports_counts(self):
        catalog = cat.Catalog([cat.Entry("A", pc, f"Name{pc}") for pc in range(10)])
        for pc in range(10):
            catalog.set_live_name("A", pc, "Changed" if pc < 2 else f"Name{pc}")
        assert "2 of 10" in catalog.check_staleness("A").describe()


class TestKeyHelpers:
    def test_make_key_split_key_roundtrip(self):
        for bank_id in ("A", "C", "G"):
            for program_change in (0, 1, 42, 99):
                key = make_key(bank_id, program_change)
                bank_out, kind_out, number_out = split_key(key)
                assert bank_out == bank_id
                assert kind_out == ""
                assert number_out == program_change

    def test_malformed_key_is_skipped(self):
        catalog = cat.Catalog([cat.Entry("A", 0, "Good")])
        catalog.set_live_name("A", 0, "Live")
        # Inject a malformed key directly
        catalog._live["BADKEY"] = "Bad"
        catalog._live["A:"] = "Bad"
        catalog._live["A:01:extra"] = "Bad"
        # Malformed keys must not break snapshot/search/staleness
        snap = catalog.live_snapshot()
        assert snap == {"A": {0: "Live"}}
        results = catalog.search("Live")
        assert results == [("A", 0, "Live")]
        results = catalog.search("Bad")
        assert results == []
        st = catalog.check_staleness("A", bank_size=100)
        assert st.comparable == 1

    def test_live_snapshot_apply_live_roundtrip_bank_g(self):
        catalog = cat.empty()
        # program change 0 is display G001
        catalog.set_live_name("G", 0, "Acoustic Grand")
        snap = catalog.live_snapshot()
        assert snap == {"G": {0: "Acoustic Grand"}}
        other = cat.empty()
        other.apply_live(snap)
        assert other.live_name("G", 0) == "Acoustic Grand"
        assert other.live_name("G", 1) is None

    def test_search_still_returns_same_tuples(self):
        catalog = cat.Catalog([cat.Entry("A", 0, "Alpha")])
        catalog.set_live_name("C", 5, "Gamma")
        results = catalog.search("a")
        # Should find Alpha (A,0) and Gamma contains 'a'? "Gamma" has 'a' - yes
        assert ("A", 0, "Alpha") in results
        assert ("C", 5, "Gamma") in results
        # Check tuple format is (bank_id, program_change, name)
        for r in results:
            assert len(r) == 3
            assert isinstance(r[0], str)
            assert isinstance(r[1], int)
            assert isinstance(r[2], str)
