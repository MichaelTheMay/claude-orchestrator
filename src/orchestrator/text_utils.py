"""Small string helpers shared across modules."""
from __future__ import annotations

import re
import time


_SLUG_KEEP = re.compile(r"[^a-z0-9]+")


def slugify(text: str, max_len: int = 60) -> str:
    """Turn 'Add Foo Bar!' into 'add-foo-bar'.

    Lowercases, collapses non-alphanumeric runs into single hyphens, strips
    leading/trailing hyphens, truncates to max_len. Empty result becomes
    'workspace' so the caller always gets something git-safe.
    """
    if not text:
        return "workspace"
    s = _SLUG_KEEP.sub("-", text.lower()).strip("-")
    if not s:
        return "workspace"
    if len(s) > max_len:
        s = s[:max_len].rstrip("-") or "workspace"
    return s


def format_relative_time(seconds_ago: float, now: float | None = None) -> str:
    """Human-readable elapsed time: '12s ago', '3m ago', '2h ago', '4d ago'.

    `seconds_ago` is a delta in seconds (positive = past). `now` is unused
    here but kept for API symmetry with absolute-timestamp callers.
    """
    s = max(0, int(seconds_ago))
    if s < 60:
        return f"{s}s ago"
    if s < 3600:
        return f"{s // 60}m ago"
    if s < 86400:
        return f"{s // 3600}h ago"
    return f"{s // 86400}d ago"


def format_relative_from_epoch(ts: float, now: float | None = None) -> str:
    """`format_relative_time` for absolute epoch timestamps."""
    base = now if now is not None else time.time()
    return format_relative_time(base - ts)
