"""Git worktree management."""
from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path

from .config import RepoConfig


class WorktreeError(Exception):
    pass


class WorktreeManager:
    """Manages git worktrees for isolated agent workspaces."""

    def __init__(self, repo_path: Path, config: RepoConfig | None = None):
        self.repo_path = repo_path.resolve()
        self.config = config or RepoConfig()
        self.worktree_base = self.repo_path / self.config.worktree_dir

    def _git(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
        result = subprocess.run(
            ["git", *args],
            cwd=cwd or self.repo_path,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise WorktreeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
        return result

    def ensure_repo(self) -> None:
        """Verify the path is a git repo."""
        if not (self.repo_path / ".git").exists():
            raise WorktreeError(f"Not a git repository: {self.repo_path}")

    def get_default_branch(self) -> str:
        """Detect the default branch (main/master)."""
        try:
            result = self._git("symbolic-ref", "refs/remotes/origin/HEAD", "--short")
            return result.stdout.strip().replace("origin/", "")
        except WorktreeError:
            for candidate in ("main", "master"):
                try:
                    self._git("rev-parse", "--verify", candidate)
                    return candidate
                except WorktreeError:
                    continue
            return "main"

    def create(self, branch_name: str, base_branch: str | None = None) -> Path:
        """Create a new worktree with its own branch."""
        self.ensure_repo()
        self.worktree_base.mkdir(parents=True, exist_ok=True)

        worktree_path = self.worktree_base / branch_name
        if worktree_path.exists():
            raise WorktreeError(f"Worktree already exists: {worktree_path}")

        if base_branch is None:
            base_branch = self.config.default_branch or self.get_default_branch()

        # Create the worktree with a new branch
        self._git("worktree", "add", "-b", branch_name, str(worktree_path), base_branch)

        # Copy env files
        for env_file in self.config.env_files:
            src = self.repo_path / env_file
            if src.exists():
                dst = worktree_path / env_file
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

        return worktree_path

    async def create_async(self, branch_name: str, base_branch: str | None = None) -> Path:
        """Async wrapper for create."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.create, branch_name, base_branch)

    def run_setup_script(self, worktree_path: Path) -> str:
        """Run the setup script in a worktree, if configured."""
        if not self.config.setup_script:
            return ""
        result = subprocess.run(
            ["bash", "-c", self.config.setup_script],
            cwd=worktree_path,
            capture_output=True,
            text=True,
            timeout=300,
        )
        return result.stdout + result.stderr

    async def run_setup_script_async(self, worktree_path: Path) -> str:
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.run_setup_script, worktree_path)

    def remove(self, branch_name: str, force: bool = False) -> None:
        """Remove a worktree and optionally its branch."""
        worktree_path = self.worktree_base / branch_name
        args = ["worktree", "remove"]
        if force:
            args.append("--force")
        args.append(str(worktree_path))
        self._git(*args)
        # Clean up branch
        try:
            self._git("branch", "-D" if force else "-d", branch_name)
        except WorktreeError:
            pass

    def list_worktrees(self) -> list[dict]:
        """List all worktrees for this repo."""
        result = self._git("worktree", "list", "--porcelain")
        worktrees = []
        current: dict = {}
        for line in result.stdout.strip().split("\n"):
            if not line:
                if current:
                    worktrees.append(current)
                    current = {}
                continue
            if line.startswith("worktree "):
                current["path"] = line.split(" ", 1)[1]
            elif line.startswith("HEAD "):
                current["head"] = line.split(" ", 1)[1]
            elif line.startswith("branch "):
                current["branch"] = line.split(" ", 1)[1].replace("refs/heads/", "")
            elif line == "bare":
                current["bare"] = True
        if current:
            worktrees.append(current)
        return worktrees

    def get_diff(self, branch_name: str, base_branch: str | None = None) -> str:
        """Get the diff between a worktree branch and its base."""
        if base_branch is None:
            base_branch = self.config.default_branch or self.get_default_branch()
        worktree_path = self.worktree_base / branch_name
        # Include both committed and uncommitted changes
        try:
            # Committed changes vs base
            committed = self._git(
                "diff", f"{base_branch}...{branch_name}", cwd=worktree_path
            ).stdout
        except WorktreeError:
            committed = ""
        try:
            # Uncommitted changes
            uncommitted = self._git("diff", "HEAD", cwd=worktree_path).stdout
        except WorktreeError:
            uncommitted = ""
        if uncommitted:
            return committed + "\n--- Uncommitted changes ---\n" + uncommitted
        return committed

    def get_log(self, branch_name: str, base_branch: str | None = None, max_count: int = 50) -> str:
        """Get commit log for a worktree branch since it diverged from base."""
        if base_branch is None:
            base_branch = self.config.default_branch or self.get_default_branch()
        try:
            result = self._git(
                "log", "--oneline", f"--max-count={max_count}",
                f"{base_branch}..{branch_name}",
            )
            return result.stdout.strip()
        except WorktreeError:
            return ""

    def get_status(self, branch_name: str) -> str:
        """Get git status in a worktree."""
        worktree_path = self.worktree_base / branch_name
        try:
            result = self._git("status", "--short", cwd=worktree_path)
            return result.stdout.strip()
        except WorktreeError:
            return ""

    def create_checkpoint(self, branch_name: str, message: str) -> str:
        """Create a checkpoint commit in the worktree."""
        worktree_path = self.worktree_base / branch_name
        try:
            self._git("add", "-A", cwd=worktree_path)
            self._git("commit", "-m", f"[checkpoint] {message}", "--allow-empty", cwd=worktree_path)
            result = self._git("rev-parse", "HEAD", cwd=worktree_path)
            return result.stdout.strip()
        except WorktreeError as e:
            return f"checkpoint failed: {e}"

    def revert_to_checkpoint(self, branch_name: str, commit_hash: str) -> None:
        """Revert a worktree to a specific checkpoint."""
        worktree_path = self.worktree_base / branch_name
        self._git("reset", "--hard", commit_hash, cwd=worktree_path)

    def merge_to_base(self, branch_name: str, base_branch: str | None = None) -> str:
        """Merge a worktree branch back into the base branch."""
        if base_branch is None:
            base_branch = self.config.default_branch or self.get_default_branch()
        # Switch main repo to base branch and merge
        self._git("checkout", base_branch)
        try:
            result = self._git("merge", "--no-ff", branch_name, "-m", f"Merge {branch_name}")
            return result.stdout.strip()
        except WorktreeError as e:
            return f"Merge conflict: {e}"

    def get_file_changes(self, branch_name: str, base_branch: str | None = None) -> list[dict]:
        """Get a summary of changed files."""
        if base_branch is None:
            base_branch = self.config.default_branch or self.get_default_branch()
        try:
            result = self._git(
                "diff", "--stat", "--name-status",
                f"{base_branch}...{branch_name}",
            )
            changes = []
            for line in result.stdout.strip().split("\n"):
                if not line or "\t" not in line:
                    continue
                parts = line.split("\t")
                if len(parts) >= 2:
                    changes.append({"status": parts[0], "file": parts[1]})
            return changes
        except WorktreeError:
            return []
