"""Session output and details view."""
from __future__ import annotations

from pathlib import Path

from textual.app import ComposeResult
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Label, RichLog, Static, TabbedContent, TabPane

from ..models import Workspace
from .pty_view import PTYWidget


class SessionView(Widget):
    """Displays details and output for the selected workspace."""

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
                "  [bold]l[/]  Launch Claude Code (interactive terminal)\n"
                "  [bold]r[/]  Run Claude Code (headless with prompt)\n"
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

        with TabbedContent(id="session-tabs"):
            with TabPane("Output", id="tab-output"):
                log = RichLog(id="output-log", wrap=True, highlight=True, max_lines=5000)
                yield log
            with TabPane("Terminal", id="tab-terminal"):
                yield Static(
                    "  [dim]Press [bold]l[/] to start an embedded claude session.[/]",
                    markup=True,
                    id="terminal-placeholder",
                )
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
            # Buffer was truncated (rotation); reset.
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

    def _render_cost(self, ws: Workspace) -> str:
        """Render the Cost tab body for a workspace."""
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
        """Refresh the Cost panel content if mounted."""
        ws = self.workspace
        if ws is None:
            return
        try:
            panel = self.query_one("#cost-panel", Static)
            panel.update(self._render_cost(ws))
        except Exception:
            pass

    def start_terminal(self, cwd: Path, command: list[str] | None = None) -> PTYWidget | None:
        """Replace the Terminal tab placeholder with a fresh PTYWidget and switch to it."""
        try:
            pane = self.query_one("#tab-terminal", TabPane)
        except Exception:
            return None
        for child in list(pane.children):
            try:
                child.remove()
            except Exception:
                pass
        pty_widget = PTYWidget(cwd, command=command, id="terminal-pty")
        pane.mount(pty_widget)
        try:
            tabs = self.query_one("#session-tabs", TabbedContent)
            tabs.active = "tab-terminal"
        except Exception:
            pass
        return pty_widget

    def stop_terminal(self) -> None:
        """Remove the embedded PTY and restore the placeholder."""
        try:
            pane = self.query_one("#tab-terminal", TabPane)
        except Exception:
            return
        for child in list(pane.children):
            try:
                child.remove()
            except Exception:
                pass
        pane.mount(
            Static(
                "  [dim]Press [bold]l[/] to start an embedded claude session.[/]",
                markup=True,
                id="terminal-placeholder",
            )
        )
