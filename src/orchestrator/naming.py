"""Workspace name validation.

Catches obvious git/branch problems before `git worktree add` errors out.
Returns a human-readable error message, or None when the name is acceptable.
"""
from __future__ import annotations

import re


# Git ref rules (a subset that covers the common foot-guns):
#  - no whitespace, no control chars
#  - no leading/trailing slash, no `..`, no `@{`
#  - no shell-special chars that would surprise users in shell snippets
_FORBIDDEN_CHARS = set(' \t\n\r~^:?*[\\"\'`$<>|;()')
_RESERVED = {"HEAD", "FETCH_HEAD", "ORIG_HEAD", "MERGE_HEAD"}
_MIN_LEN = 1
_MAX_LEN = 100


def validate_workspace_name(name: str) -> str | None:
    if name is None:
        return "name is required"
    if len(name) < _MIN_LEN:
        return "name cannot be empty"
    if len(name) > _MAX_LEN:
        return f"name too long ({len(name)} > {_MAX_LEN})"
    if name != name.strip():
        return "name has leading or trailing whitespace"
    if name.startswith("/") or name.endswith("/"):
        return "name cannot start or end with '/'"
    if name.startswith(".") or name.endswith("."):
        return "name cannot start or end with '.'"
    if ".." in name:
        return "name cannot contain '..'"
    if "@{" in name:
        return "name cannot contain '@{'"
    if "//" in name:
        return "name cannot contain consecutive slashes"
    if name in _RESERVED:
        return f"'{name}' is a reserved git ref"
    bad = sorted({c for c in name if c in _FORBIDDEN_CHARS or ord(c) < 0x20})
    if bad:
        rendered = ", ".join(repr(c) for c in bad)
        return f"name contains forbidden character(s): {rendered}"
    if not re.search(r"[A-Za-z0-9]", name):
        return "name must contain at least one alphanumeric character"
    return None
