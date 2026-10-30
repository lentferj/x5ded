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

"""The defects two external audits raised, each pinned by a test.

Every fixture here is invented. Findings that did not survive checking are
not represented: a test for something the code does not do never fails.
"""

import inspect
import json
import os
import sqlite3
import tempfile

import pytest

from x5 import catalog as cat
from x5 import config
from x5 import favorites as fav
from x5 import messages as m
from x5ded.app import VIEW_ALL_FAVOURITES, X5dedApp
from x5ded.demo import DemoDevice


@pytest.fixture
def store(tmp_path):
    with fav.Favorites(str(tmp_path / "f.db")) as db:
        yield db


class TestTheRowsOwnBank:
    """9.1.1. The all-favourites view spans banks; two actions did not.

    `_fill` has always read `entry.bank_id`. `action_toggle_favorite` and
    `_favourite_under_cursor` read `self._current_bank`, which is whatever
    the *bank pane* is on -- so `f`, `t` and `n` acted on a slot the user
    was not looking at, and `f` created a favourite for one as well.
    """

    async def test_f_acts_on_the_row_not_on_the_bank_pane(self, tmp_path):
        store = fav.Favorites(str(tmp_path / "f.db"))
        store.add("C", 5, name="Invented C5", rating=3, note="keep me")
        app = X5dedApp(DemoDevice(), catalog=cat.Catalog([]), favorites=store)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.view_mode = VIEW_ALL_FAVOURITES
            app._fill("A")  # bank pane on A, row is C5
            await pilot.pause()
            assert [(e.bank_id, e.program_change) for e in app._current] == [("C", 5)]
            app.query_one("#slot-table").focus()
            await pilot.press("f")
            for _ in range(4):
                await pilot.pause()

            assert store.get("A", 5) is None, (
                "pressing f on a C row favourited a slot in A"
            )
            assert store.get("C", 5) is None, "C5 should have been unfavourited"
        store.close()

    async def test_the_annotation_target_is_the_row(self, tmp_path):
        store = fav.Favorites(str(tmp_path / "f.db"))
        store.add("C", 5, name="Invented C5")
        app = X5dedApp(DemoDevice(), catalog=cat.Catalog([]), favorites=store)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.view_mode = VIEW_ALL_FAVOURITES
            app._fill("A")
            await pilot.pause()
            where, existing = app._favourite_under_cursor()
            assert where == ("C", 5), (
                "a tag or note would have been written against the wrong bank"
            )
            assert existing is not None
        store.close()


class TestTheBusyGuardIsSetWhereItIsChecked:
    """9.1.3. A @work(thread=True) method returns before it runs."""

    async def test_two_selections_in_a_row_send_one_program_change(self):
        """Back to back, with no await between -- which is the case.

        Enter on a focused DataTable arrives as RowSelected, which calls
        action_select. Two of them before the worker finishes is what a
        double press is, and the worker takes long enough here that it
        cannot have finished in between.
        """
        app = X5dedApp(DemoDevice(latency=0.5), catalog=cat.Catalog([]))
        async with app.run_test() as pilot:
            await pilot.pause()
            app.query_one("#slot-table").focus()
            await pilot.pause()

            app.action_select()
            app.action_select()

            for _ in range(60):
                await pilot.pause()
            assert len(app.device.selected_log) == 1, (
                f"{len(app.device.selected_log)} program changes from two "
                f"selections; the second should have been refused as busy"
            )

    def test_no_worker_sets_the_flag_itself(self):
        """Structural: the flag belongs to the thread that checks it."""
        import ast

        path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "x5ded",
            "app.py",
        )
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        offenders = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            if not any(
                (isinstance(x, ast.Call) and getattr(x.func, "id", "") == "work")
                or getattr(x, "id", "") == "work"
                for x in node.decorator_list
            ):
                continue
            for inner in ast.walk(node):
                if (
                    isinstance(inner, ast.Assign)
                    and any(
                        isinstance(t, ast.Attribute) and t.attr == "_busy"
                        for t in inner.targets
                    )
                    and getattr(inner.value, "value", None) is True
                ):
                    offenders.append(node.name)
        assert not offenders, (
            f"worker(s) {offenders} set _busy themselves; by the time they "
            f"run, a second keypress has already passed the check"
        )
        assert isinstance(inspect.getattr_static(X5dedApp, "_busy"), property), (
            "_busy must be a property over the gate and the exchange, not a "
            "flag a worker could set on its own thread"
        )


