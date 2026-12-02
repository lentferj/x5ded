# x5ded -- development checks.
#
# Everything here is also wired into .pre-commit-config.yaml, so `make check`
# and `git commit` are held to the same standard.
#
# Override the interpreter/venv if yours lives elsewhere:
#     make check PY=.venv/bin/python BIN=.venv/bin

VENV_BIN := $(shell if [ -x .venv/Scripts/python.exe ]; then echo .venv/Scripts; else echo .venv/bin; fi)
PY ?= $(VENV_BIN)/python
BIN ?= $(VENV_BIN)

# Tracked files PLUS untracked-but-not-ignored ones. A brand new module is
# untracked until it is committed, and it is exactly that file the pipeline
# must hold to the full rule set -- so `git ls-files` alone would leave the
# one gap that matters. --exclude-standard keeps .venv and the caches out.
PYFILES := $(shell git ls-files --cached --others --exclude-standard '*.py')

# Every file is now `ruff format` clean, so nothing is deferred: the whole
# tree is format-checked, and the ruff-format pre-commit hook has no exclude
# list either. FORMAT_DEFERRED was the escape hatch used while 17 pre-existing
# modules were reformatted (2026-10-02). It is kept, empty, so that re-adding a
# file to it remains a one-line change if another sweep is ever needed.
FORMAT_DEFERRED :=

# Files ruff must not lint or format. vulture_whitelist.py is a list of bare
# names rather than code. It is excluded via `extend-exclude` in pyproject for
# ruff's own traversal, but that does not apply when a path is passed
# explicitly on the command line, as the recipes below do.
RUFF_NONCODE := vulture_whitelist.py

.DEFAULT_GOAL := help
.PHONY: help check ci lint format typecheck test coverage audit audit-vulns \
        audit-deadcode audit-deps audit-secrets venv bootstrap hardware-test test-hardware hardware-write-test screenshots

help:
	@echo "make check        everything below, in order; stops on first failure"
	@echo "make ci           alias for check"
	@echo "make bootstrap    install the project and the pinned toolchain"
	@echo "make lint         ruff check + ruff format --check"
	@echo "make format       rewrite every file with ruff format (the fixer)"
	@echo "make typecheck    mypy"
	@echo "make test         pytest with coverage, term-missing"
	@echo "make hardware-test run read-only hardware tests against a real X5DR"
	@echo "make test-hardware alias for hardware-test"
	@echo "make hardware-write-test opt-in write test; A99/C99, restores"
	@echo "make screenshots  capture demo browser screenshots into docs/screenshots"
	@echo "make audit        pip-audit, vulture, deptry, detect-secrets"
	@echo "make venv         create .venv and install runtime + dev deps"

check: lint typecheck test audit
	@echo "all checks passed"

lint:
	@echo "== ruff check =="
	$(PY) -m ruff check .
	@echo "== ruff format --check =="
	$(PY) -m ruff format --check \
		$(filter-out $(FORMAT_DEFERRED) $(RUFF_NONCODE),$(PYFILES))

format:
	$(PY) -m ruff format $(filter-out $(RUFF_NONCODE),$(PYFILES))

typecheck:
	@echo "== mypy =="
	$(PY) -m mypy

test:
	@echo "== pytest =="
	$(PY) -m pytest

hardware-test:
	$(PY) -m pytest tests/test_hardware.py --hardware -rs

test-hardware: hardware-test

hardware-write-test:
	X5DED_HW_WRITE=1 $(PY) -m pytest tests/test_hardware_write.py --hardware -rs

screenshots:
	$(PY) tools/capture_screenshots.py

audit: audit-vulns audit-deadcode audit-deps audit-secrets

# Audits what this project declares, not whatever happens to be installed in
# the ambient environment. Auditing the venv would report CVEs in unrelated
# system packages and drown the project's own dependencies in noise.
#
# vinsynlib is normally an index dependency (it is on PyPI) and is audited with
# the rest. During the syxdb-library adoption it is temporarily pinned to a git
# branch in pyproject.toml; the audit still runs over the declared dependencies,
# but a git URL dependency may not be resolvable by pip-audit the way a PyPI
# release is. Revert the pin to a version constraint when the library releases.
audit-vulns:
	@echo "== pip-audit: runtime dependencies (from pyproject.toml) =="
	@$(PY) -c "import pathlib, tomllib; \
	    data = tomllib.load(open('pyproject.toml', 'rb')); \
	    pathlib.Path('.audit-runtime-req.txt').write_text(\
	        ''.join(r + chr(10) for r in data['project']['dependencies']))"
	$(PY) -m pip_audit --progress-spinner=off -r .audit-runtime-req.txt
	@rm -f .audit-runtime-req.txt
	@echo "== pip-audit: development tooling (requirements-dev.txt) =="
	$(PY) -m pip_audit --progress-spinner=off --no-deps -r requirements-dev.txt

audit-deadcode:
	@echo "== vulture =="
	$(PY) -m vulture

audit-deps:
	@echo "== deptry =="
	$(PY) -m deptry .

# NOTE: the check is detect-secrets-HOOK, not `scan --baseline`.
# `detect-secrets scan --baseline <file>` does not check anything: in v1.5.0 it
# merges what it just found into the baseline and rewrites it, printing
# nothing and exiting 0. Used in a Makefile that silently accepts new secrets
# and poisons the baseline with them. The hook does the comparison and exits 1.
audit-secrets:
	@echo "== detect-secrets =="
	$(PY) -m detect_secrets.pre_commit_hook --baseline .secrets.baseline $(PYFILES) \
		Makefile README.md pyproject.toml requirements-dev.txt  # pragma: allowlist secret

venv:
	python3 -m venv --system-site-packages .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -e . -r requirements-dev.txt
	$(PY) -m pre_commit install

bootstrap:
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -e . -r requirements-dev.txt
	$(PY) -m pre_commit install

ci: check
