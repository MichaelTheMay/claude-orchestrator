"""Tests for the tmux persistence helper.

These actually spawn a tmux server. They're skipped when tmux isn't on PATH
so CI environments without it still pass the rest of the suite.
"""
from __future__ import annotations

import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest

from orchestrator import tmux as tmux_mod

pytestmark = pytest.mark.skipif(
    not tmux_mod.has_tmux(), reason="tmux not installed"
)


@pytest.fixture
def unique_session() -> str:
    """A guaranteed-unique session name; auto-cleans on teardown."""
    name = f"conductor-test-{uuid.uuid4().hex[:8]}"
    yield name
    # Best-effort cleanup.
    subprocess.run(
        ["tmux", "kill-session", "-t", name],
        capture_output=True,
    )


def test_session_name_is_stable_and_collision_resistant(tmp_path: Path) -> None:
    repo_a = tmp_path / "a"
    repo_b = tmp_path / "b"
    repo_a.mkdir()
    repo_b.mkdir()
    n1 = tmux_mod.session_name(repo_a, "feature/x")
    n2 = tmux_mod.session_name(repo_a, "feature/x")
    n3 = tmux_mod.session_name(repo_b, "feature/x")
    assert n1 == n2  # stable
    assert n1 != n3  # repo-scoped
    assert n1.startswith("conductor-")
    # Branch chars get sanitized — no slash in the session name.
    assert "/" not in n1


def test_ensure_session_creates_and_is_idempotent(unique_session: str) -> None:
    name = unique_session
    created = tmux_mod.ensure_session(name=name, command=["sleep", "30"])
    assert created is True
    assert tmux_mod.session_exists(name)
    # Second call no-ops.
    created2 = tmux_mod.ensure_session(name=name, command=["sleep", "30"])
    assert created2 is False
    assert tmux_mod.session_exists(name)


def test_list_sessions_includes_conductor_prefix(unique_session: str) -> None:
    name = unique_session
    tmux_mod.ensure_session(name=name, command=["sleep", "30"])
    sessions = tmux_mod.list_sessions()
    assert name in sessions
    assert all(s.startswith("conductor-") for s in sessions)


def test_kill_session_removes_it(unique_session: str) -> None:
    name = unique_session
    tmux_mod.ensure_session(name=name, command=["sleep", "30"])
    assert tmux_mod.session_exists(name)
    assert tmux_mod.kill_session(name)
    # Give tmux a moment to actually tear down.
    for _ in range(20):
        if not tmux_mod.session_exists(name):
            break
        time.sleep(0.05)
    assert not tmux_mod.session_exists(name)


def test_kill_session_returns_false_when_missing() -> None:
    assert tmux_mod.kill_session("conductor-does-not-exist-xyz") is False


def test_session_survives_across_logical_restarts(unique_session: str) -> None:
    """The whole point: create, 'restart' (drop the helper module's refs),
    and verify the session is still discoverable.
    """
    name = unique_session
    tmux_mod.ensure_session(name=name, command=["sleep", "30"])
    # Simulate a restart by re-importing the module.
    import importlib
    from orchestrator import tmux as fresh_tmux
    importlib.reload(fresh_tmux)
    assert fresh_tmux.session_exists(name)
    assert name in fresh_tmux.list_sessions()
