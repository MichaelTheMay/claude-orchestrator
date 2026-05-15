"""Workspace list sidebar widget."""
from __future__ import annotations

from textual.app import ComposeResult
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Label, ListItem, ListView, Static

from ..attention import HIGH_ATTENTION_THRESHOLD, compute_attention
from ..models import SessionStatus, Workspace


# Status-color → bullet color mapping for the leading attention bullet.
_STATUS_COLOR = {
    SessionStatus.IDLE: "dim white",
    SessionStatus.RUNNING: "green",
    SessionStatus.PAUSED: "yellow",
    SessionStatus.DONE: "cyan",
    SessionStatus.ERROR: "red",
    SessionStatus.AWAITING_INPUT: "bold magenta",
    SessionStatus.MERGE_CONFLICT: "bold red",
}


class WorkspaceSelected(Message):
    """Fired when a workspace is selected."""
    def __init__(self, name: str) -> None:
        super().__init__()
        self.name = name


class WorkspaceListItem(ListItem):
    """A single workspace entry in the list."""

    def __init__(self, workspace: Workspace, attention_score: int = 0) -> None:
        super().__init__()
        self.workspace = workspace
        self.attention_score = attention_score

    def compose(self) -> ComposeResult:
        ws = self.workspace
        status_styles = {
            SessionStatus.IDLE: "dim",
            SessionStatus.RUNNING: "bold green",
            SessionStatus.PAUSED: "yellow",
            SessionStatus.DONE: "bold cyan",
            SessionStatus.ERROR: "bold red",
            SessionStatus.AWAITING_INPUT: "bold magenta blink",
            SessionStatus.MERGE_CONFLICT: "bold red blink",
        }
        style = status_styles.get(ws.status, "")
        high = self.attention_score >= HIGH_ATTENTION_THRESHOLD
        awaiting = ws.status == SessionStatus.AWAITING_INPUT

        muted = getattr(ws, "muted", False)
        mute_prefix = "[dim]🔇[/] " if muted else ""

        conflict = ws.status == SessionStatus.MERGE_CONFLICT

        if awaiting and not muted:
            # Blocked on user — render maximally visible: blinking magenta
            # bell + ALL CAPS name + "[NEEDS YOU]" trailer.
            bullet = "[bold magenta blink]🔔[/] "
            name_render = f"[bold magenta]{ws.name.upper()}[/]"
            trailer = "  [bold magenta blink][NEEDS YOU][/]"
        elif conflict and not muted:
            bullet = "[bold red blink]⚠[/] "
            name_render = f"[bold red]{ws.name.upper()}[/]"
            trailer = "  [bold red blink][MERGE CONFLICT][/]"
        elif high and not muted:
            bullet_color = _STATUS_COLOR.get(ws.status, "white")
            bullet = f"[{bullet_color}]●[/] "
            name_render = f"[bold]{ws.name}[/]"
            trailer = ""
        else:
            bullet = "  "
            name_render = f"[dim]{ws.name}[/]" if muted else ws.name
            trailer = ""

        yield Static(
            f" {bullet}{mute_prefix}[{style}]{ws.short_status}[/] {name_render}  "
            f"[dim]{ws.branch}[/]  [dim]{ws.age}[/]{trailer}",
            markup=True,
        )


class WorkspaceListView(ListView):
    """ListView for workspaces."""

    def __init__(self, items: list[tuple[Workspace, int]]) -> None:
        super().__init__(id="ws-listview")
        self._items = items

    def compose(self) -> ComposeResult:
        for ws, score in self._items:
            yield WorkspaceListItem(ws, attention_score=score)


class WorkspaceList(Widget):
    """Sidebar listing all workspaces, sorted by attention score (desc)."""

    workspaces: reactive[dict[str, Workspace]] = reactive(dict, recompose=True)

    def compose(self) -> ComposeResult:
        yield Label(" WORKSPACES ", id="ws-header")
        if not self.workspaces:
            yield Static("  [dim]No workspaces yet.[/]\n  Press [bold]n[/] to create one.", markup=True)
            return

        # Compute attention scores and sort descending; stable order on ties
        # preserves insertion order so the sidebar doesn't jitter randomly.
        scored = [(ws, compute_attention(ws).score) for ws in self.workspaces.values()]
        scored.sort(key=lambda t: t[1], reverse=True)
        yield WorkspaceListView(scored)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        item = event.item
        if isinstance(item, WorkspaceListItem):
            self.post_message(WorkspaceSelected(item.workspace.name))

    def count_high_attention(self) -> int:
        return sum(
            1
            for ws in self.workspaces.values()
            if compute_attention(ws).score >= HIGH_ATTENTION_THRESHOLD
        )
