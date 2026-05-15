"""Tail helper for workspace output logs.

We read from the end in chunks instead of slurping the whole file so this
stays cheap even on multi-megabyte logs.
"""
from __future__ import annotations

from pathlib import Path


_CHUNK = 8192


def tail_lines(path: Path, n: int) -> str:
    """Return the last `n` lines of `path` (or fewer if the file is shorter).

    Trailing newline preserved. Missing file → empty string.
    """
    if n <= 0 or not path.exists():
        return ""
    try:
        size = path.stat().st_size
    except OSError:
        return ""
    if size == 0:
        return ""

    with path.open("rb") as f:
        buf = b""
        # +1 because the last line typically ends in \n; we want N lines, so
        # we need at least N+1 newlines (or fewer if file shorter).
        needed_newlines = n + 1
        pos = size
        while pos > 0 and buf.count(b"\n") < needed_newlines:
            read_size = min(_CHUNK, pos)
            pos -= read_size
            f.seek(pos)
            buf = f.read(read_size) + buf

    text = buf.decode("utf-8", errors="replace")
    lines = text.splitlines(keepends=True)
    return "".join(lines[-n:])
