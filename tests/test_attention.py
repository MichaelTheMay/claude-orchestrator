"""Attention scoring correctness."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from orchestrator.attention import (
    HIGH_ATTENTION_THRESHOLD,
    compute_attention,
    is_unreviewed,
)
from orchestrator.models import SessionStatus, Workspace


def make_ws(**kwargs) -> Workspace:
    base = dict(
        name="t",
        branch="t",
        worktree_path=Path("/tmp/x"),
        repo_path=Path("/tmp/r"),
    )
    base.update(kwargs)
    return Workspace(**base)


def test_error_always_max_score():
    ws = make_ws(status=SessionStatus.ERROR)
    assert compute_attention(ws).score == 100


def test_done_recent_unreviewed_is_80():
    now = time.time()
    ws = make_ws(
        status=SessionStatus.DONE,
        last_status_change=now - 60,  # 1 min ago
        last_viewed_at=now - 300,  # viewed before status changed
    )
    info = compute_attention(ws, now=now)
    assert info.score == 80
    assert info.unreviewed


def test_done_older_unreviewed_is_50():
    now = time.time()
    ws = make_ws(
        status=SessionStatus.DONE,
        last_status_change=now - 600,  # 10 min ago
        last_viewed_at=now - 1200,
    )
    assert compute_attention(ws, now=now).score == 50


def test_done_reviewed_is_low():
    now = time.time()
    ws = make_ws(
        status=SessionStatus.DONE,
        last_status_change=now - 600,
        last_viewed_at=now - 60,  # viewed after status changed
    )
    info = compute_attention(ws, now=now)
    assert info.score == 5
    assert not info.unreviewed


def test_running_short_is_20():
    now = time.time()
    ws = make_ws(status=SessionStatus.RUNNING, last_status_change=now - 60)
    assert compute_attention(ws, now=now).score == 20


def test_running_long_scales_up():
    now = time.time()
    ws = make_ws(status=SessionStatus.RUNNING, last_status_change=now - 30 * 60)
    score = compute_attention(ws, now=now).score
    assert 40 <= score <= 60


def test_idle_default_is_high_attention():
    """IDLE = needs user input by default. User must Mute to silence."""
    ws = make_ws(status=SessionStatus.IDLE)
    info = compute_attention(ws)
    assert info.score == 90
    assert info.unreviewed


def test_idle_muted_is_zero():
    ws = make_ws(status=SessionStatus.IDLE, muted=True)
    assert compute_attention(ws).score == 0


def test_awaiting_input_is_max():
    ws = make_ws(status=SessionStatus.AWAITING_INPUT)
    assert compute_attention(ws).score == 100


def test_muted_overrides_everything():
    """Muted workspaces never nag, even if they'd otherwise score 100."""
    ws = make_ws(status=SessionStatus.ERROR, muted=True)
    assert compute_attention(ws).score == 0


def test_high_threshold_constant():
    assert HIGH_ATTENTION_THRESHOLD == 70


def test_is_unreviewed_never_viewed_no_change():
    ws = make_ws(status=SessionStatus.IDLE)
    assert not is_unreviewed(ws)


def test_is_unreviewed_never_viewed_with_change():
    now = time.time()
    ws = make_ws(status=SessionStatus.DONE, last_status_change=now - 60)
    assert is_unreviewed(ws)
