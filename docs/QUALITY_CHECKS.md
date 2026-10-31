<!--
SPDX-License-Identifier: GPL-2.0-or-later
SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
-->

# Development checks

Everything here runs locally and offline, except `pip-audit`. Each tool either
passes or fails the build; nothing is advisory.

```sh
make check        # everything below, in order; stops on the first failure
```

| target | what it runs |
|---|---|
| `make lint` | `ruff check` and `ruff format --check` |
| `make format` | `ruff format` — **the only target that edits your code** |
| `make typecheck` | `mypy` |
| `make test` | `pytest`, with coverage and a `term-missing` report |
| `make audit` | `pip-audit`, `vulture`, `deptry`, `detect-secrets` |
| `make hardware-test` | read-only tests against a real X5D/X5DR (opt-in) |
| `make hardware-write-test` | opt-in write probe; A99/C99, restores |
| `make screenshots` | capture the demo browser into `docs/screenshots/` |

All configuration lives in `pyproject.toml` (`[tool.ruff]`, `[tool.mypy]`,
`[tool.pytest.ini_options]`, `[tool.vulture]`, `[tool.deptry]`), except
`.pre-commit-config.yaml`, `.secrets.baseline` and `vulture_whitelist.py`.

`git commit` runs ruff (lint and format), mypy and detect-secrets through
pre-commit, so the same rules apply whether you use `make` or not. If your
venv lives elsewhere, `make check PY=/usr/bin/python3 BIN=/usr/local/bin`.

## What is enabled, and what is not

**ruff** — rules `E, F, I, B, S, SIM, UP, C4, PL, RUF, C901`, so it replaces
flake8, isort, black and pyupgrade. Asserts are allowed in `tests/` and
nowhere else. Four rules are switched off project-wide, each because it
disagrees with how this codebase is written: `PLR2004` (comparing against
`0x7F`, `100`, `15` *is* how the wire format is documented), `PLC0415` (the
CLI imports Textual and rtmidi lazily on purpose), `S110`/`S112` (best-effort
teardown on the MIDI path) and `SIM105`.

**mypy** — non-strict, because nothing here was written for it. `x5/banks.py`
and `x5/catalog.py` are fully annotated and are held to the individual checks
`strict` would apply; add a module to that list in `pyproject.toml` once it
qualifies. A new module should not have to be excused.

**pip-audit** — audits what the project declares: `pyproject.toml`'s runtime
dependencies (rendered to a temp file at run time, so it cannot drift) and
`requirements-dev.txt`. It deliberately does *not* audit the whole
environment: the venv inherits the host's site-packages, which reports
vulnerabilities in unrelated system packages and buries the project's own.
`vinsynlib` is in that runtime list; it comes from PyPI like the rest, so
`pip` resolves it and it audits normally.

**deptry** — one optional import is declared rather than depended on:
`cairosvg` is used by `tools/capture_screenshots.py` inside a `try/except`, so
the tool writes SVG when it is absent. It is listed under
`[tool.deptry.per_rule_ignores] DEP001` rather than added to the runtime
dependencies.

**No coverage threshold.** There is no floor; the enforced value is zero
percent. The point is the `term-missing` table, so you can see what is
untested. A floor should be a number someone agreed to, not one a tool
invented.

## Existing findings

The pipeline was added to code that did not satisfy it. **Nothing was
mass-fixed**, so that a reformat could not ride along inside an unrelated
change.
Every pre-existing finding is baselined instead, and the rules stay on for any
*new* file:

- **ruff** — `per-file-ignores` in `pyproject.toml`, one entry per module,
  listing the rules that module already broke. The bulk of it is
  `UP006/UP035/UP037/UP045`: the code annotates with `typing.Dict` and
  `typing.Optional` throughout, and modernising all of it is one mechanical
  commit of its own.
- **ruff format** — nothing is deferred. Every file is checked, including
  every file added from now on.
- **mypy** — `disable_error_code` per module, one entry per error actually
  raised.
- **vulture** — `vulture_whitelist.py`, which currently holds unused imports
  in the test suite.
- **detect-secrets** — `.secrets.baseline`, currently empty: no secrets, no
  false positives.
- **deptry** — only the optional `cairosvg` import, as above.

## Hardware tests

`tests/test_hardware.py` talks to a real X5D/X5DR. It is opt-in twice over:
`make hardware-test` passes `--hardware`, and the unit must answer. It is
read-only and silent: it never sends a Program Change, a rename or a write.
`make check` and CI never pass the flag, so the hardware tests skip there by
design rather than by accident.

The unit refuses the current-program dump with `data load error` in some
modes; that test skips with the unit's reason, and the 164-byte record is
covered by the bulk-dump test instead.

`tests/test_hardware_write.py` is the write probe. It is opt-in twice over:
`make hardware-write-test` sets `X5DED_HW_WRITE=1` and passes `--hardware`.
It backs up the bank, renames A99, sets a byte parameter and a bitfield, and
sets a combination parameter on C99, reading each back and restoring the
original bytes in `finally`. The read-only hardware suite also switches
Combination → Multi → Program and restores Program. The write probe edits one verified FX row on A99 and C99 when those
slots use a mapped effect type, and restores each record; otherwise it
skips and says so. It tests the
family's undo log. It is never
part of `make check` or CI.

The program parameter numbers were verified with the `0x41` edit-buffer probe
(`tools/probe_params.py`, `docs/PARAMETER_NUMBERS.md`). Parameters 0–162 map
to offsets; 152 are editable, 11 are read-only (8 shared-byte fields, 1
fourteen-bit LSB, and 2 multi-byte), and 163 was refused. The combination map has 86 editable, 57
shared-byte read-only and 10 multi-byte. The Multi editor maps parameters 0–127, with 128–143 aliases, 144–162
unchanged and 163 refused; it writes the live edit buffer only
(`x5/multi_change.py`). The
probe tools never send `0x11` or `0x1A`; only the opt-in hardware store
test does.

## Screenshots

`make screenshots` drives the demo device headlessly and writes SVG files to
`docs/screenshots/`. PNG output needs the optional `cairosvg` converter:

```sh
.venv/bin/pip install cairosvg
```

It is not a runtime dependency. Without it, the tool writes SVG and says so.

## One trap worth knowing about

`detect-secrets scan --baseline <file>` **does not check anything.** In
v1.5.0 it merges what it just found into the baseline and rewrites it,
printing nothing and always exiting 0. Used as a check it silently accepts new
secrets *and* records them as accepted. The check is
`detect-secrets-hook --baseline`, which compares and exits 1. That is what
`make audit-secrets` and the pre-commit hook use. To re-baseline deliberately,
run `detect-secrets scan <files> > .secrets.baseline` and review the diff.
