# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Linux TUI (Python + Textual) that orchestrates parallel Claude Code sessions, each running in its own isolated git worktree. A Linux-native alternative to the Mac "Conductor" app (conductor.build).

## Commands

Setup uses a venv at `.venv/` and editable install:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e .
```

Run the TUI against a repo:

```bash
conductor <repo-path>          # launches Textual app
conductor . --init             # writes a conductor.json in the target repo
python -m orchestrator <repo>  # equivalent to the conductor script
```

Tests use pytest with `pythonpath = ["src"]` configured in `pyproject.toml`:

```bash
pytest                                       # all tests
pytest tests/test_attention.py               # one file
pytest tests/test_attention.py::test_name    # one test
```

There is no linter or type checker configured.

## Architecture

The app is a Textual TUI that manages **workspaces** — each workspace is a git worktree under `<repo>/.conductor/worktrees/` containing a Claude Code subprocess. State, telemetry, and per-workspace output logs live under `<repo>/.conductor/` so a repo can be reopened later and rehydrate prior workspaces.

Module layout (under `src/orchestrator/`):

- `__main__.py` — argparse entry point (`conductor` script). Resolves the repo path, optionally writes `conductor.json` via `--init`, then launches `ConductorApp`.
- `app.py` — `ConductorApp` (Textual `App`). Composes the workspace list sidebar, the active `SessionView`, modals (new session, project picker, diff, confirm/input), and wires keybindings. ~1000 lines; this is where most user-facing flows live.
- `session.py` — `SessionManager`. Owns the dict of `Workspace`s and their `asyncio.subprocess.Process` handles. Spawns Claude Code in stream-json mode, reads stdout into structured `events`, drives status transitions (IDLE → RUNNING → AWAITING_INPUT/DONE/ERROR), persists state, handles checkpoints, notifications, and the merge workflow. Loads existing worktrees on startup via `load_workspaces()`.
- `worktree.py` — `WorktreeManager`. Wraps `git worktree` operations, detects default branch, manages a shared dependency cache under `.conductor/cache/` that workspaces can symlink heavy dirs (e.g. `node_modules`, `.venv`) from to avoid reinstalling per worktree.
- `models.py` — `Workspace`, `SessionStatus` (incl. `AWAITING_INPUT` for the alert system), `Checkpoint`. `MAX_EVENTS = 500` bounds the per-workspace event buffer.
- `state.py` — `StateStore`. JSON persistence of workspace metadata (status, prompt, checkpoints, mute flag) to `.conductor/state.json`.
- `telemetry.py` — `TokenLedger`. Tracks per-workspace token usage from Claude Code stream-json events; persists to `.conductor/telemetry.json`.
- `attention.py` — Attention scoring. Computes a per-workspace "needs me now" score that drives sidebar reordering. AWAITING_INPUT > IDLE-nag > everything else; `muted` forces score 0.
- `notify.py` — Desktop notifications + sound for status transitions (subject to per-repo `notifications_enabled`).
- `github.py` — `gh` CLI wrapper for PR stats; gracefully degrades if `gh` is missing.
- `config.py` — `Config` / `RepoConfig` dataclasses loaded from `conductor.json` (per-repo: `default_branch`, `setup_script`, `env_files`, `cache_paths`, `notifications_enabled`, `worktree_dir`).
- `widgets/`
  - `workspace_list.py` — sidebar list, posts `WorkspaceSelected` messages, reorders by attention score.
  - `session_view.py` — the main pane for the active workspace: tabs for the live terminal view, structured event log, todos, diff.
  - `term_view.py` — embedded interactive Claude REPL rendered via `pyte` VT100 emulation.
  - `diff_view.py` — git diff renderer.
  - `modals.py` — new-session config modal (the inline prompt bar), project picker, etc.

### Cross-cutting flows worth knowing

- **Workspace lifecycle.** `SessionManager.create_workspace()` creates a branch + worktree, optionally runs the repo's `setup_script`, symlinks `cache_paths`, copies `env_files`, then either spawns Claude Code immediately (with a starting prompt) or leaves it IDLE awaiting a prompt. Removal is via `git worktree remove` plus cleanup of `.conductor/` artifacts.
- **Stream parsing.** Claude Code is spawned with `--output-format stream-json`; `session.py` parses each JSON line into `Workspace.events`. The same stream drives the token ledger, todo tracking, and the AWAITING_INPUT detector. `events` is capped at `MAX_EVENTS`; the unparsed text is also tee'd to `<worktree>/.conductor/output.log`.
- **State rehydration.** On startup, `SessionManager.load_workspaces()` walks `git worktree list`, filters to those under `worktree_base`, and merges saved status/prompt/checkpoints from `state.json`. Running PIDs do **not** survive a restart — workspaces come back as IDLE.
- **Attention + mute.** Idle workspaces nag by default (score grows over time); `muted=True` silences a workspace entirely. The sidebar reorders live based on `attention.py`'s score, so the workspace that needs the user most floats to the top.

### Configuration

`conductor.json` lives at the **target repo root** (not in this repo). `--init` writes a sensible default. `cache_paths` is opt-in — populate it with dirs like `node_modules`, `.venv`, `target`, `dist` to symlink them from `.conductor/cache/` into each worktree.

## Conventions

- Python 3.11+, `from __future__ import annotations` everywhere, dataclasses for models, asyncio for subprocess + I/O.
- No comments unless the *why* is non-obvious; existing comments follow that bar.
- Tests live in `tests/`, mirror module names (`test_attention.py`, `test_state.py`, `test_telemetry.py`). They are pure unit tests — no Textual app harness, no live `git`/`claude` subprocesses.
