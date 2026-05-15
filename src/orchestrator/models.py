"""Data models for workspaces and sessions."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


MAX_EVENTS = 500


class SessionStatus(Enum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    DONE = "done"
    ERROR = "error"
    AWAITING_INPUT = "awaiting_input"  # claude needs human input — urgent
    MERGE_CONFLICT = "merge_conflict"  # merge into base left conflicts — needs human


@dataclass
class Checkpoint:
    """A snapshot of workspace state at a point in time."""
    timestamp: float
    commit_hash: str
    message: str
    turn: int


@dataclass
class Workspace:
    """An isolated git worktree with its own Claude Code session."""
    name: str
    branch: str
    worktree_path: Path
    repo_path: Path
    status: SessionStatus = SessionStatus.IDLE
    pid: int | None = None
    prompt: str = ""
    created_at: float = field(default_factory=time.time)
    checkpoints: list[Checkpoint] = field(default_factory=list)
    todos: list[dict] = field(default_factory=list)
    last_output: str = ""
    output_log_path: Path | None = None
    # Structured stream-json events for the OutputView (drilldown-capable
    # rendering, vs the flat string in last_output). Capped at MAX_EVENTS.
    events: list[dict] = field(default_factory=list)
    # Attention-tracking timestamps (epoch seconds).
    last_viewed_at: float | None = None
    last_status_change: float | None = None
    # When muted, attention scoring forces score=0 so this workspace is silent.
    # Default False: idle workspaces nag the user to give them a task.
    muted: bool = False

    @property
    def short_status(self) -> str:
        icons = {
            SessionStatus.IDLE: "~",
            SessionStatus.RUNNING: ">",
            SessionStatus.PAUSED: "||",
            SessionStatus.DONE: "+",
            SessionStatus.ERROR: "!",
            SessionStatus.AWAITING_INPUT: "🔔",
            SessionStatus.MERGE_CONFLICT: "⚠",
        }
        return icons.get(self.status, "?")

    @property
    def age(self) -> str:
        elapsed = time.time() - self.created_at
        if elapsed < 60:
            return f"{int(elapsed)}s"
        if elapsed < 3600:
            return f"{int(elapsed / 60)}m"
        return f"{int(elapsed / 3600)}h{int((elapsed % 3600) / 60)}m"
