"""GitHub stats via the `gh` CLI, with a `git remote` fallback for non-GitHub
or unauthenticated repos. Always renders SOMETHING useful — never a raw error."""
from __future__ import annotations

import asyncio
import json
import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass
class GitHubStats:
    name: str = ""
    description: str = ""
    stars: int = 0
    forks: int = 0
    open_issues: int = 0
    open_prs: int = 0
    default_branch: str = ""
    url: str = ""
    available: bool = False
    fallback_remote: str = ""  # `git remote get-url origin` when gh is unavailable
    fallback_branch: str = ""
    error: str = ""

    def render(self) -> str:
        if self.available:
            line1 = f"  [bold]{self.name}[/]  [dim]{self.description or ''}[/]"
            line2 = (
                f"  [yellow]★ {self.stars:,}[/]   "
                f"[blue]⑂ {self.forks:,}[/]   "
                f"[red]issues {self.open_issues:,}[/]   "
                f"[magenta]PRs {self.open_prs:,}[/]"
            )
            line3 = f"  [dim]default: {self.default_branch}  {self.url}[/]"
            return f"{line1}\n{line2}\n{line3}"

        # Fallback rendering — always show *something* useful.
        if self.fallback_remote:
            return (
                f"  [bold]git[/]  [dim]{self.fallback_remote}[/]\n"
                f"  [dim]default branch: {self.fallback_branch or 'unknown'}  "
                f"({self.error or 'gh stats unavailable'})[/]"
            )
        return f"  [dim]Local repo (no remote configured)[/]"


async def fetch_stats(repo_path: Path) -> GitHubStats:
    """Return GitHub stats for the repo at `repo_path`, with git-remote fallback."""
    remote = await _git_remote_url(repo_path)
    branch = await _git_default_branch(repo_path)

    if not shutil.which("gh"):
        return GitHubStats(
            error="gh CLI not installed",
            fallback_remote=remote,
            fallback_branch=branch,
        )

    try:
        proc = await asyncio.create_subprocess_exec(
            "gh",
            "repo",
            "view",
            "--json",
            "name,description,stargazerCount,forkCount,issues,pullRequests,defaultBranchRef,url",
            cwd=str(repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=10)
        if proc.returncode != 0:
            err = stderr.decode("utf-8", errors="replace").strip().splitlines()
            return GitHubStats(
                error=(err[0] if err else "gh failed")[:80],
                fallback_remote=remote,
                fallback_branch=branch,
            )
        data = json.loads(stdout.decode("utf-8", errors="replace"))
    except (asyncio.TimeoutError, json.JSONDecodeError, OSError) as exc:
        return GitHubStats(
            error=str(exc)[:80],
            fallback_remote=remote,
            fallback_branch=branch,
        )

    return GitHubStats(
        name=data.get("name", ""),
        description=data.get("description") or "",
        stars=int(data.get("stargazerCount") or 0),
        forks=int(data.get("forkCount") or 0),
        open_issues=_count_open(data.get("issues")),
        open_prs=_count_open(data.get("pullRequests")),
        default_branch=(data.get("defaultBranchRef") or {}).get("name", ""),
        url=data.get("url", ""),
        available=True,
        fallback_remote=remote,
        fallback_branch=branch,
    )


async def _git_remote_url(repo_path: Path) -> str:
    try:
        proc = await asyncio.create_subprocess_exec(
            "git", "remote", "get-url", "origin",
            cwd=str(repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=3)
        if proc.returncode == 0:
            return out.decode("utf-8", errors="replace").strip()
    except (asyncio.TimeoutError, OSError):
        pass
    return ""


async def _git_default_branch(repo_path: Path) -> str:
    try:
        proc = await asyncio.create_subprocess_exec(
            "git", "symbolic-ref", "--short", "HEAD",
            cwd=str(repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=3)
        if proc.returncode == 0:
            return out.decode("utf-8", errors="replace").strip()
    except (asyncio.TimeoutError, OSError):
        pass
    return ""


def _count_open(field) -> int:
    """`gh` returns either `{"totalCount": N}` or `[...]` depending on which sub-field."""
    if isinstance(field, dict):
        return int(field.get("totalCount", 0) or 0)
    if isinstance(field, list):
        return len(field)
    return 0
