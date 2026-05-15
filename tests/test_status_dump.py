from __future__ import annotations

from pathlib import Path

from orchestrator.models import SessionStatus, Workspace
import json

import pytest

from orchestrator.status_dump import (
    filter_rows_by_status,
    format_status_json,
    format_status_summary,
    format_status_table,
)


def _ws(name: str, branch: str, status: SessionStatus, muted: bool = False) -> Workspace:
    ws = Workspace(
        name=name,
        branch=branch,
        worktree_path=Path(f"/tmp/{name}"),
        repo_path=Path("/tmp/repo"),
    )
    ws.status = status
    ws.muted = muted
    return ws


def test_empty_returns_message():
    assert format_status_table([]) == "No workspaces.\n"


def test_renders_header_and_row():
    rows = [(_ws("auth", "feat/auth", SessionStatus.RUNNING), 42)]
    out = format_status_table(rows)
    assert "SCORE" in out and "STATUS" in out and "NAME" in out
    assert "running" in out
    assert "auth" in out
    assert "feat/auth" in out
    assert "42" in out


def test_muted_flag_appears():
    rows = [(_ws("a", "b", SessionStatus.IDLE, muted=True), 0)]
    out = format_status_table(rows)
    assert "muted" in out


def test_unmuted_no_flag():
    rows = [(_ws("a", "b", SessionStatus.IDLE, muted=False), 0)]
    out = format_status_table(rows)
    last_line = out.strip().splitlines()[-1]
    assert "muted" not in last_line


def test_preserves_caller_order():
    rows = [
        (_ws("z", "br-z", SessionStatus.IDLE), 10),
        (_ws("a", "br-a", SessionStatus.RUNNING), 99),
    ]
    out = format_status_table(rows).splitlines()
    body = out[2:]
    assert body[0].split()[2] == "z"
    assert body[1].split()[2] == "a"


def test_json_round_trip_basic():
    rows = [
        (_ws("auth", "feat/auth", SessionStatus.RUNNING), 7),
        (_ws("docs", "chore/docs", SessionStatus.IDLE, muted=True), 0),
    ]
    out = format_status_json(rows)
    data = json.loads(out)
    assert isinstance(data, list) and len(data) == 2
    assert data[0]["name"] == "auth"
    assert data[0]["status"] == "running"
    assert data[0]["score"] == 7
    assert data[1]["muted"] is True


def test_json_empty():
    assert json.loads(format_status_json([])) == []


def test_column_alignment_with_varied_widths():
    rows = [
        (_ws("short", "x", SessionStatus.IDLE), 1),
        (_ws("a-much-longer-name", "feature/long-branch", SessionStatus.RUNNING), 2),
    ]
    out = format_status_table(rows)
    body = [ln for ln in out.splitlines() if "short" in ln or "longer-name" in ln]
    assert len(body) == 2
    assert len(body[0]) == len(body[1])


def test_filter_single_status():
    rows = [
        (_ws("a", "br-a", SessionStatus.IDLE), 1),
        (_ws("b", "br-b", SessionStatus.RUNNING), 2),
        (_ws("c", "br-c", SessionStatus.AWAITING_INPUT), 3),
    ]
    out = filter_rows_by_status(rows, "running")
    assert [ws.name for ws, _ in out] == ["b"]


def test_filter_multiple_statuses_comma():
    rows = [
        (_ws("a", "br-a", SessionStatus.IDLE), 1),
        (_ws("b", "br-b", SessionStatus.RUNNING), 2),
        (_ws("c", "br-c", SessionStatus.AWAITING_INPUT), 3),
    ]
    out = filter_rows_by_status(rows, "running,awaiting_input")
    assert {ws.name for ws, _ in out} == {"b", "c"}


def test_filter_unknown_status_raises():
    rows = [(_ws("a", "br-a", SessionStatus.IDLE), 0)]
    with pytest.raises(ValueError, match="unknown status"):
        filter_rows_by_status(rows, "banana")


def test_filter_case_insensitive():
    rows = [(_ws("a", "br-a", SessionStatus.RUNNING), 0)]
    assert len(filter_rows_by_status(rows, "RUNNING")) == 1


def test_summary_empty():
    assert format_status_summary([]) == "0 workspaces"


def test_summary_counts_and_muted():
    rows = [
        (_ws("a", "br-a", SessionStatus.IDLE, muted=True), 0),
        (_ws("b", "br-b", SessionStatus.IDLE), 0),
        (_ws("c", "br-c", SessionStatus.RUNNING), 0),
    ]
    out = format_status_summary(rows)
    assert "2 idle" in out
    assert "1 running" in out
    assert "(1 muted)" in out


def test_table_with_sizes_adds_column():
    rows = [(_ws("a", "br-a", SessionStatus.IDLE), 1)]
    out = format_status_table(rows, sizes={"a": 2048})
    assert "SIZE" in out
    assert "2.0 KB" in out


def test_json_with_sizes_adds_field():
    rows = [(_ws("a", "br-a", SessionStatus.IDLE), 1)]
    out = format_status_json(rows, sizes={"a": 4096})
    data = json.loads(out)
    assert data[0]["size_bytes"] == 4096


def test_table_without_sizes_no_size_column():
    rows = [(_ws("a", "br-a", SessionStatus.IDLE), 1)]
    out = format_status_table(rows)
    assert "SIZE" not in out


def test_table_renders_tags_as_flags():
    rows = [(_ws("a", "br-a", SessionStatus.IDLE), 1)]
    out = format_status_table(rows, tags={"a": ["alpha", "beta"]})
    assert "#alpha,#beta" in out


def test_json_includes_tags():
    rows = [(_ws("a", "br-a", SessionStatus.IDLE), 1)]
    out = format_status_json(rows, tags={"a": ["x", "y"]})
    data = json.loads(out)
    assert data[0]["tags"] == ["x", "y"]


def test_table_tags_and_muted_both_show():
    rows = [(_ws("a", "br-a", SessionStatus.IDLE, muted=True), 1)]
    out = format_status_table(rows, tags={"a": ["urgent"]})
    last = out.strip().splitlines()[-1]
    assert "muted" in last
    assert "#urgent" in last
