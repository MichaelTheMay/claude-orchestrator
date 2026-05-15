"""Plain-text status dump for `conductor --status` (no TUI).

Formats an attention-sorted table of workspaces to stdout so it can be
piped, grepped, or used from cron without launching Textual.
"""
from __future__ import annotations

import json
from typing import Iterable

from .models import SessionStatus, Workspace


def filter_rows_by_status(
    rows: Iterable[tuple[Workspace, int]], status_spec: str
) -> list[tuple[Workspace, int]]:
    """Keep rows whose status matches any name in the comma-separated spec.

    Names are case-insensitive and match `SessionStatus.value`. Raises
    ValueError listing the unknown names so the CLI can surface a clear error.
    """
    wanted = {s.strip().lower() for s in status_spec.split(",") if s.strip()}
    if not wanted:
        return list(rows)
    valid = {s.value for s in SessionStatus}
    unknown = wanted - valid
    if unknown:
        raise ValueError(
            f"unknown status(es): {', '.join(sorted(unknown))}. "
            f"Valid: {', '.join(sorted(valid))}"
        )
    return [(ws, score) for ws, score in rows if ws.status.value in wanted]


def format_status_summary(rows: Iterable[tuple[Workspace, int]]) -> str:
    """One-line tally: '3 running, 1 awaiting_input, 5 idle (2 muted)'."""
    rows = list(rows)
    if not rows:
        return "0 workspaces"
    counts: dict[str, int] = {}
    muted = 0
    for ws, _ in rows:
        counts[ws.status.value] = counts.get(ws.status.value, 0) + 1
        if ws.muted:
            muted += 1
    parts = [f"{n} {status}" for status, n in sorted(counts.items())]
    tail = f" ({muted} muted)" if muted else ""
    return ", ".join(parts) + tail


def format_status_table(
    rows: Iterable[tuple[Workspace, int]],
    sizes: dict[str, int] | None = None,
    tags: dict[str, list[str]] | None = None,
) -> str:
    """Render (workspace, attention_score) pairs as a fixed-width table.

    Columns: SCORE  STATUS  NAME  BRANCH  AGE  [SIZE]  FLAGS
    Higher score first is the caller's responsibility — we render as given.
    If `sizes` is given, a SIZE column is inserted.
    """
    from .disk import format_size

    rows = list(rows)
    if not rows:
        return "No workspaces.\n"

    name_w = max(len(ws.name) for ws, _ in rows)
    name_w = max(name_w, len("NAME"))
    branch_w = max(len(ws.branch) for ws, _ in rows)
    branch_w = max(branch_w, len("BRANCH"))

    size_col = ""
    if sizes is not None:
        size_col = f"  {'SIZE':>9}"

    header = (
        f"{'SCORE':>5}  {'STATUS':<14}  {'NAME':<{name_w}}  "
        f"{'BRANCH':<{branch_w}}  {'AGE':>6}{size_col}  FLAGS"
    )
    lines = [header, "-" * len(header)]
    for ws, score in rows:
        bits = []
        if ws.muted:
            bits.append("muted")
        if tags is not None:
            ws_tags = tags.get(ws.name, [])
            if ws_tags:
                bits.append("#" + ",#".join(ws_tags))
        flags = " ".join(bits)
        size_part = ""
        if sizes is not None:
            size_part = f"  {format_size(sizes.get(ws.name, 0)):>9}"
        lines.append(
            f"{score:>5}  {ws.status.value:<14}  {ws.name:<{name_w}}  "
            f"{ws.branch:<{branch_w}}  {ws.age:>6}{size_part}  {flags}"
        )
    return "\n".join(lines) + "\n"


def format_status_json(
    rows: Iterable[tuple[Workspace, int]],
    sizes: dict[str, int] | None = None,
    tags: dict[str, list[str]] | None = None,
) -> str:
    """Same data as the table, but JSON for scripts / pipes.

    If `sizes` is provided (mapping workspace name → bytes), each entry gets
    a `size_bytes` field.
    """
    payload = []
    for ws, score in rows:
        entry = {
            "name": ws.name,
            "branch": ws.branch,
            "status": ws.status.value,
            "score": score,
            "muted": ws.muted,
            "age": ws.age,
            "worktree_path": str(ws.worktree_path),
            "pid": ws.pid,
        }
        if sizes is not None:
            entry["size_bytes"] = sizes.get(ws.name, 0)
        if tags is not None:
            entry["tags"] = tags.get(ws.name, [])
        payload.append(entry)
    return json.dumps(payload, indent=2) + "\n"
