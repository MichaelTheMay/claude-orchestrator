"""tmux helper for persistent claude sessions.

Each workspace runs claude inside a detached tmux session named after the
repo+branch. When conductor exits the tmux session keeps running, and on
restart we re-attach instead of spawning a fresh REPL.

Session names are scoped by (repo, branch) so two different repos with
the same branch name don't collide.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path


SESSION_PREFIX = "conductor-"


def has_tmux() -> bool:
    """True if tmux is installed and on PATH."""
    return shutil.which("tmux") is not None


def session_name(repo_path: Path, branch: str) -> str:
    """Stable, collision-resistant session name for (repo, branch)."""
    key = f"{repo_path.resolve()}|{branch}"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
    # Sanitize the branch for the human-readable suffix — tmux rejects
    # certain characters in session names.
    safe_branch = "".join(c if c.isalnum() or c in "-_" else "-" for c in branch)[:32]
    return f"{SESSION_PREFIX}{safe_branch}-{digest}"


def list_sessions() -> list[str]:
    """All conductor-managed tmux sessions currently on this host."""
    if not has_tmux():
        return []
    result = subprocess.run(
        ["tmux", "ls", "-F", "#S"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return []
    return [
        line.strip()
        for line in result.stdout.splitlines()
        if line.strip().startswith(SESSION_PREFIX)
    ]


def session_exists(name: str) -> bool:
    """True if a tmux session with this exact name is alive."""
    if not has_tmux():
        return False
    result = subprocess.run(
        ["tmux", "has-session", "-t", name],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def ensure_session(
    name: str,
    command: list[str],
    cwd: Path | None = None,
    cols: int = 100,
    rows: int = 30,
) -> bool:
    """Create the session if missing; no-op if it already exists.

    Returns True if a new session was created, False if it was already running.
    """
    if session_exists(name):
        return False
    args = [
        "tmux", "new-session", "-d", "-s", name,
        "-x", str(cols), "-y", str(rows),
    ]
    if cwd is not None:
        args += ["-c", str(cwd)]
    args.append(" ".join(_shell_quote(c) for c in command))
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"tmux new-session failed: {result.stderr.strip()}")
    return True


def kill_session(name: str) -> bool:
    """Terminate the tmux session (and its claude child). True on success."""
    if not session_exists(name):
        return False
    result = subprocess.run(
        ["tmux", "kill-session", "-t", name],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def attach_command(name: str) -> list[str]:
    """The command that, when exec'd inside a PTY, attaches to the session.

    Returns a single tmux invocation that creates-if-missing and attaches.
    """
    return ["tmux", "attach-session", "-t", name]


def _shell_quote(s: str) -> str:
    """Minimal shell-quoting suitable for tmux's `new-session` shell-command."""
    if not s or any(c in s for c in " \t'\"\\$`|&;()<>"):
        return "'" + s.replace("'", "'\\''") + "'"
    return s
