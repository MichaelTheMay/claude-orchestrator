"""Data models for workspaces and sessions."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class SessionStatus(Enum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    DONE = "done"
    ERROR = "error"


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
    # Attention-tracking timestamps (epoch seconds).
    last_viewed_at: float | None = None
    last_status_change: float | None = None

    @property
    def short_status(self) -> str:
        icons = {
            SessionStatus.IDLE: "~",
            SessionStatus.RUNNING: ">",
            SessionStatus.PAUSED: "||",
            SessionStatus.DONE: "+",
            SessionStatus.ERROR: "!",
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
