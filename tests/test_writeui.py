# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#

"""Tests for the write confirmation screen."""

from __future__ import annotations

from x5ded import writeui


def test_describe_plan_includes_fields():
    plan = writeui.WritePlan(
        kind="program",
        target="A01",
        summary="Write edited program",
        backup_path="backup.syx",
    )
    body = writeui.describe_plan(plan)
    assert "program" in body
    assert "A01" in body
    assert "Write edited program" in body
    assert "backup.syx" in body


def test_action_confirm_dismisses_true():
    plan = writeui.WritePlan(
        kind="program", target="A01", summary="x", backup_path="b.syx"
    )
    screen = writeui.WriteConfirmScreen(plan)
    seen = []
    screen.dismiss = seen.append  # type: ignore[method-assign]
    screen.action_confirm()
    assert seen == [True]


def test_action_cancel_dismisses_false():
    plan = writeui.WritePlan(
        kind="program", target="A01", summary="x", backup_path="b.syx"
    )
    screen = writeui.WriteConfirmScreen(plan)
    seen = []
    screen.dismiss = seen.append  # type: ignore[method-assign]
    screen.action_cancel()
    assert seen == [False]


def test_escape_q_map_to_cancel():
    plan = writeui.WritePlan(
        kind="program", target="A01", summary="x", backup_path="b.syx"
    )
    screen = writeui.WriteConfirmScreen(plan)
    bindings = {b.key: b.action for b in screen.BINDINGS}
    assert bindings["escape"] == "cancel"
    assert bindings["q"] == "cancel"


def test_button_ids_are_confirm_cancel():
    plan = writeui.WritePlan(
        kind="program", target="A01", summary="x", backup_path="b.syx"
    )
    screen = writeui.WriteConfirmScreen(plan)
    seen = []

    def dismiss(val):
        seen.append(val)

    screen.dismiss = dismiss  # type: ignore[method-assign]
    from types import SimpleNamespace

    screen.on_button_pressed(SimpleNamespace(button=SimpleNamespace(id="confirm")))
    assert seen == [True]
    seen.clear()
    screen.on_button_pressed(SimpleNamespace(button=SimpleNamespace(id="cancel")))
    assert seen == [False]
