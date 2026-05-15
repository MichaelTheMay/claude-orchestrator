"""Bulk operations across workspaces — pure selection helpers."""
from __future__ import annotations

from typing import Iterable

from .models import SessionStatus, Workspace


def select_idle_unmuted(workspaces: Iterable[Workspace]) -> list[str]:
    """Names of workspaces that are IDLE and not yet muted.

    Used by 'mute all idle' to figure out which workspaces to toggle.
    Order matches iteration order of the input.
    """
    return [
        ws.name
        for ws in workspaces
        if ws.status == SessionStatus.IDLE and not ws.muted
    ]


def select_muted(workspaces: Iterable[Workspace]) -> list[str]:
    """Names of workspaces currently muted."""
    return [ws.name for ws in workspaces if ws.muted]
