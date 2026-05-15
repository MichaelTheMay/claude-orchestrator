"""Tests for merge_to_base, abort_merge, complete_merge.

Each test sets up a fresh git repo + worktree, exercises a merge path, and
asserts the MergeResult plus the post-state of the main repo.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from orchestrator.config import RepoConfig
from orchestrator.worktree import MergeResult, WorktreeManager


def _git(cwd: Path, *args: str) -> str:
    r = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return r.stdout


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "t@example.com")
    _git(path, "config", "user.name", "Test")
    # Mirror the real project: worktrees live under .conductor/ which is
    # gitignored so the main repo stays clean while branches checkout.
    (path / ".gitignore").write_text(".conductor/\n")
    (path / "README.md").write_text("hello\n")
    _git(path, "add", ".gitignore", "README.md")
    _git(path, "commit", "-q", "-m", "init")


def _make_worktree(mgr: WorktreeManager, branch: str) -> Path:
    base = mgr.worktree_base / branch
    base.parent.mkdir(parents=True, exist_ok=True)
    _git(mgr.repo_path, "worktree", "add", "-b", branch, str(base))
    return base


def test_clean_merge_succeeds(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    mgr = WorktreeManager(repo, RepoConfig(default_branch="main"))
    wt = _make_worktree(mgr, "feat-a")
    (wt / "new.txt").write_text("hi\n")
    _git(wt, "add", "new.txt")
    _git(wt, "commit", "-q", "-m", "feat")

    result = mgr.merge_to_base("feat-a")
    assert isinstance(result, MergeResult)
    assert result.success is True
    assert result.conflicts == []
    # Main repo should now have the new file committed.
    assert (repo / "new.txt").exists()


def test_conflict_returns_files_and_leaves_merge_in_progress(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    # Diverge: edit README on main…
    (repo / "README.md").write_text("main change\n")
    _git(repo, "commit", "-aqm", "main edit")
    mgr = WorktreeManager(repo, RepoConfig(default_branch="main"))
    # …and on the worktree branch from before the main edit:
    _git(repo, "worktree", "add", "-b", "feat-b", str(mgr.worktree_base / "feat-b"), "HEAD~1")
    wt = mgr.worktree_base / "feat-b"
    (wt / "README.md").write_text("branch change\n")
    _git(wt, "commit", "-aqm", "branch edit")

    result = mgr.merge_to_base("feat-b")
    assert result.success is False
    assert "README.md" in result.conflicts
    assert mgr.is_merge_in_progress()

    # Abort restores the repo.
    aborted = mgr.abort_merge()
    assert aborted.success is True
    assert not mgr.is_merge_in_progress()


def test_complete_merge_after_resolution(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "README.md").write_text("main change\n")
    _git(repo, "commit", "-aqm", "main edit")
    mgr = WorktreeManager(repo, RepoConfig(default_branch="main"))
    _git(repo, "worktree", "add", "-b", "feat-c", str(mgr.worktree_base / "feat-c"), "HEAD~1")
    wt = mgr.worktree_base / "feat-c"
    (wt / "README.md").write_text("branch change\n")
    _git(wt, "commit", "-aqm", "branch edit")

    result = mgr.merge_to_base("feat-c")
    assert result.conflicts
    # Simulate the user resolving the conflict.
    (repo / "README.md").write_text("resolved\n")
    completed = mgr.complete_merge("feat-c")
    assert completed.success is True
    assert not mgr.is_merge_in_progress()


def test_complete_merge_refuses_when_markers_remain(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "README.md").write_text("main change\n")
    _git(repo, "commit", "-aqm", "main edit")
    mgr = WorktreeManager(repo, RepoConfig(default_branch="main"))
    _git(repo, "worktree", "add", "-b", "feat-d", str(mgr.worktree_base / "feat-d"), "HEAD~1")
    wt = mgr.worktree_base / "feat-d"
    (wt / "README.md").write_text("branch change\n")
    _git(wt, "commit", "-aqm", "branch edit")

    mgr.merge_to_base("feat-d")
    # Leave the unresolved file in place.
    completed = mgr.complete_merge("feat-d")
    assert completed.success is False
    assert "README.md" in completed.conflicts
    # Cleanup so the temp dir is removable.
    mgr.abort_merge()


def test_dirty_main_repo_blocks_merge(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    mgr = WorktreeManager(repo, RepoConfig(default_branch="main"))
    _make_worktree(mgr, "feat-e")
    # Pollute the main repo.
    (repo / "dirty.txt").write_text("uncommitted\n")

    result = mgr.merge_to_base("feat-e")
    assert result.success is False
    assert result.aborted is True
    assert "uncommitted" in result.message.lower()
    assert not mgr.is_merge_in_progress()


def test_dirty_worktree_blocks_merge(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    mgr = WorktreeManager(repo, RepoConfig(default_branch="main"))
    wt = _make_worktree(mgr, "feat-f")
    # Commit nothing; just leave a dirty file in the worktree.
    (wt / "wip.txt").write_text("wip\n")

    result = mgr.merge_to_base("feat-f")
    assert result.success is False
    assert result.aborted is True
    assert "uncommitted" in result.message.lower()


def test_double_merge_blocked(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "README.md").write_text("main change\n")
    _git(repo, "commit", "-aqm", "main edit")
    mgr = WorktreeManager(repo, RepoConfig(default_branch="main"))
    _git(repo, "worktree", "add", "-b", "feat-g", str(mgr.worktree_base / "feat-g"), "HEAD~1")
    wt = mgr.worktree_base / "feat-g"
    (wt / "README.md").write_text("branch change\n")
    _git(wt, "commit", "-aqm", "branch edit")

    first = mgr.merge_to_base("feat-g")
    assert first.conflicts
    # Try again while still mid-merge.
    second = mgr.merge_to_base("feat-g")
    assert second.success is False
    assert "already in progress" in second.message.lower()
    mgr.abort_merge()
