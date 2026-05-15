"""Configuration management via conductor.json."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


DEFAULT_CONFIG_NAME = "conductor.json"


@dataclass
class RepoConfig:
    """Per-repository configuration."""
    path: str = ""
    default_branch: str = "main"
    setup_script: str = ""
    env_files: list[str] = field(default_factory=lambda: [".env"])
    worktree_dir: str = ".conductor/worktrees"
    pre_merge_todos: list[str] = field(default_factory=list)
    cache_paths: list[str] = field(default_factory=list)
    notifications_enabled: bool = True
    # When True (default), embedded claude sessions run inside detached tmux
    # sessions so they survive conductor restarts. Falls back to ephemeral
    # pty.fork() if tmux is not installed.
    persistent_sessions: bool = True


@dataclass
class Config:
    """Top-level orchestrator configuration."""
    repos: dict[str, RepoConfig] = field(default_factory=dict)
    default_agent: str = "claude"
    max_parallel: int = 8
    auto_checkpoint: bool = True
    checkpoint_interval: int = 60

    @classmethod
    def load(cls, path: Path | None = None) -> Config:
        if path is None:
            path = Path.cwd() / DEFAULT_CONFIG_NAME
        if not path.exists():
            return cls()
        data = json.loads(path.read_text())
        repos = {}
        for name, rdata in data.get("repos", {}).items():
            # Tolerate unknown keys from older/newer schemas
            allowed = {f.name for f in RepoConfig.__dataclass_fields__.values()}
            filtered = {k: v for k, v in rdata.items() if k in allowed}
            repos[name] = RepoConfig(**filtered)
        return cls(
            repos=repos,
            default_agent=data.get("default_agent", "claude"),
            max_parallel=data.get("max_parallel", 8),
            auto_checkpoint=data.get("auto_checkpoint", True),
            checkpoint_interval=data.get("checkpoint_interval", 60),
        )

    def save(self, path: Path | None = None) -> None:
        if path is None:
            path = Path.cwd() / DEFAULT_CONFIG_NAME
        data = {
            "default_agent": self.default_agent,
            "max_parallel": self.max_parallel,
            "auto_checkpoint": self.auto_checkpoint,
            "checkpoint_interval": self.checkpoint_interval,
            "repos": {},
        }
        for name, repo in self.repos.items():
            data["repos"][name] = {
                "path": repo.path,
                "default_branch": repo.default_branch,
                "setup_script": repo.setup_script,
                "env_files": repo.env_files,
                "worktree_dir": repo.worktree_dir,
                "pre_merge_todos": repo.pre_merge_todos,
                "cache_paths": repo.cache_paths,
                "notifications_enabled": repo.notifications_enabled,
            }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2) + "\n")
