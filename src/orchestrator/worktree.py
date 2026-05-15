"""Git worktree management."""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .config import RepoConfig


class WorktreeError(Exception):
    pass


@dataclass
class MergeResult:
    """Outcome of a merge attempt.

    `success` is True iff the merge completed and a merge commit exists.
    `conflicts` lists relative paths of conflicted files (empty on success).
    `aborted` is True iff the main repo was rolled back to base before the
    merge attempt (e.g., pre-flight failed).
    `message` is a human-readable summary suitable for a toast.
    """

    success: bool
    conflicts: list[str] = field(default_factory=list)
    aborted: bool = False
    message: str = ""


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

    @property
    def _cache_root(self) -> Path:
        return self.repo_path / ".conductor" / "cache"

    def warm_cache(self, cache_paths: list[str] | None = None) -> list[str]:
        """Populate the shared dep cache from the main repo.

        For each entry in cache_paths that exists in the main repo and is not
        already in .conductor/cache/, copy it into the cache. Missing source
        paths are skipped silently. Returns the list of cache entries warmed
        this call (newly populated).
        """
        if cache_paths is None:
            cache_paths = list(self.config.cache_paths)
        if not cache_paths:
            return []
        self._cache_root.mkdir(parents=True, exist_ok=True)
        warmed: list[str] = []
        for rel in cache_paths:
            rel = rel.strip("/")
            if not rel:
                continue
            src = self.repo_path / rel
            dst = self._cache_root / rel
            if not src.exists():
                continue
            if dst.exists():
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                if src.is_dir():
                    shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=False)
                else:
                    shutil.copy2(src, dst, follow_symlinks=False)
            except (OSError, shutil.Error):
                continue
            warmed.append(rel)
        return warmed

    def rebuild_cache(self, cache_paths: list[str] | None = None) -> list[str]:
        """Wipe .conductor/cache/ and re-warm from the main repo."""
        if self._cache_root.exists():
            shutil.rmtree(self._cache_root, ignore_errors=True)
        return self.warm_cache(cache_paths)

    def _link_cached_paths(self, worktree_path: Path, cache_paths: list[str]) -> None:
        """Symlink each cached path from .conductor/cache/<rel> into the worktree.

        Skips paths whose source isn't cached or whose target already exists.
        """
        for rel in cache_paths:
            rel = rel.strip("/")
            if not rel:
                continue
            src = self._cache_root / rel
            if not src.exists():
                continue
            target = worktree_path / rel
            if target.exists() or target.is_symlink():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.symlink(src, target, target_is_directory=src.is_dir())
            except OSError:
                continue

    def create(
        self,
        branch_name: str,
        base_branch: str | None = None,
        cache_paths: list[str] | None = None,
    ) -> Path:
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

        # Symlink dep cache (opt-in via config.cache_paths)
        effective_cache = cache_paths if cache_paths is not None else list(self.config.cache_paths)
        if effective_cache:
            # Lazy-warm so the first worktree creation populates the cache
            self.warm_cache(effective_cache)
            self._link_cached_paths(worktree_path, effective_cache)

        return worktree_path

    async def create_async(
        self,
        branch_name: str,
        base_branch: str | None = None,
        cache_paths: list[str] | None = None,
    ) -> Path:
        """Async wrapper for create."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None, self.create, branch_name, base_branch, cache_paths
        )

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

    def has_changes(self, branch_name: str) -> bool:
        """Return True if the worktree has uncommitted changes."""
        worktree_path = self.worktree_base / branch_name
        result = subprocess.run(
            ["git", "diff", "--quiet", "HEAD"],
            cwd=worktree_path,
            capture_output=True,
        )
        # exit 0 = no changes; exit 1 = changes; other = error (treat as no)
        if result.returncode == 1:
            return True
        if result.returncode == 0:
            # Also detect untracked files
            untracked = subprocess.run(
                ["git", "ls-files", "--others", "--exclude-standard"],
                cwd=worktree_path,
                capture_output=True,
                text=True,
            )
            return bool(untracked.stdout.strip())
        return False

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

    # ── Merge helpers ─────────────────────────────────────────────────

    def _is_working_tree_clean(self, cwd: Path | None = None) -> bool:
        """True iff `git status --porcelain` is empty in the given checkout."""
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=cwd or self.repo_path,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            return False
        return not result.stdout.strip()

    def _list_unmerged_files(self) -> list[str]:
        """Files with merge conflict markers, per the main repo's index."""
        result = subprocess.run(
            ["git", "diff", "--name-only", "--diff-filter=U"],
            cwd=self.repo_path,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            return []
        return [line for line in result.stdout.splitlines() if line.strip()]

    def _files_with_conflict_markers(self) -> list[str]:
        """Scan the currently-unmerged file set for literal <<<<<<< markers.

        `git add` would happily clear the U flag even on a file that still
        contains markers, so we sanity-check the actual file contents.
        """
        found: list[str] = []
        for rel in self._list_unmerged_files():
            path = self.repo_path / rel
            try:
                text = path.read_text(errors="ignore")
            except OSError:
                continue
            if "<<<<<<<" in text or ">>>>>>>" in text or "=======" in text:
                # The triple "=======" appears in many resolved files, but
                # combined with the other two markers it's a strong signal.
                if "<<<<<<<" in text and ">>>>>>>" in text:
                    found.append(rel)
        return found

    def is_merge_in_progress(self) -> bool:
        """True iff the main repo has a MERGE_HEAD (merge currently in flight)."""
        return (self.repo_path / ".git" / "MERGE_HEAD").exists()

    def list_conflicts(self) -> list[str]:
        """Public accessor for the conflicted-file list."""
        return self._list_unmerged_files()

    def merge_to_base(
        self, branch_name: str, base_branch: str | None = None
    ) -> MergeResult:
        """Merge a worktree branch back into the base branch.

        Pre-flight:
        - Main repo must be clean (otherwise `git checkout` would clobber
          uncommitted edits or fail noisily).
        - Worktree must be clean (otherwise uncommitted progress in the
          agent's worktree gets silently left behind in the merge).

        On conflict, leaves the main repo in the half-merged state so the
        UI can drive resolution (or `abort_merge()` to roll back).
        """
        if base_branch is None:
            base_branch = self.config.default_branch or self.get_default_branch()
        worktree_path = self.worktree_base / branch_name

        # Already mid-merge? Don't stack another one on top.
        if self.is_merge_in_progress():
            return MergeResult(
                success=False,
                aborted=True,
                message=(
                    "A merge is already in progress in the main repo. "
                    "Resolve or abort it before starting another."
                ),
            )

        # Pre-flight: main repo clean.
        if not self._is_working_tree_clean(self.repo_path):
            return MergeResult(
                success=False,
                aborted=True,
                message=(
                    "Main repo has uncommitted changes. Commit or stash them "
                    "before merging a worktree."
                ),
            )

        # Pre-flight: worktree clean (committed checkpoints only get merged).
        if worktree_path.exists() and not self._is_working_tree_clean(worktree_path):
            return MergeResult(
                success=False,
                aborted=True,
                message=(
                    f"Worktree '{branch_name}' has uncommitted changes. "
                    "Create a checkpoint (press c) or commit them before merging."
                ),
            )

        # Switch main repo to base branch.
        try:
            self._git("checkout", base_branch)
        except WorktreeError as e:
            return MergeResult(
                success=False,
                aborted=True,
                message=f"Could not checkout {base_branch}: {e}",
            )

        # Run the merge. Use --no-ff so the merge is always a discrete commit.
        merge_proc = subprocess.run(
            ["git", "merge", "--no-ff", branch_name, "-m", f"Merge {branch_name}"],
            cwd=self.repo_path,
            capture_output=True,
            text=True,
        )
        if merge_proc.returncode == 0:
            return MergeResult(
                success=True,
                message=merge_proc.stdout.strip() or f"Merged {branch_name} into {base_branch}",
            )

        # Non-zero exit. Distinguish conflict from other failure.
        conflicts = self._list_unmerged_files()
        if conflicts:
            return MergeResult(
                success=False,
                conflicts=conflicts,
                message=(
                    f"Merge produced conflicts in {len(conflicts)} file(s). "
                    "Resolve them, then complete the merge — or abort."
                ),
            )

        # Some other merge failure — roll back so we don't leave the repo
        # in a confusing partial state.
        try:
            subprocess.run(
                ["git", "merge", "--abort"],
                cwd=self.repo_path,
                capture_output=True,
                text=True,
            )
        except Exception:
            pass
        return MergeResult(
            success=False,
            aborted=True,
            message=f"Merge failed: {merge_proc.stderr.strip() or 'unknown error'}",
        )

    def abort_merge(self) -> MergeResult:
        """Run `git merge --abort` on the main repo, returning to base state."""
        if not self.is_merge_in_progress():
            return MergeResult(success=False, message="No merge in progress.")
        result = subprocess.run(
            ["git", "merge", "--abort"],
            cwd=self.repo_path,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            return MergeResult(
                success=False,
                message=f"merge --abort failed: {result.stderr.strip()}",
            )
        return MergeResult(success=True, aborted=True, message="Merge aborted.")

    def complete_merge(self, branch_name: str) -> MergeResult:
        """Finalize a merge after the user has resolved all conflicts.

        Requires: no remaining unmerged files. Stages everything and commits.
        """
        if not self.is_merge_in_progress():
            return MergeResult(success=False, message="No merge in progress.")
        # First, refuse if any file still contains literal conflict markers —
        # otherwise `git add` would happily stage them as "resolved" and the
        # commit would silently land code with <<<<<< in it.
        marker_files = self._files_with_conflict_markers()
        if marker_files:
            return MergeResult(
                success=False,
                conflicts=marker_files,
                message=(
                    f"{len(marker_files)} file(s) still have conflict markers. "
                    "Resolve them before completing the merge."
                ),
            )
        # Stage everything — `git add` on a resolved file clears its
        # unmerged (stage-2/3) entries from the index.
        try:
            self._git("add", "-A")
        except WorktreeError as e:
            return MergeResult(success=False, message=f"git add failed: {e}")
        remaining = self._list_unmerged_files()
        if remaining:
            return MergeResult(
                success=False,
                conflicts=remaining,
                message=(
                    f"{len(remaining)} file(s) still have conflict markers. "
                    "Resolve them before completing the merge."
                ),
            )
        try:
            result = self._git(
                "commit", "--no-edit",
                "-m", f"Merge {branch_name}",
            )
            return MergeResult(
                success=True,
                message=result.stdout.strip() or f"Merge of {branch_name} completed.",
            )
        except WorktreeError as e:
            return MergeResult(success=False, message=f"Commit failed: {e}")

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
