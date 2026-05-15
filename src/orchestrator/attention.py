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

    Default stance: ANY workspace that can't make progress without the user is
    high-attention. The user explicitly Mutes a workspace to silence it.

    Scoring:
      0    Muted (user opted out — silent)
      100  AWAITING_INPUT (claude literally blocked on user)
      100  ERROR (something failed)
      90   IDLE (needs a prompt OR user decision after stop) — default nag
      80   DONE within last 5 min, unreviewed
      50   DONE older, still unreviewed
      40+  RUNNING > 10 min (long-runner, scales up to 60)
      20   RUNNING under 10 min
      15   PAUSED
       5   DONE, reviewed
    """
    now = now if now is not None else time.time()
    status = ws.status

    if getattr(ws, "muted", False):
        return AttentionInfo(0, False, "muted")

    if status == SessionStatus.AWAITING_INPUT:
        return AttentionInfo(100, True, "awaiting-input")

    if status == SessionStatus.MERGE_CONFLICT:
        return AttentionInfo(100, True, "merge-conflict")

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
        start = ws.last_status_change or ws.created_at
        running_min = (now - start) / 60.0
        if running_min > 10:
            score = min(40 + int(running_min - 10), 60)
            return AttentionInfo(score, False, f"running-long-{int(running_min)}m")
        return AttentionInfo(20, False, "running")

    if status == SessionStatus.IDLE:
        # IDLE = needs user input by default (unless muted, handled above).
        # The user gave us a workspace; we want to do something with it. The
        # ball is in their court — set a prompt, run, or mute.
        return AttentionInfo(90, True, "idle-needs-input")

    if status == SessionStatus.PAUSED:
        return AttentionInfo(15, is_unreviewed(ws), "paused")

    return AttentionInfo(0, False, "unknown")
