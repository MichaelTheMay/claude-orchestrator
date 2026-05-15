"""Claude Code session management."""
from __future__ import annotations

import asyncio
import json
import os
import signal
import time
from pathlib import Path

from .models import Checkpoint, SessionStatus, Workspace
from .notify import Notifier
from .telemetry import TokenLedger
from .worktree import WorktreeManager


class SessionManager:
    """Manages Claude Code processes running in worktrees."""

    def __init__(self, worktree_mgr: WorktreeManager, notifications_enabled: bool = True):
        self.worktree_mgr = worktree_mgr
        self.workspaces: dict[str, Workspace] = {}
        self._processes: dict[str, asyncio.subprocess.Process] = {}
        self._output_tasks: dict[str, asyncio.Task] = {}
        self._checkpoint_turn: dict[str, int] = {}
        telemetry_path = self.worktree_mgr.repo_path / ".conductor" / "telemetry.json"
        self.telemetry = TokenLedger(persist_path=telemetry_path)
        self.notifications_enabled = notifications_enabled
        self.notifier = Notifier(sound_enabled=notifications_enabled)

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
        return ws

    async def launch(self, name: str, prompt: str | None = None) -> None:
        """Launch a Claude Code session in the workspace."""
        ws = self.workspaces.get(name)
        if not ws:
            raise ValueError(f"Unknown workspace: {name}")
        if ws.status == SessionStatus.RUNNING:
            return

        if prompt is not None:
            ws.prompt = prompt

        # Build the claude command — stream-json gives us per-turn usage telemetry
        cmd = ["claude", "--no-input", "--output-format", "stream-json", "--verbose"]
        if ws.prompt:
            cmd.extend(["--prompt", ws.prompt])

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
        ws.status = SessionStatus.RUNNING

        # Start output reader
        self._output_tasks[name] = asyncio.create_task(
            self._read_output(name, proc)
        )

    async def launch_interactive(self, name: str, prompt: str | None = None) -> None:
        """Launch an interactive Claude Code session in a new terminal."""
        ws = self.workspaces.get(name)
        if not ws:
            raise ValueError(f"Unknown workspace: {name}")

        cmd_parts = ["claude"]
        if prompt:
            ws.prompt = prompt
            cmd_parts.extend(["--prompt", prompt])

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
                ws.status = SessionStatus.RUNNING

                # Monitor the process
                self._output_tasks[name] = asyncio.create_task(
                    self._monitor_interactive(name, proc)
                )
                return

        raise RuntimeError(
            "No supported terminal emulator found. "
            "Install one of: kitty, alacritty, wezterm, gnome-terminal, xterm"
        )

    async def _monitor_interactive(self, name: str, proc: asyncio.subprocess.Process) -> None:
        """Monitor an interactive session for completion."""
        ws = self.workspaces[name]
        await proc.wait()
        ws.status = SessionStatus.DONE
        ws.pid = None
        self._processes.pop(name, None)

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

                # Extract human-readable text for the Output tab
                text = _extract_event_text(event)
                if text:
                    _append(text + "\n")
        finally:
            if log_file:
                log_file.close()

        exit_code = await proc.wait()
        prev_status = ws.status
        ws.status = SessionStatus.DONE if exit_code == 0 else SessionStatus.ERROR
        ws.pid = None
        self._processes.pop(name, None)

        # Desktop notification + sound on transition from RUNNING
        if prev_status == SessionStatus.RUNNING and self.notifications_enabled:
            if ws.status == SessionStatus.DONE:
                self.notifier.notify(
                    "Claude session complete",
                    f"{name} finished successfully",
                )
                self.notifier.play_sound("done")
            else:
                self.notifier.notify(
                    "Claude session error",
                    f"{name} exited with code {exit_code}",
                    urgency="critical",
                )
                self.notifier.play_sound("error")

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

        ws.status = SessionStatus.IDLE
        ws.pid = None
        self._processes.pop(name, None)

    async def remove_workspace(self, name: str, force: bool = False) -> None:
        """Stop session and remove workspace."""
        await self.stop(name)
        self.worktree_mgr.remove(name, force=force)
        self.workspaces.pop(name, None)
        self._checkpoint_turn.pop(name, None)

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

    def merge(self, name: str) -> str:
        return self.worktree_mgr.merge_to_base(name)

    def get_file_changes(self, name: str) -> list[dict]:
        return self.worktree_mgr.get_file_changes(name)


def _which(name: str) -> bool:
    """Check if a command is available."""
    import shutil
    return shutil.which(name) is not None


def _extract_event_text(event: dict) -> str:
    """Pull human-readable text out of a stream-json event."""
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
                    parts.append(block.get("text", ""))
                elif btype == "tool_use":
                    parts.append(f"[tool: {block.get('name', '')}]")
            return "".join(parts)
        if isinstance(content, str):
            return content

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
            return "".join(parts)

    if etype == "result":
        text = event.get("result") or event.get("text") or ""
        return str(text) if text else ""

    if etype == "system":
        sub = event.get("subtype", "")
        if sub:
            return f"[system: {sub}]"

    return ""
