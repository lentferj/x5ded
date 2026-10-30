# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  x5ded contributors
#
# This file is part of x5ded.
#
# x5ded is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 2 of the License, or (at your option) any later
# version.

"""The build line: which x5ded and which vinsynlib are running.

One function, so the command line's ``--help`` epilog and the TUI's help
screen cannot drift apart about which build is running. The facts come from
:func:`vinsynlib.build.build_of`; this module only decides the words.
"""

from __future__ import annotations

from vinsynlib import spec
from vinsynlib.build import build_of

__all__ = ["build_epilog", "build_line"]


def build_line() -> str:
    """One line naming both builds: this tool, and the library under it.

    Both, because they are installed separately and only one of them is
    usually the bug. A checkout names its commit; a release names its
    version. A build that cannot be identified says "an unknown version"
    rather than inventing one.
    """
    parts: list[str] = []
    for name, origin in (("x5ded", __file__), ("vinsynlib", None)):
        build = build_of(name, origin=origin)
        where = build.version or "an unknown version"
        if build.commit:
            tagged = ""
            if build.tag:
                tagged = f", {build.tag.removeprefix('refs/tags/')}"
            where += f" ({build.commit[:7]}{tagged})"
        parts.append(f"{name} {where}")
    return "built from " + " and ".join(parts)


def build_epilog() -> str:
    """The shared ``--help`` epilog: the build, then the exit codes.

    The numbers come from :mod:`vinsynlib.spec`, so the two front ends and
    the family cannot drift about what an exit code means.
    """
    return (
        f"{build_line()}\n\n"
        "exit codes:\n"
        f"  {spec.EXIT_OK}  it worked\n"
        f"  {spec.EXIT_ERROR}  it did not work (error: ... on stderr)\n"
        f"  {spec.EXIT_USAGE}  the command line itself was wrong"
    )
