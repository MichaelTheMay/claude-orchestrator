"""Persistent workspace state stored in .conductor/state.json.

State is the source of truth ONLY for ephemeral data that git can't tell us:
- todos
- prompt
- last_status

Git-derived facts (worktree path, branch existence) MUST NOT be overwritten by
this store.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


def _default_state() -> dict[str, Any]:
    return {
        "schema": SCHEMA_VERSION,
        "last_selected": None,
        "workspaces": {},
    }


class StateStore:
    """Owns .conductor/state.json for a given repo."""

    def __init__(self, repo_path: Path) -> None:
        self.repo_path = Path(repo_path).resolve()
        self.state_path = self.repo_path / ".conductor" / "state.json"

    def load(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return _default_state()
        try:
            data = json.loads(self.state_path.read_text())
        except (json.JSONDecodeError, OSError):
            return _default_state()
        if not isinstance(data, dict):
            return _default_state()
        # Best-effort schema normalization
        data.setdefault("schema", SCHEMA_VERSION)
        data.setdefault("last_selected", None)
        if not isinstance(data.get("workspaces"), dict):
            data["workspaces"] = {}
        return data

    def save(self, state: dict[str, Any]) -> None:
        """Atomic write via tmp file + rename."""
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        # Use NamedTemporaryFile in the same directory to ensure atomic rename
        # works across the same filesystem.
        fd, tmp_path = tempfile.mkstemp(
            prefix=".state-", suffix=".json.tmp", dir=str(self.state_path.parent)
        )
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(state, f, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self.state_path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    # ── Helpers ────────────────────────────────────────────────────────

    def update_workspace(self, branch: str, **fields: Any) -> dict[str, Any]:
        state = self.load()
        ws = state["workspaces"].get(branch, {})
        ws.update(fields)
        # Always retain branch identity
        ws["branch"] = branch
        state["workspaces"][branch] = ws
        self.save(state)
        return state

    def remove_workspace(self, branch: str) -> dict[str, Any]:
        state = self.load()
        state["workspaces"].pop(branch, None)
        if state.get("last_selected") == branch:
            state["last_selected"] = None
        self.save(state)
        return state

    def set_last_selected(self, branch: str | None) -> dict[str, Any]:
        state = self.load()
        state["last_selected"] = branch
        self.save(state)
        return state