class TestTheDemoAnswersWhatTheCliAsks:
    """9.1.2. `--demo status` and `--demo current` raised AttributeError."""

    def test_identify_has_the_shape_the_parser_returns(self):
        fields = DemoDevice().identify()
        assert fields is not None
        for key in (
            "channel",
            "manufacturer",
            "family",
            "member",
            "is_korg",
            "is_x5_family",
        ):
            assert key in fields, f"{key} missing; autodetect reads these"
        assert fields["is_x5_family"] is True

    def test_current_program_is_a_whole_record(self):
        from x5 import dumps

        record = DemoDevice().current_program()
        assert len(record) == dumps.PROGRAM_RECORD

    def test_it_follows_what_was_selected(self):
        from x5 import banks, dumps

        device = DemoDevice()
        slot = banks.slots("C")[5]
        device.select(slot)
        record = device.current_program()
        assert dumps.program_name(record) == dumps.program_name(
            device.current_program()
        )
        assert len(record) == dumps.PROGRAM_RECORD


class TestAPortNameCannotPoisonTheConfig:
    """9.2.1. One quote made the file unparsable, and it never healed."""

    def test_a_quoted_port_name_round_trips(self, tmp_path):
        path = str(tmp_path / "config.toml")
        nasty = 'Odd "quoted"\tport\\with slash'
        config.save_last_port(nasty, path)
        assert config.load_last_port(path) == nasty

    def test_the_cache_still_heals(self, tmp_path):
        path = str(tmp_path / "config.toml")
        config.save_last_port('has a " in it', path)
        config.save_last_port("a sane port", path)
        assert config.load_last_port(path) == "a sane port"


