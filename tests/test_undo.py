# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors

"""Tests for x5.undo bindings."""

from vinsynlib.undo import Record
from x5 import undo


class TestUndoBindings:
    def test_push_undo_apply_hook_and_log_shrinks(self):
        seen = []

        def apply_hook(record):
            seen.append(record)
            return True

        log = undo.make_log(apply_hook=apply_hook)
        log.push(Record(label="first", payload=1))
        log.push(Record(label="second", payload=2))
        assert len(log) == 2
        result = log.undo()
        assert result == "undid 1"
        assert len(log) == 1
        assert len(seen) == 1
        assert seen[0].label == "second"
        assert seen[0].payload == 2

    def test_gate_hook_refusal(self):
        log = undo.make_log(apply_hook=lambda r: True, gate_hook=lambda: "busy")
        log.push(Record(label="x"))
        result = log.undo()
        assert result == "refused: busy"
        assert len(log) == 1

    def test_plan_settle_consumes_and_reports(self):
        log = undo.make_log(apply_hook=lambda r: True)
        log.push(Record(label="a"))
        log.push(Record(label="b"))
        plan = log.plan(2)
        assert len(plan) == 2
        assert plan[0].label == "b"
        assert len(log) == 0
        result = log.settle([True, False])
        assert "undid 1" in result
        assert "1 failed" in result
