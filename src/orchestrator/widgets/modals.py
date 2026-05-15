"""Modal screens: project picker (DirectoryTree) and new-session config popup."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, DirectoryTree, Input, Label, ListItem, ListView, Static, Switch


def filter_workspaces(
    items: list[tuple[str, str]], query: str
) -> list[tuple[str, str]]:
    """Return (name, branch) tuples matching query — substring, case-insensitive.

    Empty query returns all items unchanged. Order is preserved so callers
    can pass an attention-sorted list and keep that ordering.
    """
    if not query:
        return list(items)
    q = query.lower()
    return [item for item in items if q in item[0].lower() or q in item[1].lower()]


# ── Project picker ────────────────────────────────────────────────────────


class ProjectPickerModal(ModalScreen[Path | None]):
    """File browser to pick a git repository directory."""

    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("enter", "select", "Select"),
    ]

    DEFAULT_CSS = """
    ProjectPickerModal { align: center middle; }
    #picker-modal {
        width: 80;
        height: 30;
        border: tall $primary;
        background: $surface;
        padding: 1 2;
    }
    #picker-title { text-style: bold; margin-bottom: 1; }
    #picker-tree { height: 1fr; border: tall $primary-background; }
    #picker-current { color: $text-muted; margin-top: 1; }
    #picker-buttons { height: 3; align: right middle; margin-top: 1; }
    #picker-buttons Button { margin-left: 1; }
    """

    def __init__(self, start: Path | None = None) -> None:
        super().__init__()
        self._start = (start or Path.home()).resolve()
        self._selected: Path | None = None

    def compose(self) -> ComposeResult:
        with Vertical(id="picker-modal"):
            yield Label("Select a git project", id="picker-title")
            yield DirectoryTree(str(self._start), id="picker-tree")
            yield Static(f"[dim]Current: {self._start}[/]", markup=True, id="picker-current")
            with Horizontal(id="picker-buttons"):
                yield Button("Cancel", id="picker-cancel", variant="default")
                yield Button("Open", id="picker-open", variant="primary")

    @on(DirectoryTree.DirectorySelected)
    def _on_dir_selected(self, event: DirectoryTree.DirectorySelected) -> None:
        self._selected = Path(str(event.path))
        try:
            self.query_one("#picker-current", Static).update(
                f"[dim]Current: {self._selected}[/]"
            )
        except Exception:
            pass

    @on(Button.Pressed, "#picker-open")
    def action_select(self) -> None:
        self.dismiss(self._selected or self._start)

    @on(Button.Pressed, "#picker-cancel")
    def action_cancel(self) -> None:
        self.dismiss(None)


# ── New-session config popup ──────────────────────────────────────────────


@dataclass
class NewSessionConfig:
    name: str
    base_branch: str
    prompt: str
    interactive: bool
    auto_checkpoint: bool


class NewSessionModal(ModalScreen[NewSessionConfig | None]):
    """Multi-field form for spawning a parallel session with custom settings."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    DEFAULT_CSS = """
    NewSessionModal { align: center middle; }
    #new-session-modal {
        width: 72;
        height: auto;
        border: tall $primary;
        background: $surface;
        padding: 1 2;
    }
    #new-session-title { text-style: bold; margin-bottom: 1; }
    .field-label { color: $text-muted; }
    .field-row { height: 3; margin-bottom: 1; }
    Input { width: 1fr; }
    #new-session-prompt { height: 5; }
    #new-session-buttons { height: 3; align: right middle; margin-top: 1; }
    #new-session-buttons Button { margin-left: 1; }
    .switch-row Switch { margin-left: 1; }
    .switch-row { height: 3; }
    """

    def __init__(self, default_base: str = "main") -> None:
        super().__init__()
        self._default_base = default_base

    def compose(self) -> ComposeResult:
        with Vertical(id="new-session-modal"):
            yield Label("New parallel session", id="new-session-title")

            yield Static("Workspace name", classes="field-label")
            yield Input(placeholder="feat/new-thing", id="ns-name")

            yield Static("Base branch", classes="field-label")
            yield Input(value=self._default_base, id="ns-base")

            yield Static("Initial prompt (optional)", classes="field-label")
            yield Input(placeholder="What should claude do first?", id="ns-prompt")

            with Horizontal(classes="switch-row"):
                yield Static("Interactive (embedded PTY)", classes="field-label")
                yield Switch(value=True, id="ns-interactive")

            with Horizontal(classes="switch-row"):
                yield Static("Auto-checkpoint", classes="field-label")
                yield Switch(value=True, id="ns-autocp")

            with Horizontal(id="new-session-buttons"):
                yield Button("Cancel", id="ns-cancel", variant="default")
                yield Button("Create", id="ns-create", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#ns-name", Input).focus()

    @on(Button.Pressed, "#ns-create")
    @on(Input.Submitted, "#ns-name")
    def _create(self) -> None:
        from ..naming import validate_workspace_name

        name = self.query_one("#ns-name", Input).value.strip()
        err = validate_workspace_name(name)
        if err:
            try:
                self.app.notify(f"Invalid name: {err}", severity="error")
            except Exception:
                pass
            return
        cfg = NewSessionConfig(
            name=name,
            base_branch=self.query_one("#ns-base", Input).value.strip() or self._default_base,
            prompt=self.query_one("#ns-prompt", Input).value.strip(),
            interactive=self.query_one("#ns-interactive", Switch).value,
            auto_checkpoint=self.query_one("#ns-autocp", Switch).value,
        )
        self.dismiss(cfg)

    @on(Button.Pressed, "#ns-cancel")
    def action_cancel(self) -> None:
        self.dismiss(None)


# ── Quick switcher (Ctrl-K) ──────────────────────────────────────────────


class QuickSwitchModal(ModalScreen[str | None]):
    """Fuzzy-ish substring switcher: type to filter workspaces, Enter to jump.

    Returns the selected workspace `name` (matching the key in
    SessionManager.workspaces) or None on cancel.
    """

    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("down", "cursor_down", "Down", show=False),
        Binding("up", "cursor_up", "Up", show=False),
    ]

    DEFAULT_CSS = """
    QuickSwitchModal { align: center middle; }
    #qs-modal {
        width: 70;
        height: 22;
        border: tall $primary;
        background: $surface;
        padding: 1 2;
    }
    #qs-title { text-style: bold; margin-bottom: 1; }
    #qs-input { margin-bottom: 1; }
    #qs-list { height: 1fr; border: tall $primary-background; }
    """

    def __init__(self, items: list[tuple[str, str]]) -> None:
        super().__init__()
        self._items = list(items)
        self._filtered: list[tuple[str, str]] = list(items)

    def compose(self) -> ComposeResult:
        with Vertical(id="qs-modal"):
            yield Label("Quick switch — type to filter", id="qs-title")
            yield Input(placeholder="workspace name or branch…", id="qs-input")
            yield ListView(id="qs-list")

    def on_mount(self) -> None:
        self._rebuild_list()
        self.query_one("#qs-input", Input).focus()

    def _rebuild_list(self) -> None:
        lv = self.query_one("#qs-list", ListView)
        lv.clear()
        for name, branch in self._filtered:
            lv.append(ListItem(Static(f"{name}   [dim]{branch}[/]", markup=True), name=name))
        if self._filtered:
            lv.index = 0

    @on(Input.Changed, "#qs-input")
    def _on_query(self, event: Input.Changed) -> None:
        self._filtered = filter_workspaces(self._items, event.value)
        self._rebuild_list()

    @on(Input.Submitted, "#qs-input")
    def _on_submit(self) -> None:
        if self._filtered:
            self.dismiss(self._filtered[0][0])
        else:
            self.dismiss(None)

    @on(ListView.Selected, "#qs-list")
    def _on_pick(self, event: ListView.Selected) -> None:
        name = getattr(event.item, "name", None)
        self.dismiss(name)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def action_cursor_down(self) -> None:
        self.query_one("#qs-list", ListView).action_cursor_down()

    def action_cursor_up(self) -> None:
        self.query_one("#qs-list", ListView).action_cursor_up()


# ── Merge conflict resolution ───────────────────────────────────────────


class MergeConflictAction:
    """Result type returned by MergeConflictModal."""

    ABORT = "abort"
    OPEN_EDITOR = "open_editor"
    COMPLETE = "complete"


class MergeConflictModal(ModalScreen[str | None]):
    """Shown when a merge produces conflicts.

    Lists the conflicted files and offers three actions:
      - Abort merge      → `git merge --abort` on the main repo
      - Open in $EDITOR  → spawn $EDITOR with the conflicted files
      - Mark resolved    → after the user resolves & saves, stage + commit
    """

    BINDINGS = [
        Binding("escape", "cancel", "Close"),
        Binding("a", "abort", "Abort"),
        Binding("o", "open", "Open in editor"),
        Binding("r", "complete", "Mark resolved"),
    ]

    DEFAULT_CSS = """
    MergeConflictModal {
        align: center middle;
    }

    #mc-box {
        width: 80;
        max-height: 80%;
        background: $panel;
        border: thick $error;
        padding: 1 2;
    }

    #mc-title {
        color: $error;
        text-style: bold;
        margin-bottom: 1;
    }

    #mc-help {
        color: $text-muted;
        margin-bottom: 1;
    }

    #mc-files {
        height: 1fr;
        max-height: 20;
        border: solid $primary 40%;
        padding: 0 1;
        margin-bottom: 1;
    }

    #mc-buttons {
        height: auto;
        align: right middle;
    }

    #mc-buttons Button {
        margin-left: 1;
    }
    """

    def __init__(self, branch: str, conflicts: list[str]) -> None:
        super().__init__()
        self.branch = branch
        self.conflicts = conflicts

    def compose(self) -> ComposeResult:
        with Vertical(id="mc-box"):
            yield Label(
                f"⚠  Merge conflict in '{self.branch}' — {len(self.conflicts)} file(s)",
                id="mc-title",
            )
            yield Label(
                "Resolve the conflicts in your editor, then 'Mark resolved' to "
                "stage + commit. Or 'Abort merge' to roll the main repo back.",
                id="mc-help",
            )
            file_text = "\n".join(f"  • {f}" for f in self.conflicts) or "  (none)"
            yield Static(file_text, id="mc-files", markup=False)
            with Horizontal(id="mc-buttons"):
                yield Button("Abort merge", id="mc-abort", variant="error")
                yield Button("Open in editor", id="mc-open", variant="default")
                yield Button("Mark resolved", id="mc-complete", variant="success")
                yield Button("Close", id="mc-close")

    @on(Button.Pressed, "#mc-abort")
    def _abort(self) -> None:
        self.dismiss(MergeConflictAction.ABORT)

    @on(Button.Pressed, "#mc-open")
    def _open(self) -> None:
        self.dismiss(MergeConflictAction.OPEN_EDITOR)

    @on(Button.Pressed, "#mc-complete")
    def _complete(self) -> None:
        self.dismiss(MergeConflictAction.COMPLETE)

    @on(Button.Pressed, "#mc-close")
    def _close(self) -> None:
        self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def action_abort(self) -> None:
        self.dismiss(MergeConflictAction.ABORT)

    def action_open(self) -> None:
        self.dismiss(MergeConflictAction.OPEN_EDITOR)

    def action_complete(self) -> None:
        self.dismiss(MergeConflictAction.COMPLETE)
