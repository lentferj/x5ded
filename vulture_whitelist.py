"""Names vulture is not to report. Vulture has no per-file ignores, so this
is the baseline mechanism: anything named here is accepted, everything else
still has to be justified.

Each entry is a pre-existing finding at the day the check pipeline was added.
Delete an entry once the underlying code has stopped needing it -- a whitelist
that only grows stops being a baseline and becomes a blacklist.
"""

# tests/test_audit_fixes.py: `tempfile` became unused when a fixture moved to
# tmp_path. It is the test file's own import; removing it is a code change,
# and this pipeline does not edit application or test code to satisfy a tool.
tempfile

# tests/test_favorites.py: `inspect`, imported when the loader-walking test was
# written by hand. Same situation.
inspect
