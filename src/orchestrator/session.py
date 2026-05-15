"""Claude Code session management."""
from __future__ import annotations

import asyncio
import os
import signal
import time
from pathlib import Path

from .models import Checkpoint, SessionStatus, Workspace
from .worktree import WorktreeManager


class SessionManager:
    """Manages Claude Code processes running in worktrees."""

    def __init__(self, worktree_mgr: WorktreeManager):
        self.worktree_mgr = worktree_mgr
        self.workspaces: dict[str, Workspace] = {}
        self._processes: dict[str, asyncio.subprocess.Process] = {}
        self._output_tasks: dict[str, asyncio.Task] = {}
        self._checkpoint_turn: dict[str, int] = {}
        self.load_workspaces()

    def load_workspaces(self) -> None:
        """Load existing worktrees as workspaces."""
        try:
            worktrees = self.worktree_mgr.list_worktrees()
        except Exception:
            return
        
        for wt in worktrees:
            try:
                path = Path(wt["path"])
                # Skip the main repo worktree
                if path == self.worktree_mgr.repo_path:
                    continue
                # Only load worktrees within our managed directory
                try:
                    path.relative_to(self.worktree_mgr.worktree_base)
                except ValueError:
                    continue  # Not within our worktree base
                
                branch = wt.get("branch")
                if not branch:
                    # Fallback to path name if branch not found
                    branch = path.name
                if branch.startswith("refs/heads/"):
                    branch = branch.replace("refs/heads/", "")
                
                # Set up output log path
                log_dir = path / ".conductor"
                log_path = log_dir / "output.log"
                
                # Try to read existing output if available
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
                    last_output=last_output[-8000:] if last_output else "",  # Keep last 8000 chars
                )
                self.workspaces[branch] = ws
                self._checkpoint_turn[branch] = 0
            except Exception:
                # Skip this worktree if there's an error
                continue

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

        # Build the claude command
        cmd = ["claude"]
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
        """Read output from a non-interactive Claude Code process."""
        ws = self.workspaces[name]
        assert proc.stdout is not None

        log_file = None
        if ws.output_log_path:
            log_file = open(ws.output_log_path, "a")

        try:
            while True:
                line = await proc.stdout.readline()
                if not line:
                    break
                decoded = line.decode("utf-8", errors="replace")
                ws.last_output += decoded
                # Keep only last 10000 chars in memory
                if len(ws.last_output) > 10000:
                    ws.last_output = ws.last_output[-8000:]
                if log_file:
                    log_file.write(decoded)
                    log_file.flush()
        finally:
            if log_file:
                log_file.close()

        exit_code = await proc.wait()
        ws.status = SessionStatus.DONE if exit_code == 0 else SessionStatus.ERROR
        ws.pid = None
        self._processes.pop(name, None)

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
