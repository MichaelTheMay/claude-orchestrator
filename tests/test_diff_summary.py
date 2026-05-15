from __future__ import annotations

from pathlib import Path

from orchestrator.diff_summary import (
    DiffSummary,
    _parse_shortstat,
    compute_diff_summary,
    format_diff_summary_table,
)


def test_parse_full_line():
    out = _parse_shortstat("n", "b", " 3 files changed, 42 insertions(+), 12 deletions(-)\n")
    assert out.files_changed == 3
    assert out.insertions == 42
    assert out.deletions == 12


def test_parse_only_insertions():
    out = _parse_shortstat("n", "b", " 1 file changed, 5 insertions(+)\n")
    assert out.files_changed == 1
    assert out.insertions == 5
    assert out.deletions == 0


def test_parse_only_deletions():
    out = _parse_shortstat("n", "b", " 2 files changed, 8 deletions(-)\n")
    assert out.files_changed == 2
    assert out.insertions == 0
    assert out.deletions == 8


def test_parse_empty_string():
    out = _parse_shortstat("n", "b", "")
    assert out.files_changed == 0 and out.insertions == 0 and out.deletions == 0


def test_missing_worktree_returns_error():
    s = compute_diff_summary("n", "b", Path("/nope/does/not/exist"))
    assert s.error is not None
    assert "missing" in s.error


def test_format_table_basic():
    rows = [
        DiffSummary("a", "br-a", 3, 50, 10),
        DiffSummary("b", "br-b", 0, 0, 0, error="no base"),
    ]
    out = format_diff_summary_table(rows)
    assert "FILES" in out
    assert "50" in out
    assert "no base" in out


def test_format_table_empty():
    assert "No workspaces" in format_diff_summary_table([])
