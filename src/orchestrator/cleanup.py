"""Cleanup suggestions for stale workspaces (read-only).

We never delete anything from here — we just identify candidates and emit a
copy-pasteable script. Workspace removal happens via the TUI's `x` action
or `git worktree remove` manually, so the user stays in control.
"""
from __future__ import annotations

from typing import Iterable

from .models import SessionStatus, Workspace


_REMOVABLE_STATUSES = {SessionStatus.DONE, SessionStatus.ERROR}


def find_cleanup_candidates(
    workspaces: Iterable[Workspace],
) -> list[Workspace]:
    """Workspaces safe to suggest removing: DONE or ERROR, not muted.

    Sorted by name for deterministic output.
    """
    return sorted(
        (ws for ws in workspaces if ws.status in _REMOVABLE_STATUSES and not ws.muted),
        key=lambda ws: ws.name,
    )


def format_cleanup_suggestions(
    workspaces: Iterable[Workspace],
    sizes: dict[str, int] | None = None,
) -> str:
    from .disk import format_size

    candidates = find_cleanup_candidates(workspaces)
    if not candidates:
        return "No cleanup candidates (no DONE or ERROR workspaces).\n"

    lines = [f"{len(candidates)} cleanup candidate(s):", ""]
    total = 0
    for ws in candidates:
        size_str = ""
        if sizes is not None:
            sz = sizes.get(ws.name, 0)
            total += sz
            size_str = f"  ({format_size(sz)})"
        lines.append(f"  {ws.status.value:<8}  {ws.name}{size_str}")
    if sizes is not None:
        lines.append("")
        lines.append(f"Total reclaimable: {format_size(total)}")
    lines.append("")
    lines.append("To remove (review before running):")
    for ws in candidates:
        lines.append(f"  git worktree remove {ws.worktree_path}")
    return "\n".join(lines) + "\n"
