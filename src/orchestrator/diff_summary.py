"""Per-workspace `git diff --stat` summary (read-only)."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class DiffSummary:
    name: str
    branch: str
    files_changed: int
    insertions: int
    deletions: int
    error: str | None = None


_BASE_FALLBACKS = ("main", "master")


def _resolve_base(worktree: Path, configured: str | None) -> str | None:
    candidates: list[str] = []
    if configured:
        candidates.append(configured)
    candidates.extend(_BASE_FALLBACKS)
    for ref in candidates:
        try:
            r = subprocess.run(
                ["git", "rev-parse", "--verify", ref],
                cwd=worktree,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0:
            return ref
    return None


def compute_diff_summary(
    name: str,
    branch: str,
    worktree: Path,
    base_branch: str | None = None,
) -> DiffSummary:
    if not worktree.exists():
        return DiffSummary(name, branch, 0, 0, 0, error=f"worktree missing: {worktree}")
    base = _resolve_base(worktree, base_branch)
    if base is None:
        return DiffSummary(name, branch, 0, 0, 0, error="no base branch (main/master) found")
    try:
        r = subprocess.run(
            ["git", "diff", "--shortstat", f"{base}...HEAD"],
            cwd=worktree,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as e:
        return DiffSummary(name, branch, 0, 0, 0, error=str(e))
    if r.returncode != 0:
        return DiffSummary(name, branch, 0, 0, 0, error=r.stderr.strip() or "git diff failed")
    return _parse_shortstat(name, branch, r.stdout)


def _parse_shortstat(name: str, branch: str, text: str) -> DiffSummary:
    """Parse a `git diff --shortstat` line like:
    ' 3 files changed, 42 insertions(+), 12 deletions(-)'
    """
    files = ins = dels = 0
    for token in text.split(","):
        t = token.strip()
        n = "".join(c for c in t.split(" ", 1)[0] if c.isdigit())
        if not n:
            continue
        val = int(n)
        if "file" in t:
            files = val
        elif "insertion" in t:
            ins = val
        elif "deletion" in t:
            dels = val
    return DiffSummary(name, branch, files, ins, dels)


def format_diff_summary_table(summaries: list[DiffSummary]) -> str:
    if not summaries:
        return "No workspaces.\n"
    name_w = max(len(s.name) for s in summaries)
    name_w = max(name_w, len("NAME"))
    header = f"{'NAME':<{name_w}}  {'FILES':>5}  {'+':>6}  {'-':>6}  NOTE"
    lines = [header, "-" * len(header)]
    for s in summaries:
        note = s.error or ""
        lines.append(
            f"{s.name:<{name_w}}  {s.files_changed:>5}  {s.insertions:>6}  {s.deletions:>6}  {note}"
        )
    return "\n".join(lines) + "\n"
