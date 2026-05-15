from __future__ import annotations

from pathlib import Path

import pytest

from orchestrator.doctor import format_doctor_report, run_checks


def _which_factory(present: set[str]):
    return lambda name: f"/usr/bin/{name}" if name in present else None


def test_all_green(tmp_path):
    (tmp_path / ".git").mkdir()
    results = run_checks(
        tmp_path,
        which=_which_factory({"git", "claude", "wl-copy", "notify-send"}),
    )
    assert all(r.ok for r in results), [r for r in results if not r.ok]


def test_missing_claude(tmp_path):
    (tmp_path / ".git").mkdir()
    results = run_checks(tmp_path, which=_which_factory({"git", "wl-copy", "notify-send"}))
    by_name = {r.name: r for r in results}
    assert by_name["claude"].ok is False
    assert "Claude Code" in by_name["claude"].detail


def test_missing_clipboard_all_three(tmp_path):
    (tmp_path / ".git").mkdir()
    results = run_checks(tmp_path, which=_which_factory({"git", "claude", "notify-send"}))
    by_name = {r.name: r for r in results}
    assert by_name["clipboard"].ok is False


def test_clipboard_ok_with_xclip(tmp_path):
    (tmp_path / ".git").mkdir()
    results = run_checks(tmp_path, which=_which_factory({"git", "claude", "xclip", "notify-send"}))
    by_name = {r.name: r for r in results}
    assert by_name["clipboard"].ok is True
    assert by_name["clipboard"].detail == "xclip"


def test_not_a_git_repo(tmp_path):
    results = run_checks(tmp_path, which=_which_factory({"git", "claude", "wl-copy", "notify-send"}))
    by_name = {r.name: r for r in results}
    assert by_name["repo"].ok is False
    assert "not a git repo" in by_name["repo"].detail


def test_nonexistent_path():
    results = run_checks(
        Path("/nonexistent/path/that/does/not/exist"),
        which=_which_factory({"git"}),
    )
    by_name = {r.name: r for r in results}
    assert by_name["repo"].ok is False
    assert "does not exist" in by_name["repo"].detail


def test_format_report_all_pass(tmp_path):
    (tmp_path / ".git").mkdir()
    results = run_checks(
        tmp_path,
        which=_which_factory({"git", "claude", "wl-copy", "notify-send"}),
    )
    out = format_doctor_report(results)
    assert "OK" in out
    assert "FAIL" not in out
    assert "All checks passed" in out


def test_format_report_with_failures(tmp_path):
    (tmp_path / ".git").mkdir()
    results = run_checks(tmp_path, which=_which_factory({"git"}))
    out = format_doctor_report(results)
    assert "FAIL" in out
    assert "check(s) failed" in out
