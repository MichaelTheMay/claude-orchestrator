from __future__ import annotations

from pathlib import Path

from orchestrator.cleanup import find_cleanup_candidates, format_cleanup_suggestions
from orchestrator.models import SessionStatus, Workspace


def _ws(name: str, status: SessionStatus, muted: bool = False) -> Workspace:
    ws = Workspace(
        name=name,
        branch=f"br/{name}",
        worktree_path=Path(f"/tmp/wt/{name}"),
        repo_path=Path("/tmp/repo"),
    )
    ws.status = status
    ws.muted = muted
    return ws


def test_candidates_done_and_error_only():
    workspaces = [
        _ws("a", SessionStatus.DONE),
        _ws("b", SessionStatus.RUNNING),
        _ws("c", SessionStatus.ERROR),
        _ws("d", SessionStatus.IDLE),
        _ws("e", SessionStatus.AWAITING_INPUT),
    ]
    names = [ws.name for ws in find_cleanup_candidates(workspaces)]
    assert names == ["a", "c"]


def test_candidates_excludes_muted():
    workspaces = [
        _ws("a", SessionStatus.DONE, muted=True),
        _ws("b", SessionStatus.DONE),
    ]
    names = [ws.name for ws in find_cleanup_candidates(workspaces)]
    assert names == ["b"]


def test_candidates_sorted_by_name():
    workspaces = [
        _ws("zebra", SessionStatus.DONE),
        _ws("apple", SessionStatus.DONE),
        _ws("mango", SessionStatus.ERROR),
    ]
    names = [ws.name for ws in find_cleanup_candidates(workspaces)]
    assert names == ["apple", "mango", "zebra"]


def test_format_empty():
    assert "No cleanup candidates" in format_cleanup_suggestions([])


def test_format_includes_remove_commands():
    workspaces = [_ws("a", SessionStatus.DONE), _ws("b", SessionStatus.ERROR)]
    out = format_cleanup_suggestions(workspaces)
    assert "git worktree remove /tmp/wt/a" in out
    assert "git worktree remove /tmp/wt/b" in out
    assert "2 cleanup candidate" in out


def test_format_includes_total_size_when_provided():
    workspaces = [_ws("a", SessionStatus.DONE), _ws("b", SessionStatus.ERROR)]
    out = format_cleanup_suggestions(
        workspaces,
        sizes={"a": 1024, "b": 2048},
    )
    assert "Total reclaimable" in out
    assert "3.0 KB" in out


def test_format_no_size_block_when_sizes_absent():
    workspaces = [_ws("a", SessionStatus.DONE)]
    out = format_cleanup_suggestions(workspaces)
    assert "Total reclaimable" not in out