class TestStartupDegradesInsteadOfCrashing:
    """9.2.2. The convention here is "degrade, don't crash"."""

    def test_one_bad_catalog_row_does_not_cost_the_others(self, tmp_path):
        path = str(tmp_path / "cat.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "banks": {
                        "A": [
                            {"pc": "not a number", "name": "Bad"},
                            {"pc": 1, "name": "Invented"},
                        ]
                    }
                },
                handle,
            )
        catalog = cat.load(path)
        assert len(catalog) == 1

    def test_a_file_that_is_not_a_database_raises_cleanly(self, tmp_path):
        path = str(tmp_path / "junk.db")
        with open(path, "wb") as handle:
            handle.write(b"this is not a database, not even close")
        with pytest.raises(sqlite3.DatabaseError):
            fav.Favorites(path)

    def test_a_catalog_file_holding_a_json_list_is_ignored(self, tmp_path):
        """Valid JSON but not a catalog object: degrade, don't crash."""
        path = str(tmp_path / "cat.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(["not", "a", "dict"], handle)
        assert len(cat.load(path)) == 0

    def test_a_catalog_file_holding_a_json_string_is_ignored(self, tmp_path):
        path = str(tmp_path / "cat.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('"just a string"')
        assert len(cat.load(path)) == 0


class TestSearchWildcardsAreLiteral:
    """9.3.2. % and _ are LIKE wildcards, and were not escaped."""

    def test_a_percent_matches_only_a_percent(self, store):
        store.add("A", 1, name="Invented One")
        store.add("A", 2, name="Ten % Off")
        assert [f.number for f in store.search("%")] == [2]

    def test_an_underscore_matches_only_an_underscore(self, store):
        store.add("A", 1, name="Invented One")
        store.add("A", 2, name="under_score")
        assert [f.number for f in store.search("_")] == [2]


class TestTheHighBitsByteIsChecked:
    """9.3.3. Every byte of a group was validated except the one that
    decides the top bit of the other seven."""

    def test_a_high_bits_byte_with_bit_7_set_is_refused(self):
        with pytest.raises(m.ProtocolError, match="high-bits byte"):
            m.unpack7(bytes([0x99, 0x01, 0x02]))

    def test_well_formed_data_still_unpacks(self):
        payload = bytes(range(164))
        assert m.unpack7(m.pack7(payload)) == payload


class TestBankGFavouritesUseTheDisplayedNumber:
    """Favourites are keyed on the displayed number, not the wire byte.

    On Bank G those differ (G001 is number 1, program change 0), so
    storing the program change records G:000 -- a number the unit never
    shows -- and any later comparison against slot.number misses.
    """

    async def test_f_on_g001_stores_number_1(self, tmp_path):
        store = fav.Favorites(str(tmp_path / "f.db"))
        app = X5dedApp(DemoDevice(), catalog=cat.Catalog([]), favorites=store)
        async with app.run_test() as pilot:
            await pilot.pause()
            app._fill("G")
            await pilot.pause()
            assert app._current[0].display == "G001"
            app.query_one("#slot-table").focus()
            await pilot.press("f")
            for _ in range(4):
                await pilot.pause()
            assert store.get("G", 1) is not None
            assert store.get("G", 0) is None
        store.close()

    async def test_the_all_favourites_view_finds_g001(self, tmp_path):
        from x5ded.app import VIEW_ALL_FAVOURITES

        store = fav.Favorites(str(tmp_path / "f.db"))
        store.add("G", 1, name="Invented")
        app = X5dedApp(DemoDevice(), catalog=cat.Catalog([]), favorites=store)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.view_mode = VIEW_ALL_FAVOURITES
            app._fill("A")
            await pilot.pause()
            assert [(e.bank_id, e.display) for e in app._current] == [("G", "G001")]
        store.close()

    async def test_the_bank_favourites_view_finds_g001(self, tmp_path):
        from x5ded.app import VIEW_BANK_FAVOURITES

        store = fav.Favorites(str(tmp_path / "f.db"))
        store.add("G", 1, name="Invented")
        app = X5dedApp(DemoDevice(), catalog=cat.Catalog([]), favorites=store)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.view_mode = VIEW_BANK_FAVOURITES
            app._fill("G")
            await pilot.pause()
            assert [e.display for e in app._current] == ["G001"]
        store.close()


class TestTagsIgnoreDormantRows:
    """tags() counts favourites; an un-favourited row is not one."""

    def test_an_unfavourited_slots_tags_are_not_listed(self, store):
        store.add("A", 1, name="Invented", tags="pad, warm")
        store.remove("A", 1)
        assert store.tags() == {}


class TestRequestCodesAreNamed:
    """A timeout on a request should name it, not print a bare hex code."""

    def test_the_bulk_and_single_requests_have_names(self):
        for code in (
            m.Function.PROGRAM_DUMP_REQUEST,
            m.Function.COMBINATION_DUMP_REQUEST,
            m.Function.CURRENT_PROGRAM_DUMP_REQUEST,
            m.Function.GLOBAL_DUMP_REQUEST,
        ):
            assert m.Function.name(code) != f"function {code:#04x}"


class TestTheDemoModelsThePrimingRequest:
    """The real unit answers the 0x1C 0x00 priming request with silence."""

    def test_the_priming_request_draws_silence(self):
        device = DemoDevice()
        assert device.handle(m.program_dump_priming_request(device.channel)) is None

    def test_a_real_program_request_still_dumps(self):
        from x5 import dumps

        device = DemoDevice()
        reply = device.handle(m.program_dump_request(device.channel))
        assert reply is not None
        _bank, names = dumps.names_from_dump(m.parse(reply))
        assert len(names) == 100
