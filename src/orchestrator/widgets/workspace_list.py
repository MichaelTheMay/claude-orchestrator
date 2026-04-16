"""Workspace list sidebar widget."""
from __future__ import annotations

from textual.app import ComposeResult
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Label, ListItem, ListView, Static

from ..models import SessionStatus, Workspace


class WorkspaceSelected(Message):
    """Fired when a workspace is selected."""
    def __init__(self, name: str) -> None:
        super().__init__()
        self.name = name


class WorkspaceListItem(ListItem):
    """A single workspace entry in the list."""

    def __init__(self, workspace: Workspace) -> None:
        super().__init__()
        self.workspace = workspace

    def compose(self) -> ComposeResult:
        ws = self.workspace
        status_styles = {
            SessionStatus.IDLE: "dim",
            SessionStatus.RUNNING: "bold green",
            SessionStatus.PAUSED: "yellow",
            SessionStatus.DONE: "bold cyan",
            SessionStatus.ERROR: "bold red",
        }
        style = status_styles.get(ws.status, "")
        yield Static(
            f" [{style}]{ws.short_status}[/] {ws.name}  [dim]{ws.branch}[/]  [dim]{ws.age}[/]",
            markup=True,
        )


class WorkspaceList(Widget):
    """Sidebar listing all workspaces."""

    workspaces: reactive[dict[str, Workspace]] = reactive(dict, recompose=True)

    def compose(self) -> ComposeResult:
        yield Label(" WORKSPACES ", id="ws-header")
        if not self.workspaces:
            yield Static("  [dim]No workspaces yet.[/]\n  Press [bold]n[/] to create one.", markup=True)
        else:
            lv = ListView(id="ws-listview")
            for ws in self.workspaces.values():
                lv.mount(WorkspaceListItem(ws))
            yield lv

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        item = event.item
        if isinstance(item, WorkspaceListItem):
            self.post_message(WorkspaceSelected(item.workspace.name))
