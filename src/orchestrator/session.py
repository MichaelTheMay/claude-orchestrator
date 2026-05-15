"""Claude Code session management."""
from __future__ import annotations

import asyncio
import json
import os
import signal
import time
from pathlib import Path

from .config import Config
from .models import MAX_EVENTS, Checkpoint, SessionStatus, Workspace
from .notify import Notifier
from .state import StateStore
from .telemetry import TokenLedger
from .worktree import WorktreeManager


class SessionManager:
    """Manages Claude Code processes running in worktrees."""

    def __init__(
        self,
        worktree_mgr: WorktreeManager,
        config: Config | None = None,
    ):
        self.worktree_mgr = worktree_mgr
        self.config = config or Config()
        self.workspaces: dict[str, Workspace] = {}
        self._processes: dict[str, asyncio.subprocess.Process] = {}
        self._output_tasks: dict[str, asyncio.Task] = {}
        self._checkpoint_turn: dict[str, int] = {}
        self._auto_checkpoint_tasks: dict[str, asyncio.Task] = {}
        self.state_store = StateStore(worktree_mgr.repo_path)
        self._state = self.state_store.load()
        telemetry_path = worktree_mgr.repo_path / ".conductor" / "telemetry.json"
        self.telemetry = TokenLedger(persist_path=telemetry_path)
        # Notification enable flag: any repo with notifications_enabled=False disables;
        # default True when no per-repo config is loaded.
        self.notifications_enabled = (
            all(r.notifications_enabled for r in self.config.repos.values())
            if self.config.repos
            else True
        )
        self.notifier = Notifier(sound_enabled=self.notifications_enabled)
        self.load_workspaces()

    def load_workspaces(self) -> None:
        """Discover existing worktrees from git and register them, merging saved state."""
        try:
            worktrees = self.worktree_mgr.list_worktrees()
        except Exception:
            return

        for wt in worktrees:
            try:
                path = Path(wt["path"])
                if path == self.worktree_mgr.repo_path:
                    continue
                try:
                    path.relative_to(self.worktree_mgr.worktree_base)
                except ValueError:
                    continue

                branch = wt.get("branch") or path.name
                if branch.startswith("refs/heads/"):
                    branch = branch.replace("refs/heads/", "")

                log_dir = path / ".conductor"
                log_path = log_dir / "output.log"

                last_output = ""
                if log_path.exists():
                    try:
                        with open(log_path, "r") as f:
                            last_output = f.read()
                    except Exception:
                        pass

                ws = Workspace(
                    name=branch,
                    branch=branch,
                    worktree_path=path,
                    repo_path=self.worktree_mgr.repo_path,
                    output_log_path=log_path,
                    last_output=last_output[-8000:] if last_output else "",
                )
                self.adopt_workspace(ws)
            except Exception:
                continue

        # Re-adopt any persistent tmux sessions that survived our last exit.
        # If a tmux session named `conductor-<branch>-<hash>` exists for a
        # workspace we just loaded, mark it RUNNING — the user can reattach
        # by selecting the workspace and clicking Start.
        self._rehydrate_tmux_status()

    def _rehydrate_tmux_status(self) -> None:
        from . import tmux as tmux_mod
        if not tmux_mod.has_tmux():
            return
        try:
            live = set(tmux_mod.list_sessions())
        except Exception:
            return
        if not live:
            return
        for ws in self.workspaces.values():
            name = tmux_mod.session_name(self.worktree_mgr.repo_path, ws.branch)
            if name in live:
                # Don't override AWAITING_INPUT / MERGE_CONFLICT — those are
                # still the most urgent thing to surface. Just bump anything
                # that came back as IDLE up to RUNNING so the sidebar reflects
                # reality.
                if ws.status == SessionStatus.IDLE:
                    ws.status = SessionStatus.RUNNING
                    ws.last_status_change = time.time()
                    self._persist_workspace(ws)

    # ── State persistence ──────────────────────────────────────────────

    @staticmethod
    def _apply_saved_to_workspace(ws: Workspace, saved: dict) -> None:
        if "prompt" in saved and not ws.prompt:
            ws.prompt = saved.get("prompt") or ""
        todos = saved.get("todos")
        if isinstance(todos, list) and not ws.todos:
            ws.todos = [
                {"text": t.get("text", ""), "done": bool(t.get("done", False))}
                for t in todos
                if isinstance(t, dict)
            ]
        last_status = saved.get("last_status")
        if last_status:
            try:
                ws.status = SessionStatus[last_status]
            except KeyError:
                try:
                    ws.status = SessionStatus(last_status.lower())
                except ValueError:
                    pass
        # Attention-tracking timestamps
        for fld in ("last_viewed_at", "last_status_change"):
            val = saved.get(fld)
            if isinstance(val, (int, float)) and getattr(ws, fld) is None:
                setattr(ws, fld, float(val))
        if "muted" in saved:
            ws.muted = bool(saved.get("muted"))

    def adopt_workspace(self, ws: Workspace) -> Workspace:
        """Register a workspace, merging any saved state on top."""
        existing = self.workspaces.get(ws.branch)
        if existing is not None:
            return existing
        saved = self._state.get("workspaces", {}).get(ws.branch)
        if saved:
            self._apply_saved_to_workspace(ws, saved)
        self.workspaces[ws.branch] = ws
        self._checkpoint_turn.setdefault(ws.branch, 0)
        return ws

    def _persist_workspace(self, ws: Workspace) -> None:
        try:
            self.state_store.update_workspace(
                ws.branch,
                name=ws.name,
                prompt=ws.prompt,
                todos=list(ws.todos),
                created_at=ws.created_at,
                last_status=ws.status.name,
                last_viewed_at=ws.last_viewed_at,
                last_status_change=ws.last_status_change,
                muted=ws.muted,
            )
        except OSError:
            pass

    def toggle_mute(self, name: str) -> bool | None:
        """Flip workspace.muted; returns the new value, or None if unknown."""
        ws = self.workspaces.get(name)
        if ws is None:
            return None
        ws.muted = not ws.muted
        self._persist_workspace(ws)
        return ws.muted

    def mark_viewed(self, name: str) -> None:
        """Record that the user opened this workspace's view (drops attention score)."""
        import time as _t
        ws = self.workspaces.get(name)
        if ws is None:
            return
        ws.last_viewed_at = _t.time()
        self._persist_workspace(ws)

    def add_todo(self, name: str, text: str, done: bool = False) -> bool:
        ws = self.workspaces.get(name)
        if not ws:
            return False
        ws.todos.append({"text": text, "done": done})
        self._persist_workspace(ws)
        return True

    def set_prompt(self, name: str, prompt: str) -> bool:
        ws = self.workspaces.get(name)
        if not ws:
            return False
        ws.prompt = prompt
        self._persist_workspace(ws)
        return True

    def _set_status(self, ws: Workspace, status: SessionStatus) -> None:
        prev = ws.status
        if prev != status:
            ws.last_status_change = time.time()
        ws.status = status
        self._persist_workspace(ws)
        # Escalate AWAITING_INPUT — drop everything urgency.
        if status == SessionStatus.AWAITING_INPUT and prev != SessionStatus.AWAITING_INPUT:
            # Terminal bell — terminal will flash/beep natively.
            try:
                import sys as _sys
                _sys.stderr.write("\a")
                _sys.stderr.flush()
            except Exception:
                pass
            if self.notifications_enabled:
                self.notifier.notify(
                    "Claude needs your input",
                    f"{ws.name} is waiting — switch to it",
                    urgency="critical",
                )
                self.notifier.play_sound("error")  # use the distinct urgent sound
        # Same escalation for merge conflicts — they're equally blocking.
        if status == SessionStatus.MERGE_CONFLICT and prev != SessionStatus.MERGE_CONFLICT:
            try:
                import sys as _sys
                _sys.stderr.write("\a")
                _sys.stderr.flush()
            except Exception:
                pass
            if self.notifications_enabled:
                self.notifier.notify(
                    "Merge conflict",
                    f"{ws.name} has conflicts — resolve or abort",
                    urgency="critical",
                )
                self.notifier.play_sound("error")
        # Notification + sound on transition from RUNNING
        if prev == SessionStatus.RUNNING and self.notifications_enabled:
            if status == SessionStatus.DONE:
                self.notifier.notify("Claude session complete", f"{ws.name} finished successfully")
                self.notifier.play_sound("done")
            elif status == SessionStatus.ERROR:
                self.notifier.notify(
                    "Claude session error",
                    f"{ws.name} exited with error",
                    urgency="critical",
                )
                self.notifier.play_sound("error")

    async def create_workspace(
        self,
        name: str,
        base_branch: str | None = None,
        prompt: str = "",
    ) -> Workspace:
        """Create a new workspace with its own worktree."""
        worktree_path = await self.worktree_mgr.create_async(name, base_branch)

        # Run setup script
        setup_output = await self.worktree_mgr.run_setup_script_async(worktree_path)

        # Set up output log
        log_dir = worktree_path / ".conductor"
        log_dir.mkdir(exist_ok=True)
        log_path = log_dir / "output.log"

        ws = Workspace(
            name=name,
            branch=name,
            worktree_path=worktree_path,
            repo_path=self.worktree_mgr.repo_path,
            prompt=prompt,
            output_log_path=log_path,
        )
        if setup_output:
            ws.last_output = f"[setup]\n{setup_output}\n"
        self.workspaces[name] = ws
        self._checkpoint_turn[name] = 0
        self._persist_workspace(ws)
        return ws

    async def launch(
        self,
        name: str,
        prompt: str | None = None,
        bypass_permissions: bool = False,
    ) -> None:
        """Launch a Claude Code session in the workspace.

        When `bypass_permissions=True`, passes --dangerously-skip-permissions so
        claude won't pause for tool approval — used by the inline 'Resume w/
        bypass' action when a workspace is in AWAITING_INPUT.
        """
        ws = self.workspaces.get(name)
        if not ws:
            raise ValueError(f"Unknown workspace: {name}")
        if ws.status == SessionStatus.RUNNING:
            return

        if prompt is not None:
            ws.prompt = prompt

        cmd = [
            "claude",
            "-p",
            "--output-format",
            "stream-json",
            "--verbose",
            "--include-partial-messages",
        ]
        if bypass_permissions:
            cmd.append("--dangerously-skip-permissions")
        if ws.prompt:
            cmd.append(ws.prompt)

        env = os.environ.copy()
        env["CLAUDE_CODE_WORKTREE"] = str(ws.worktree_path)

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(ws.worktree_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=env,
        )

        self._processes[name] = proc
        ws.pid = proc.pid
        self._set_status(ws, SessionStatus.RUNNING)

        # Start output reader
        self._output_tasks[name] = asyncio.create_task(
            self._read_output(name, proc)
        )
        self._maybe_start_auto_checkpoint(ws)

    async def launch_interactive(self, name: str, prompt: str | None = None) -> None:
        """Launch an interactive Claude Code session in a new terminal."""
        ws = self.workspaces.get(name)
        if not ws:
            raise ValueError(f"Unknown workspace: {name}")

        cmd_parts = ["claude"]
        if prompt:
            ws.prompt = prompt
            cmd_parts.append(prompt)

        # Try various terminal emulators
        terminals = [
            ("kitty", ["kitty", "--title", f"Conductor: {name}", "--directory", str(ws.worktree_path), "--"]),
            ("alacritty", ["alacritty", "--title", f"Conductor: {name}", "--working-directory", str(ws.worktree_path), "-e"]),
            ("wezterm", ["wezterm", "start", "--cwd", str(ws.worktree_path), "--"]),
            ("gnome-terminal", ["gnome-terminal", f"--title=Conductor: {name}", f"--working-directory={ws.worktree_path}", "--"]),
            ("xterm", ["xterm", "-title", f"Conductor: {name}", "-e", f"cd {ws.worktree_path} &&"]),
        ]

        for term_name, term_cmd in terminals:
            if _which(term_name):
                full_cmd = term_cmd + cmd_parts
                proc = await asyncio.create_subprocess_exec(
                    *full_cmd,
                    cwd=str(ws.worktree_path),
                )
                self._processes[name] = proc
                ws.pid = proc.pid
                self._set_status(ws, SessionStatus.RUNNING)

                # Monitor the process
                self._output_tasks[name] = asyncio.create_task(
                    self._monitor_interactive(name, proc)
                )
                self._maybe_start_auto_checkpoint(ws)
                return

        raise RuntimeError(
            "No supported terminal emulator found. "
            "Install one of: kitty, alacritty, wezterm, gnome-terminal, xterm"
        )

    async def _monitor_interactive(self, name: str, proc: asyncio.subprocess.Process) -> None:
        """Monitor an interactive session for completion."""
        ws = self.workspaces[name]
        await proc.wait()
        self._set_status(ws, SessionStatus.DONE)
        ws.pid = None
        self._processes.pop(name, None)
        self._cancel_auto_checkpoint(name)

    async def _read_output(self, name: str, proc: asyncio.subprocess.Process) -> None:
        """Read stream-json output from a headless Claude Code process.

        Each line is expected to be a JSON event; we extract human-readable
        text for the Output tab and feed usage events to the TokenLedger.
        Non-JSON lines (warnings, errors) are passed through unchanged.
        """
        ws = self.workspaces[name]
        assert proc.stdout is not None

        log_file = None
        if ws.output_log_path:
            log_file = open(ws.output_log_path, "a")

        def _append(text: str) -> None:
            ws.last_output += text
            if len(ws.last_output) > 10000:
                ws.last_output = ws.last_output[-8000:]
            if log_file:
                log_file.write(text)
                log_file.flush()

        # Track if claude needs human input (permission denial / question).
        needs_input = False
        last_result_text = ""

        try:
            while True:
                line = await proc.stdout.readline()
                if not line:
                    break
                decoded = line.decode("utf-8", errors="replace")
                stripped = decoded.strip()
                if not stripped:
                    continue
                try:
                    event = json.loads(stripped)
                except (json.JSONDecodeError, ValueError):
                    _append(decoded)
                    continue

                # Record token usage telemetry
                try:
                    self.telemetry.record(ws.branch, event)
                except Exception:
                    pass

                # Append to structured event log (capped)
                try:
                    ws.events.append(event)
                    if len(ws.events) > MAX_EVENTS:
                        ws.events = ws.events[-MAX_EVENTS:]
                except Exception:
                    pass

                # Detect approval-required / impeded state
                if event.get("type") == "result":
                    denials = event.get("permission_denials") or []
                    if denials:
                        needs_input = True
                    last_result_text = str(event.get("result") or "")

                # Extract human-readable text for the Output tab
                text = _extract_event_text(event)
                if text:
                    _append(text + "\n")
        finally:
            if log_file:
                log_file.close()

        exit_code = await proc.wait()

        # Question heuristic: claude's final text ends with `?` or contains
        # approval-seeking phrasing.
        if not needs_input and last_result_text:
            t = last_result_text.lower().strip()
            if t.endswith("?") or any(
                phrase in t
                for phrase in (
                    "should i ",
                    "do you want",
                    "please confirm",
                    "would you like",
                    "approve",
                    "permission denied",
                )
            ):
                needs_input = True

        if needs_input:
            self._set_status(ws, SessionStatus.AWAITING_INPUT)
        else:
            self._set_status(
                ws, SessionStatus.DONE if exit_code == 0 else SessionStatus.ERROR
            )
        ws.pid = None
        self._processes.pop(name, None)
        self._cancel_auto_checkpoint(name)

    async def stop(self, name: str) -> None:
        """Stop a running session."""
        ws = self.workspaces.get(name)
        proc = self._processes.get(name)
        if not ws or not proc:
            return

        try:
            proc.send_signal(signal.SIGINT)
            try:
                await asyncio.wait_for(proc.wait(), timeout=5)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
        except ProcessLookupError:
            pass

        self._set_status(ws, SessionStatus.IDLE)
        ws.pid = None
        self._processes.pop(name, None)
        self._cancel_auto_checkpoint(name)

    async def remove_workspace(self, name: str, force: bool = False) -> None:
        """Stop session and remove workspace."""
        await self.stop(name)
        self.worktree_mgr.remove(name, force=force)
        self.workspaces.pop(name, None)
        self._checkpoint_turn.pop(name, None)
        try:
            self.state_store.remove_workspace(name)
        except OSError:
            pass

    def checkpoint(self, name: str, message: str = "") -> Checkpoint | None:
        """Create a checkpoint in the workspace."""
        ws = self.workspaces.get(name)
        if not ws:
            return None

        turn = self._checkpoint_turn.get(name, 0) + 1
        self._checkpoint_turn[name] = turn

        if not message:
            message = f"Turn {turn}"

        commit_hash = self.worktree_mgr.create_checkpoint(name, message)
        if commit_hash.startswith("checkpoint failed"):
            return None

        cp = Checkpoint(
            timestamp=time.time(),
            commit_hash=commit_hash,
            message=message,
            turn=turn,
        )
        ws.checkpoints.append(cp)
        return cp

    def revert(self, name: str, checkpoint_index: int) -> bool:
        """Revert workspace to a checkpoint by index."""
        ws = self.workspaces.get(name)
        if not ws or checkpoint_index >= len(ws.checkpoints):
            return False
        cp = ws.checkpoints[checkpoint_index]
        self.worktree_mgr.revert_to_checkpoint(name, cp.commit_hash)
        # Trim future checkpoints
        ws.checkpoints = ws.checkpoints[: checkpoint_index + 1]
        return True

    def get_diff(self, name: str) -> str:
        return self.worktree_mgr.get_diff(name)

    def get_log(self, name: str) -> str:
        return self.worktree_mgr.get_log(name)

    def get_status(self, name: str) -> str:
        return self.worktree_mgr.get_status(name)

    def merge(self, name: str):
        """Attempt a merge and update workspace status based on outcome.

        Returns the MergeResult so the UI can drive next steps (modal,
        toast, etc).
        """
        from .worktree import MergeResult  # local import to avoid cycle issues
        ws = self.workspaces.get(name)
        result: MergeResult = self.worktree_mgr.merge_to_base(name)
        if ws is not None:
            if result.success:
                # Mark DONE so attention drops it.
                self._set_status(ws, SessionStatus.DONE)
                ws.last_viewed_at = time.time()
            elif result.conflicts:
                # Push to front via attention pipeline.
                self._set_status(ws, SessionStatus.MERGE_CONFLICT)
            # Pre-flight failures (aborted=True without conflicts) leave
            # status untouched — nothing happened that needs attention.
            self._persist_workspace(ws)
        return result

    def abort_merge(self, name: str):
        from .worktree import MergeResult  # local import
        ws = self.workspaces.get(name)
        result: MergeResult = self.worktree_mgr.abort_merge()
        if ws is not None and ws.status == SessionStatus.MERGE_CONFLICT and result.success:
            # Conflict cleared; drop back to IDLE so the user can decide next steps.
            self._set_status(ws, SessionStatus.IDLE)
            self._persist_workspace(ws)
        return result

    def complete_merge(self, name: str):
        from .worktree import MergeResult  # local import
        ws = self.workspaces.get(name)
        result: MergeResult = self.worktree_mgr.complete_merge(name)
        if ws is not None and result.success:
            self._set_status(ws, SessionStatus.DONE)
            ws.last_viewed_at = time.time()
            self._persist_workspace(ws)
        return result

    def get_file_changes(self, name: str) -> list[dict]:
        return self.worktree_mgr.get_file_changes(name)

    # ── Auto-checkpoint scheduler ──────────────────────────────────────

    def _maybe_start_auto_checkpoint(self, ws: Workspace) -> None:
        if not getattr(self.config, "auto_checkpoint", False):
            return
        interval = max(5, int(getattr(self.config, "checkpoint_interval", 60) or 60))
        # Avoid duplicates
        existing = self._auto_checkpoint_tasks.get(ws.branch)
        if existing and not existing.done():
            return
        task = asyncio.create_task(self._auto_checkpoint_loop(ws, interval))
        self._auto_checkpoint_tasks[ws.branch] = task

    def _cancel_auto_checkpoint(self, name: str) -> None:
        task = self._auto_checkpoint_tasks.pop(name, None)
        if task and not task.done():
            task.cancel()

    async def _auto_checkpoint_loop(self, ws: Workspace, interval: int) -> None:
        """Periodically checkpoint a running workspace when it has changes."""
        try:
            while ws.status == SessionStatus.RUNNING:
                await asyncio.sleep(interval)
                if ws.status != SessionStatus.RUNNING:
                    break
                try:
                    if not self.worktree_mgr.has_changes(ws.branch):
                        continue
                    changes = self.worktree_mgr.get_file_changes(ws.branch)
                    files_changed = len(changes)
                    output_lines = ws.last_output.count("\n") if ws.last_output else 0
                    msg = (
                        f"[auto] {output_lines} output lines, "
                        f"{files_changed} file{'s' if files_changed != 1 else ''} changed"
                    )
                    self.checkpoint(ws.branch, msg)
                except Exception:
                    # Never let auto-checkpoint failure crash the loop
                    continue
        except asyncio.CancelledError:
            return


