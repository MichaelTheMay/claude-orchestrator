"""Attention-scoring for workspaces.

The sidebar reorders by descending score so the user always sees what needs
their attention first. Score is a 0-100 integer; rows with score >= 70 are
visually emphasized.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from .models import SessionStatus, Workspace


HIGH_ATTENTION_THRESHOLD = 70


@dataclass(frozen=True)
class AttentionInfo:
    score: int
    unreviewed: bool
    reason: str  # short label, used in tooltips / debugging


def is_unreviewed(ws: Workspace) -> bool:
    """A workspace is 'unreviewed' if its status last changed AFTER you last viewed it.

    Newly-created workspaces (no view ever, no status change) are NOT unreviewed —
    they're just idle and waiting.
    """
    if ws.last_status_change is None:
        return False
    if ws.last_viewed_at is None:
        # Never viewed, but did transition status — counts as unreviewed.
        return True
    return ws.last_status_change > ws.last_viewed_at


def compute_attention(ws: Workspace, now: float | None = None) -> AttentionInfo:
    """Return an AttentionInfo for the given workspace.

    Scoring:
      100  ERROR (always — clear by removing or rerunning)
       80  DONE within last 5 min, unreviewed
       70  IDLE-after-RUNNING (had pid, now idle, no recent output: probably stalled)
       50  DONE older than 5 min, still unreviewed
       40  RUNNING > 10 min (the longer it runs, the more attention up to 60)
       20  RUNNING under 10 min
       15  PAUSED
        0  IDLE, fresh (default)
    """
    now = now if now is not None else time.time()
    status = ws.status

    if status == SessionStatus.ERROR:
        return AttentionInfo(100, is_unreviewed(ws), "error")

    if status == SessionStatus.DONE:
        if is_unreviewed(ws):
            change = ws.last_status_change or now
            age_min = (now - change) / 60.0
            if age_min < 5:
                return AttentionInfo(80, True, "done-recent")
            return AttentionInfo(50, True, "done-unreviewed")
        return AttentionInfo(5, False, "done-reviewed")

    if status == SessionStatus.RUNNING:
        # Stall detection: pid is set but no fresh status change in a while.
        # Heuristic — claude streams text constantly; if last_status_change is
        # very recent (transition to RUNNING) AND it's been long since, we can't
        # tell stall from "still working". Skip stall here; only mark stall when
        # status moves to IDLE after RUNNING (see below).
        start = ws.last_status_change or ws.created_at
        running_min = (now - start) / 60.0
        if running_min > 10:
            score = min(40 + int(running_min - 10), 60)
            return AttentionInfo(score, False, f"running-long-{int(running_min)}m")
        return AttentionInfo(20, False, "running")

    if status == SessionStatus.IDLE:
        # Stalled: IDLE but had a recent status change away from RUNNING.
        # The session.py path sets status to DONE/ERROR on subprocess exit, so
        # IDLE-after-RUNNING really means user-initiated stop (action_stop_session)
        # which also routes through _set_status to IDLE. Treat any IDLE that was
        # recently a RUNNING (via pid being non-None at status-change time) as
        # possibly stalled — but we don't have that breadcrumb. Conservative:
        # IDLE with a recent status_change is "user just stopped this", score 30.
        if ws.last_status_change is not None:
            since_min = (now - ws.last_status_change) / 60.0
            if since_min < 3:
                return AttentionInfo(70, is_unreviewed(ws), "idle-stalled")
        return AttentionInfo(0, False, "idle")

    if status == SessionStatus.PAUSED:
        return AttentionInfo(15, is_unreviewed(ws), "paused")

    return AttentionInfo(0, False, "unknown")
