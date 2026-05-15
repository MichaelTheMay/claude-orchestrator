"""Modal screens: project picker (DirectoryTree) and new-session config popup."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, DirectoryTree, Input, Label, Static, Switch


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
        name = self.query_one("#ns-name", Input).value.strip()
        if not name:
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
