"""Plain-text status dump for `conductor --status` (no TUI).

Formats an attention-sorted table of workspaces to stdout so it can be
piped, grepped, or used from cron without launching Textual.
"""
from __future__ import annotations

import json
from typing import Iterable

from .models import Workspace


def format_status_table(rows: Iterable[tuple[Workspace, int]]) -> str:
    """Render (workspace, attention_score) pairs as a fixed-width table.

    Columns: SCORE  STATUS  NAME  BRANCH  AGE  [MUTED]
    Higher score first is the caller's responsibility — we render as given.
    """
    rows = list(rows)
    if not rows:
        return "No workspaces.\n"

    name_w = max(len(ws.name) for ws, _ in rows)
    name_w = max(name_w, len("NAME"))
    branch_w = max(len(ws.branch) for ws, _ in rows)
    branch_w = max(branch_w, len("BRANCH"))

    header = (
        f"{'SCORE':>5}  {'STATUS':<14}  {'NAME':<{name_w}}  "
        f"{'BRANCH':<{branch_w}}  {'AGE':>6}  FLAGS"
    )
    lines = [header, "-" * len(header)]
    for ws, score in rows:
        flags = "muted" if ws.muted else ""
        lines.append(
            f"{score:>5}  {ws.status.value:<14}  {ws.name:<{name_w}}  "
            f"{ws.branch:<{branch_w}}  {ws.age:>6}  {flags}"
        )
    return "\n".join(lines) + "\n"


def format_status_json(rows: Iterable[tuple[Workspace, int]]) -> str:
    """Same data as the table, but JSON for scripts / pipes."""
    payload = [
        {
            "name": ws.name,
            "branch": ws.branch,
            "status": ws.status.value,
            "score": score,
            "muted": ws.muted,
            "age": ws.age,
            "worktree_path": str(ws.worktree_path),
            "pid": ws.pid,
        }
        for ws, score in rows
    ]
    return json.dumps(payload, indent=2) + "\n"
