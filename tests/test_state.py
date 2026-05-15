"""Round-trip tests for the StateStore."""
from __future__ import annotations

import sys
from pathlib import Path

# Make src/ importable when running pytest from the repo root.
ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from orchestrator.state import SCHEMA_VERSION, StateStore  # noqa: E402


def test_load_missing_returns_default(tmp_path: Path) -> None:
    store = StateStore(tmp_path)
    state = store.load()
    assert state["schema"] == SCHEMA_VERSION
    assert state["last_selected"] is None
    assert state["workspaces"] == {}


def test_save_and_reload(tmp_path: Path) -> None:
    store = StateStore(tmp_path)
    state = store.load()
    state["last_selected"] = "feature/x"
    state["workspaces"]["feature/x"] = {
        "name": "feature/x",
        "branch": "feature/x",
        "prompt": "do the thing",
        "todos": [{"text": "write tests", "done": False}],
        "created_at": "2026-01-01T00:00:00",
        "last_status": "IDLE",
    }
    store.save(state)

    # File exists on disk
    assert (tmp_path / ".conductor" / "state.json").exists()

    # Fresh store reads it back
    store2 = StateStore(tmp_path)
    reloaded = store2.load()
    assert reloaded["last_selected"] == "feature/x"
    assert reloaded["workspaces"]["feature/x"]["prompt"] == "do the thing"
    assert reloaded["workspaces"]["feature/x"]["todos"][0]["text"] == "write tests"


def test_update_workspace_merges_fields(tmp_path: Path) -> None:
    store = StateStore(tmp_path)
    store.update_workspace("feat/a", prompt="first", todos=[])
    store.update_workspace("feat/a", last_status="RUNNING")
    state = store.load()
    ws = state["workspaces"]["feat/a"]
    assert ws["prompt"] == "first"
    assert ws["last_status"] == "RUNNING"
    assert ws["branch"] == "feat/a"


def test_remove_workspace_clears_last_selected(tmp_path: Path) -> None:
    store = StateStore(tmp_path)
    store.update_workspace("feat/a", prompt="x")
    store.set_last_selected("feat/a")
    store.remove_workspace("feat/a")
    state = store.load()
    assert "feat/a" not in state["workspaces"]
    assert state["last_selected"] is None


def test_corrupt_state_returns_default(tmp_path: Path) -> None:
    state_dir = tmp_path / ".conductor"
    state_dir.mkdir()
    (state_dir / "state.json").write_text("not json {{{")
    store = StateStore(tmp_path)
    state = store.load()
    assert state["schema"] == SCHEMA_VERSION
    assert state["workspaces"] == {}
