"""Disk-usage helpers for workspace worktrees."""
from __future__ import annotations

import os
from pathlib import Path


def workspace_size(path: Path) -> int:
    """Bytes used by `path` (recursive).

    Skips symlinks so symlinked dep caches don't get double-counted across
    every worktree. Silently skips files that disappear during the walk.
    """
    if not path.exists():
        return 0
    total = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        # Don't descend into symlinked directories.
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for name in files:
            full = os.path.join(root, name)
            try:
                st = os.lstat(full)
            except OSError:
                continue
            if not os.path.islink(full):
                total += st.st_size
    return total


_UNITS = ["B", "KB", "MB", "GB", "TB"]


def format_size(num_bytes: int) -> str:
    """Render bytes as a short human-readable string."""
    if num_bytes < 0:
        return "?"
    n = float(num_bytes)
    for unit in _UNITS:
        if n < 1024 or unit == _UNITS[-1]:
            if unit == "B":
                return f"{int(n)} B"
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} {_UNITS[-1]}"
