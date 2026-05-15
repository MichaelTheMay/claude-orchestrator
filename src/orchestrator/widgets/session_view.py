"""Session output and details view."""
from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Button, Input, Label, RichLog, Static, TabbedContent, TabPane

from ..models import SessionStatus, Workspace


class SessionView(Widget):
    """Displays details and output for the selected workspace."""

    class RunPromptRequested(Message):
        """Emitted when the inline prompt bar wants to start a headless run."""

        def __init__(self, workspace_name: str, prompt: str) -> None:
            super().__init__()
            self.workspace_name = workspace_name
            self.prompt = prompt

    class StopRequested(Message):
        """Emitted when the user clicks the inline Stop button."""

        def __init__(self, workspace_name: str) -> None:
            super().__init__()
            self.workspace_name = workspace_name

    workspace: reactive[Workspace | None] = reactive(None, recompose=True)
    # Track what's already written to the output log per workspace, so refreshes
    # only append the new tail rather than duplicating the entire buffer.
    _output_written: dict[str, int] = {}

    def compose(self) -> ComposeResult:
        ws = self.workspace
        if ws is None:
            yield Static(
                "\n  [dim]Select or create a workspace to get started.[/]\n\n"
                "  [bold]Keybindings:[/]\n"
                "  [bold]n[/]  New workspace\n"
                "  [bold]l[/]  Launch Claude Code (external interactive terminal)\n"
                "  [bold]r[/]  Focus prompt bar (run headless)\n"
                "  [bold]s[/]  Stop session\n"
                "  [bold]d[/]  View diff\n"
                "  [bold]g[/]  View git log\n"
                "  [bold]c[/]  Create checkpoint\n"
                "  [bold]m[/]  Merge to base branch\n"
                "  [bold]x[/]  Remove workspace\n"
                "  [bold]t[/]  Toggle todos\n"
                "  [bold]?[/]  Help\n"
                "  [bold]q[/]  Quit",
                markup=True,
                id="welcome",
            )
            return

        status_colors = {
            "idle": "dim white",
            "running": "green",
            "paused": "yellow",
            "done": "cyan",
            "error": "red",
        }
        color = status_colors.get(ws.status.value, "white")

        yield Label(
            f" {ws.name}  [{color}]{ws.status.value.upper()}[/]"
            f"  [dim]branch:[/] {ws.branch}"
            f"  [dim]age:[/] {ws.age}"
            + (f"  [dim]pid:[/] {ws.pid}" if ws.pid else ""),
            markup=True,
            id="session-header",
        )

        # Inline prompt bar — always visible. Pre-filled with the workspace's
        # saved prompt so re-runs are one keystroke (Enter).
        running = ws.status == SessionStatus.RUNNING
        with Horizontal(id="prompt-bar"):
            yield Static("  [bold]Prompt:[/] ", markup=True, id="prompt-label")
            yield Input(
                value=ws.prompt or "",
                placeholder=(
                    "Running — press Stop to interrupt"
                    if running
                    else "What should claude do?  (Enter to run)"
                ),
                disabled=running,
                id="prompt-input",
            )
            yield Button(
                "■ Stop" if running else "▶ Run",
                id="prompt-run-btn",
                variant="warning" if running else "success",
            )

        with TabbedContent(id="session-tabs"):
            with TabPane("Output", id="tab-output"):
                log = RichLog(
                    id="output-log",
                    wrap=True,
                    highlight=False,
                    markup=True,
                    max_lines=5000,
                )
                yield log
            with TabPane("Todos", id="tab-todos"):
                if ws.todos:
                    lines = ""
                    for i, todo in enumerate(ws.todos):
                        check = "x" if todo.get("done") else " "
                        lines += f"  [{check}] {todo.get('text', '')}\n"
                    yield Static(lines, id="todo-list")
                else:
                    yield Static("  [dim]No todos. Press [bold]t[/] to add one.[/]", markup=True)
            with TabPane("Checkpoints", id="tab-checkpoints"):
                if ws.checkpoints:
                    lines = ""
                    for i, cp in enumerate(ws.checkpoints):
                        lines += f"  [{i}] {cp.message}  [dim]{cp.commit_hash[:8]}[/]\n"
                    yield Static(lines, markup=True, id="checkpoint-list")
                else:
                    yield Static("  [dim]No checkpoints yet. Press [bold]c[/] to create one.[/]", markup=True)
            with TabPane("Cost", id="tab-cost"):
                yield Static(self._render_cost(ws), markup=True, id="cost-panel")

    # ── Inline-prompt handlers ─────────────────────────────────────────

    @on(Input.Submitted, "#prompt-input")
    def _on_prompt_submitted(self, event: Input.Submitted) -> None:
        self._fire_prompt(event.value)

    @on(Button.Pressed, "#prompt-run-btn")
    def _on_run_btn(self) -> None:
        ws = self.workspace
        if ws is None:
            return
        # When already running, the button is "■ Stop" — emit a stop request
        # by sending an empty prompt with a sentinel; cleaner: just route to
        # the app's stop binding via a separate message.
        if ws.status == SessionStatus.RUNNING:
            self.post_message(self.StopRequested(ws.branch))
            return
        try:
            inp = self.query_one("#prompt-input", Input)
        except Exception:
            return
        self._fire_prompt(inp.value)

    def _fire_prompt(self, value: str) -> None:
        ws = self.workspace
        if ws is None:
            return
        text = (value or "").strip()
        if not text:
            return
        # Switch to Output tab so the user sees the stream.
        try:
            tabs = self.query_one("#session-tabs", TabbedContent)
            tabs.active = "tab-output"
        except Exception:
            pass
        self.post_message(self.RunPromptRequested(ws.branch, text))

    def focus_prompt(self) -> None:
        """Focus the inline prompt input (called by `r` keybinding / Start button)."""
        try:
            inp = self.query_one("#prompt-input", Input)
            inp.focus()
        except Exception:
            pass

    def sync_busy_state(self) -> None:
        """Reconcile the prompt-bar's disabled state with the current workspace status.

        The `workspace` reactive only recomposes when assigned a *different* value;
        mutating fields on the same instance doesn't trigger recompose, so we
        explicitly update the prompt-bar widgets each refresh tick.
        """
        ws = self.workspace
        if ws is None:
            return
        running = ws.status == SessionStatus.RUNNING
        try:
            inp = self.query_one("#prompt-input", Input)
            btn = self.query_one("#prompt-run-btn", Button)
        except Exception:
            return
        inp.disabled = running
        inp.placeholder = (
            "Running — press Stop to interrupt"
            if running
            else "What should claude do?  (Enter to run)"
        )
        if running:
            btn.label = "■ Stop"
            btn.variant = "warning"
        else:
            btn.label = "▶ Run"
            btn.variant = "success"

    def submit_prompt_if_filled(self) -> bool:
        """Submit the inline prompt if it has content; return True if submitted."""
        try:
            inp = self.query_one("#prompt-input", Input)
        except Exception:
            return False
        value = (inp.value or "").strip()
        if not value:
            inp.focus()
            return False
        self._fire_prompt(value)
        return True

    # ── Output rendering ───────────────────────────────────────────────

    def update_output(self, full_output: str) -> None:
        """Sync the RichLog with the workspace's full output buffer.

        Only the new tail (since last call) is appended; on workspace switch
        the log is cleared and the entire buffer is written once.
        """
        ws = self.workspace
        if ws is None:
            return
        try:
            log = self.query_one("#output-log", RichLog)
        except Exception:
            return
        key = ws.branch
        already = self._output_written.get(key, 0)
        if already > len(full_output):
            log.clear()
            already = 0
        new_tail = full_output[already:]
        if new_tail:
            log.write(new_tail)
            self._output_written[key] = len(full_output)

    def watch_workspace(self, old: Workspace | None, new: Workspace | None) -> None:
        """When the selected workspace changes, reset the per-workspace write cursor."""
        if new is None:
            return
        self._output_written.pop(new.branch, None)

    # ── Cost tab ───────────────────────────────────────────────────────

    def _render_cost(self, ws: Workspace) -> str:
        try:
            telemetry = self.app.session_mgr.telemetry  # type: ignore[attr-defined]
        except Exception:
            return "  [dim]Telemetry unavailable.[/]"
        stats = telemetry.workspace_stats(ws.branch)
        totals = telemetry.all_time_totals()
        model = stats.model or "[dim]unknown[/]"
        return (
            f"  [bold]Model:[/]        {model}\n"
            f"  [bold]Input:[/]        {stats.input_tokens:,} tokens\n"
            f"  [bold]Output:[/]       {stats.output_tokens:,} tokens\n"
            f"  [bold]Cache read:[/]   {stats.cache_read_tokens:,} tokens\n"
            f"  [bold]Cache write:[/]  {stats.cache_creation_tokens:,} tokens\n"
            f"  [bold]Session cost:[/] ${stats.usd_cost:.2f}\n"
            f"  [dim]─────────────────────────[/]\n"
            f"  [bold]All-time:[/]     ${totals.usd_cost:.2f}"
        )

    def refresh_cost(self) -> None:
        ws = self.workspace
        if ws is None:
            return
        try:
            panel = self.query_one("#cost-panel", Static)
            panel.update(self._render_cost(ws))
        except Exception:
            pass
