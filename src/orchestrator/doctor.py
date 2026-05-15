"""`conductor --doctor`: report on environment dependencies.

Returns a list of check results so it's testable, and a separate function
renders them as a plain-text report for the CLI.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str


def _check_binary(name: str, hint: str, which: Callable[[str], str | None]) -> CheckResult:
    path = which(name)
    if path:
        return CheckResult(name, True, path)
    return CheckResult(name, False, f"not found — {hint}")


def _check_clipboard(which: Callable[[str], str | None]) -> CheckResult:
    for binary in ("wl-copy", "xclip", "xsel"):
        if which(binary):
            return CheckResult("clipboard", True, binary)
    return CheckResult(
        "clipboard",
        False,
        "no clipboard tool — install wl-clipboard (Wayland) or xclip (X11)",
    )


def _check_repo(repo_path: Path) -> CheckResult:
    if not repo_path.exists():
        return CheckResult("repo", False, f"path does not exist: {repo_path}")
    if not (repo_path / ".git").exists():
        return CheckResult("repo", False, f"not a git repo: {repo_path}")
    return CheckResult("repo", True, str(repo_path))


def _check_conductor_dir(repo_path: Path) -> CheckResult:
    cdir = repo_path / ".conductor"
    if cdir.exists():
        return CheckResult(".conductor", True, str(cdir))
    return CheckResult(".conductor", True, "(will be created on first workspace)")


def run_checks(
    repo_path: Path,
    which: Callable[[str], str | None] | None = None,
) -> list[CheckResult]:
    w = which or shutil.which
    return [
        _check_repo(repo_path),
        _check_binary("git", "install git", w),
        _check_binary("claude", "install Claude Code CLI", w),
        _check_clipboard(w),
        _check_binary("notify-send", "install libnotify-bin for desktop alerts", w),
        _check_conductor_dir(repo_path),
    ]


def format_doctor_report(results: list[CheckResult]) -> str:
    lines = []
    for r in results:
        mark = "OK  " if r.ok else "FAIL"
        lines.append(f"  [{mark}] {r.name:<14} {r.detail}")
    failures = sum(1 for r in results if not r.ok)
    if failures == 0:
        footer = "\nAll checks passed.\n"
    else:
        footer = f"\n{failures} check(s) failed.\n"
    return "\n".join(lines) + footer
