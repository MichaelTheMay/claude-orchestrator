from __future__ import annotations

from pathlib import Path

from orchestrator.bulk import select_idle_unmuted, select_muted
from orchestrator.models import SessionStatus, Workspace


def _ws(name: str, status: SessionStatus = SessionStatus.IDLE, muted: bool = False) -> Workspace:
    ws = Workspace(
        name=name,
        branch=name,
        worktree_path=Path(f"/tmp/{name}"),
        repo_path=Path("/tmp/repo"),
    )
    ws.status = status
    ws.muted = muted
    return ws


def test_select_idle_unmuted_picks_idle_and_unmuted():
    workspaces = [
        _ws("a", SessionStatus.IDLE, muted=False),
        _ws("b", SessionStatus.RUNNING, muted=False),
        _ws("c", SessionStatus.IDLE, muted=True),
        _ws("d", SessionStatus.IDLE, muted=False),
        _ws("e", SessionStatus.AWAITING_INPUT, muted=False),
    ]
    assert select_idle_unmuted(workspaces) == ["a", "d"]


def test_select_idle_unmuted_empty():
    assert select_idle_unmuted([]) == []


def test_select_idle_unmuted_all_running():
    workspaces = [_ws("a", SessionStatus.RUNNING), _ws("b", SessionStatus.RUNNING)]
    assert select_idle_unmuted(workspaces) == []


def test_select_muted():
    workspaces = [
        _ws("a", muted=True),
        _ws("b", muted=False),
        _ws("c", muted=True),
    ]
    assert select_muted(workspaces) == ["a", "c"]


def test_preserves_input_order():
    workspaces = [
        _ws("z", SessionStatus.IDLE),
        _ws("a", SessionStatus.IDLE),
        _ws("m", SessionStatus.IDLE),
    ]
    assert select_idle_unmuted(workspaces) == ["z", "a", "m"]
