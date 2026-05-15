from __future__ import annotations

from pathlib import Path

from orchestrator.models import SessionStatus, Workspace
from orchestrator.status_dump import format_status_table


def _ws(name: str, branch: str, status: SessionStatus, muted: bool = False) -> Workspace:
    ws = Workspace(
        name=name,
        branch=branch,
        worktree_path=Path(f"/tmp/{name}"),
        repo_path=Path("/tmp/repo"),
    )
    ws.status = status
    ws.muted = muted
    return ws


def test_empty_returns_message():
    assert format_status_table([]) == "No workspaces.\n"


def test_renders_header_and_row():
    rows = [(_ws("auth", "feat/auth", SessionStatus.RUNNING), 42)]
    out = format_status_table(rows)
    assert "SCORE" in out and "STATUS" in out and "NAME" in out
    assert "running" in out
    assert "auth" in out
    assert "feat/auth" in out
    assert "42" in out


def test_muted_flag_appears():
    rows = [(_ws("a", "b", SessionStatus.IDLE, muted=True), 0)]
    out = format_status_table(rows)
    assert "muted" in out


def test_unmuted_no_flag():
    rows = [(_ws("a", "b", SessionStatus.IDLE, muted=False), 0)]
    out = format_status_table(rows)
    last_line = out.strip().splitlines()[-1]
    assert "muted" not in last_line


def test_preserves_caller_order():
    rows = [
        (_ws("z", "br-z", SessionStatus.IDLE), 10),
        (_ws("a", "br-a", SessionStatus.RUNNING), 99),
    ]
    out = format_status_table(rows).splitlines()
    body = out[2:]
    assert body[0].split()[2] == "z"
    assert body[1].split()[2] == "a"


def test_column_alignment_with_varied_widths():
    rows = [
        (_ws("short", "x", SessionStatus.IDLE), 1),
        (_ws("a-much-longer-name", "feature/long-branch", SessionStatus.RUNNING), 2),
    ]
    out = format_status_table(rows)
    body = [ln for ln in out.splitlines() if "short" in ln or "longer-name" in ln]
    assert len(body) == 2
    assert len(body[0]) == len(body[1])
