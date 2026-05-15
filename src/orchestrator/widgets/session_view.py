"""Session output and details view."""
from __future__ import annotations

from pathlib import Path

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Label, Static, TabbedContent, TabPane

from ..models import SessionStatus, Workspace
from .observability import ObservabilityPanel
from .term_view import TermView


class SessionView(Widget):
    """Displays details and output for the selected workspace.

    The Output tab is a true embedded terminal (pyte VT100 emulator) that
    hosts an interactive `claude` REPL — typing in this widget goes straight
    to the child process via PTY. Other tabs are passive views.
    """

    class StartRequested(Message):
        """Emitted when the user wants to start claude in the embedded terminal."""

        def __init__(self, workspace_name: str) -> None:
            super().__init__()
            self.workspace_name = workspace_name

    class StopRequested(Message):
        """Emitted when the user clicks the inline Stop button."""

        def __init__(self, workspace_name: str) -> None:
            super().__init__()
            self.workspace_name = workspace_name

    workspace: reactive[Workspace | None] = reactive(None, recompose=True)

    DEFAULT_CSS = """
    #output-split { height: 1fr; }
    #output-split > TermView { width: 3fr; }
    """

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        # One TermView per workspace branch — persists across `compose()` re-runs
        # so the user's claude session survives workspace switches.
        self._terms: dict[str, TermView] = {}
        self._obs_panel: ObservabilityPanel | None = None

    def _get_or_create_obs_panel(self) -> ObservabilityPanel:
        if self._obs_panel is None:
            self._obs_panel = ObservabilityPanel(id="obs-panel")
        return self._obs_panel

    def _tmux_session_for(self, ws: Workspace) -> str | None:
        """Compute the tmux session name for this workspace, or None to disable.

        Returns None if tmux isn't installed — TermView then falls back to
        ephemeral pty.fork() and the session won't survive restarts.
        """
        from .. import tmux as tmux_mod
        if not tmux_mod.has_tmux():
            return None
        return tmux_mod.session_name(Path(ws.repo_path), ws.branch)

    def compose(self) -> ComposeResult:
        ws = self.workspace
        if ws is None:
            yield Static(
                "\n  [dim]Select or create a workspace to get started.[/]\n\n"
                "  [bold]Keybindings:[/]\n"
                "  [bold]n[/]  New workspace\n"
                "  [bold]+[/]  New session (config popup)\n"
                "  [bold]r[/] / Start button   Boot embedded claude REPL\n"
                "  [bold]s[/] / Stop button    Terminate session\n"
                "  [bold]l[/]  Launch claude in EXTERNAL terminal\n"
                "  [bold]d[/]  View diff\n"
                "  [bold]g[/]  View git log\n"
                "  [bold]c[/]  Create checkpoint\n"
                "  [bold]m[/]  Merge to base branch\n"
                "  [bold]x[/]  Remove workspace\n"
                "  [bold]M[/]  Mute / unmute (stop nagging)\n"
                "  [bold]a[/]  Mark AWAITING_INPUT\n"
                "  [bold]O[/]  Open project (file browser)\n"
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
            "awaiting_input": "bold magenta",
            "merge_conflict": "bold red",
        }
        color = status_colors.get(ws.status.value, "white")

        yield Label(
            f" {ws.name}  [{color}]{ws.status.value.upper()}[/]"
            f"  [dim]branch:[/] {ws.branch}"
            f"  [dim]age:[/] {ws.age}"
            + (f"  [dim]pid:[/] {ws.pid}" if ws.pid else "")
            + ("  [dim]🔇 muted[/]" if getattr(ws, "muted", False) else ""),
            markup=True,
            id="session-header",
        )

        with TabbedContent(id="session-tabs"):
            with TabPane("Output", id="tab-output"):
                # Two-column layout: smaller embedded terminal on the left,
                # live observability metrics on the right.
                term = self._get_or_create_term(ws)
                panel = self._get_or_create_obs_panel()
                panel.bind(ws, term)
                with Horizontal(id="output-split"):
                    yield term
                    yield panel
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

    # ── TermView lifecycle ─────────────────────────────────────────────

    def _get_or_create_term(self, ws: Workspace) -> TermView:
        """Return the cached TermView for this workspace, creating it if missing."""
        term = self._terms.get(ws.branch)
        if term is None:
            tmux_name = self._tmux_session_for(ws)
            term = TermView(
                cwd=Path(ws.worktree_path),
                command=["claude"],
                id=f"term-{ws.branch.replace('/', '_').replace(' ', '_')}",
                tmux_session=tmux_name,
            )
            # Hook prompt-state transitions back to the SessionManager so the
            # workspace status flips to AWAITING_INPUT when claude pauses —
            # which triggers the bell, notification, attention sort, and the
            # "Needs you" banner.
            branch = ws.branch
            term.set_state_callback(
                lambda state, b=branch: self._on_term_state_change(b, state)
            )
            self._terms[ws.branch] = term
        return term

    def _on_term_state_change(self, branch: str, state: str) -> None:
        """Forward TermView prompt-state into SessionManager status."""
        try:
            mgr = self.app.session_mgr  # type: ignore[attr-defined]
        except Exception:
            return
        ws = None
        for candidate in mgr.workspaces.values():
            if candidate.branch == branch:
                ws = candidate
                break
        if ws is None:
            return
        # Don't override terminal states the user explicitly set, nor a
        # MERGE_CONFLICT which needs human resolution.
        if ws.status in (
            SessionStatus.ERROR,
            SessionStatus.DONE,
            SessionStatus.PAUSED,
            SessionStatus.MERGE_CONFLICT,
        ):
            return
        if state == "awaiting_input":
            target = SessionStatus.AWAITING_INPUT
        elif state == "running":
            target = SessionStatus.RUNNING
        else:  # "idle" — PTY exited
            target = SessionStatus.IDLE
        if ws.status != target:
            mgr._set_status(ws, target)  # noqa: SLF001 (intentional API reuse)

    def start_terminal(self) -> None:
        """Start claude in the embedded TermView for the active workspace."""
        ws = self.workspace
        if ws is None:
            return
        term = self._get_or_create_term(ws)
        if not term.is_pty_running:
            term.start()
        try:
            tabs = self.query_one("#session-tabs", TabbedContent)
            tabs.active = "tab-output"
        except Exception:
            pass
        term.focus()

    def stop_terminal(self) -> None:
        """Detach from the embedded PTY. Tmux session keeps running."""
        ws = self.workspace
        if ws is None:
            return
        term = self._terms.get(ws.branch)
        if term is not None:
            term.stop()

    def kill_terminal(self) -> bool:
        """Detach AND kill the underlying tmux session (ends claude).

        Returns True if a tmux session was actually killed.
        """
        ws = self.workspace
        if ws is None:
            return False
        term = self._terms.get(ws.branch)
        if term is None:
            return False
        term.stop()
        return term.kill_tmux_session()

    def submit_to_terminal(self, text: str) -> bool:
        """Type the given text + Enter into the active TermView (convenience)."""
        ws = self.workspace
        if ws is None:
            return False
        term = self._terms.get(ws.branch)
        if term is None or not term.is_pty_running:
            return False
        term._write(text.encode("utf-8") + b"\r")
        return True

    def focus_terminal(self) -> None:
        ws = self.workspace
        if ws is None:
            return
        term = self._terms.get(ws.branch)
        if term is not None:
            try:
                term.focus()
            except Exception:
                pass

    def sync_busy_state(self) -> None:
        """Placeholder kept for compatibility — TermView manages its own state."""
        return

    # ── Output rendering (legacy headless flow — kept for non-TermView paths) ──

    def update_output(self, full_output: str) -> None:
        """No-op: the embedded TermView renders live PTY output directly."""
        return

    def watch_workspace(self, old: Workspace | None, new: Workspace | None) -> None:
        """When workspace changes, focus the new term if available."""
        if new is None:
            return
        # The cached TermView persists; we just focus it on switch.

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