def _which(name: str) -> bool:
    """Check if a command is available."""
    import shutil
    return shutil.which(name) is not None


def _extract_event_text(event: dict) -> str:
    """Pull human-readable text out of a stream-json event.

    Filters out the firehose of `system: hook_started / hook_response / init /
    status` events — only assistant text, tool calls, tool results, and the
    final result are surfaced.
    """
    if not isinstance(event, dict):
        return ""
    etype = event.get("type", "")
    message = event.get("message")

    if etype == "assistant" and isinstance(message, dict):
        content = message.get("content", [])
        if isinstance(content, list):
            parts = []
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "text":
                    text = block.get("text", "")
                    if text:
                        parts.append(text)
                elif btype == "tool_use":
                    name = block.get("name", "")
                    inp = block.get("input", {})
                    # Keep tool calls short — first arg value, truncated.
                    summary = ""
                    if isinstance(inp, dict) and inp:
                        first_v = next(iter(inp.values()), "")
                        summary = str(first_v)[:80]
                    parts.append(f"\n[bold cyan]› {name}[/]  [dim]{summary}[/]")
            return "\n".join(p for p in parts if p) + ("\n" if parts else "")
        if isinstance(content, str):
            return content + "\n"

    if etype == "user" and isinstance(message, dict):
        content = message.get("content", [])
        if isinstance(content, list):
            parts = []
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    raw = block.get("content", "")
                    if isinstance(raw, list):
                        for b in raw:
                            if isinstance(b, dict) and b.get("type") == "text":
                                parts.append(b.get("text", ""))
                    elif isinstance(raw, str):
                        parts.append(raw)
            joined = "".join(parts).strip()
            if joined:
                # Truncate giant tool outputs in the live log.
                if len(joined) > 800:
                    joined = joined[:800] + " …[truncated]"
                return f"[dim]{joined}[/]\n"

    if etype == "result":
        text = event.get("result") or event.get("text") or ""
        if text:
            return f"\n[bold green]✓ {text}[/]\n"

    # Drop all system events (hook_started, hook_response, init, status, etc.) —
    # they're high-volume noise. Surface only true error subtypes.
    if etype == "system":
        sub = event.get("subtype", "")
        if "error" in sub.lower():
            return f"[red][system error: {sub}][/]\n"

    return ""
