"""Main Textual TUI application."""
from __future__ import annotations

import asyncio
from pathlib import Path

from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Input, Label, Static, TextArea

from .config import Config, RepoConfig
from .github import GitHubStats, fetch_stats
from .models import SessionStatus, Workspace
from .session import SessionManager
from .widgets.diff_view import DiffView
from .widgets.modals import (
    MergeConflictAction,
    MergeConflictModal,
    NewSessionConfig,
    NewSessionModal,
    ProjectPickerModal,
    QuickSwitchModal,
)
from .widgets.session_view import SessionView
from .widgets.term_view import TermView
from .widgets.workspace_list import WorkspaceList, WorkspaceSelected
from .worktree import WorktreeManager


# ── Modal Screens ──────────────────────────────────────────────────────


class InputModal(ModalScreen[str]):
    """A modal that prompts for text input."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, title: str, placeholder: str = "", default: str = "") -> None:
        super().__init__()
        self._title = title
        self._placeholder = placeholder
        self._default = default

    def compose(self) -> ComposeResult:
        with Vertical(id="input-modal"):
            yield Label(self._title, id="input-modal-title")
            yield Input(
                value=self._default,
                placeholder=self._placeholder,
                id="modal-input",
            )
            yield Static("[dim]Enter to confirm, Escape to cancel[/]", markup=True)

    def on_mount(self) -> None:
        self.query_one("#modal-input", Input).focus()

    @on(Input.Submitted, "#modal-input")
    def on_submit(self, event: Input.Submitted) -> None:
        self.dismiss(event.value)

    def action_cancel(self) -> None:
        self.dismiss("")


class ConfirmModal(ModalScreen[bool]):
    """A yes/no confirmation modal."""

    BINDINGS = [
        Binding("y", "yes", "Yes"),
        Binding("n", "no", "No"),
        Binding("escape", "no", "Cancel"),
    ]

    def __init__(self, message: str) -> None:
        super().__init__()
        self._message = message

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-modal"):
            yield Label(self._message, id="confirm-message")
            yield Static("[bold]y[/] Yes  [bold]n[/] No  [bold]Esc[/] Cancel", markup=True)

    def action_yes(self) -> None:
        self.dismiss(True)

    def action_no(self) -> None:
        self.dismiss(False)


class DiffScreen(ModalScreen[None]):
    """Full-screen diff viewer."""

    BINDINGS = [Binding("escape", "close", "Close"), Binding("q", "close", "Close")]

    def __init__(self, title: str, diff_text: str) -> None:
        super().__init__()
        self._title = title
        self._diff_text = diff_text

    def compose(self) -> ComposeResult:
        dv = DiffView()
        dv.title = self._title
        dv.diff_text = self._diff_text
        yield dv

    def action_close(self) -> None:
        self.dismiss(None)


class LogScreen(ModalScreen[None]):
    """Full-screen log/output viewer."""

    BINDINGS = [Binding("escape", "close", "Close"), Binding("q", "close", "Close")]

    def __init__(self, title: str, content: str) -> None:
        super().__init__()
        self._title = title
        self._content = content

    def compose(self) -> ComposeResult:
        with Vertical(id="log-screen"):
            yield Label(f" {self._title} ", id="log-header")
            ta = TextArea(self._content, read_only=True, id="log-content")
            yield ta

    def action_close(self) -> None:
        self.dismiss(None)


class HelpScreen(ModalScreen[None]):
    """Help screen showing all keybindings."""

    BINDINGS = [Binding("escape", "close", "Close"), Binding("q", "close", "Close")]

    def compose(self) -> ComposeResult:
        yield Static(
            "\n"
            "  [bold underline]Claude Orchestrator[/]\n"
            "  Linux TUI for parallel Claude Code sessions\n\n"
            "  [bold]Global Keybindings:[/]\n\n"
            "  [bold]n[/]       Create new workspace\n"
            "  [bold]l[/]       Launch interactive Claude Code in terminal\n"
            "  [bold]r[/]       Run headless Claude Code with prompt\n"
            "  [bold]s[/]       Stop running session\n"
            "  [bold]d[/]       View diff vs base branch\n"
            "  [bold]g[/]       View git log\n"
            "  [bold]c[/]       Create checkpoint\n"
            "  [bold]v[/]       Revert to checkpoint\n"
            "  [bold]m[/]       Merge workspace to base branch\n"
            "  [bold]x[/]       Remove workspace\n"
            "  [bold]t[/]       Add todo item\n"
            "  [bold]o[/]       View full output log\n"
            "  [bold]f[/]       View changed files\n"
            "  [bold]?[/]       This help screen\n"
            "  [bold]q[/]       Quit\n\n"
            "  [bold]Navigation:[/]\n"
            "  [bold]Up/Down[/]  Select workspace\n"
            "  [bold]Tab[/]     Switch tab (Output/Todos/Checkpoints)\n"
            "  [bold]Escape[/]  Close modal/screen\n\n"
            "  [dim]Press Escape or q to close this help.[/]",
            markup=True,
            id="help-content",
        )

    def action_close(self) -> None:
        self.dismiss(None)


# ── Main App ───────────────────────────────────────────────────────────


class ConductorApp(App):
    """The main Conductor TUI application."""

    TITLE = "Claude Orchestrator"
    SUB_TITLE = "Parallel Claude Code Sessions"

    CSS = """
    Screen {
        background: $surface;
    }

    #main-container {
        height: 1fr;
    }

    #sidebar {
        width: 35;
        min-width: 25;
        border-right: tall $primary-background;
        padding: 0;
    }

    #ws-header {
        background: $primary;
        color: $text;
        text-style: bold;
        width: 100%;
        padding: 0 1;
    }

    #ws-listview {
        height: 1fr;
    }

    #content {
        width: 1fr;
        padding: 0 1;
    }

    #welcome {
        padding: 2 4;
    }

    #session-header {
        background: $primary-background;
        padding: 0 1;
        margin-bottom: 1;
    }

    #session-tabs {
        height: 1fr;
    }

    #output-log {
        height: 1fr;
    }

    #input-modal {
        align: center middle;
        width: 60;
        max-width: 80%;
        height: auto;
        border: tall $primary;
        background: $surface;
        padding: 1 2;
    }

    #input-modal-title {
        text-style: bold;
        margin-bottom: 1;
    }

    #confirm-modal {
        align: center middle;
        width: 50;
        height: auto;
        border: tall $warning;
        background: $surface;
        padding: 1 2;
    }

    #confirm-message {
        margin-bottom: 1;
    }

    #log-screen {
        height: 100%;
        width: 100%;
    }

    #log-header {
        background: $primary;
        text-style: bold;
        padding: 0 1;
    }

    #log-content {
        height: 1fr;
    }

    #help-content {
        padding: 1 2;
    }

    #diff-header {
        background: $primary;
        text-style: bold;
        padding: 0 1;
    }

    #diff-log {
        height: 1fr;
    }

    #status-line {
        dock: bottom;
        height: 1;
        background: $primary-background;
        padding: 0 1;
    }

    WorkspaceListItem {
        height: 1;
        padding: 0;
    }

    #gh-bar {
        height: 3;
        padding: 0 1;
        background: $panel;
        color: $text;
        border-bottom: tall $primary-background;
    }

    #action-bar {
        height: 3;
        padding: 0 1;
        background: $surface;
        border-bottom: tall $primary-background;
    }

    #action-bar Button {
        margin-right: 1;
        min-width: 12;
    }

    /* Always-visible "Next action" bar. Color shifts based on urgency:
       red when something is blocked on the user, dim panel when everything
       is healthy and the next move is to spawn another session. */
    #attention-banner {
        height: 3;
        padding: 0 1;
        background: $panel;
        color: $text;
        border-bottom: tall $primary 40%;
    }

    #attention-banner.-urgent {
        background: $error;
        border-bottom: tall $warning;
    }

    #attention-banner.-info {
        background: $primary 20%;
        border-bottom: tall $primary 40%;
    }

    #attention-banner Button {
        margin-left: 1;
        min-width: 14;
    }

    #attention-text {
        width: 1fr;
        content-align: left middle;
        text-style: bold;
    }
    """

    BINDINGS = [
        Binding("n", "new_workspace", "New", priority=True),
        Binding("l", "launch_interactive", "Launch", priority=True),
        Binding("r", "run_headless", "Run", priority=True),
        Binding("s", "stop_session", "Stop", priority=True),
        Binding("S", "kill_session", "Kill claude (end tmux)", priority=True),
        Binding("d", "view_diff", "Diff", priority=True),
        Binding("g", "view_log", "Log", priority=True),
        Binding("c", "checkpoint", "Checkpoint", priority=True),
        Binding("v", "revert", "Revert", priority=True),
        Binding("m", "merge", "Merge", priority=True),
        Binding("x", "remove_workspace", "Remove", priority=True),
        Binding("t", "add_todo", "Todo", priority=True),
        Binding("o", "view_output", "Output", priority=True),
        Binding("f", "view_files", "Files", priority=True),
        Binding("R", "rebuild_cache", "Rebuild Cache", priority=True),
        Binding("O", "open_project", "Open project", priority=True),
        Binding("plus", "new_session_popup", "New session", priority=True),
        Binding("M", "toggle_mute", "Mute", priority=True),
        Binding("a", "mark_awaiting", "Mark awaiting", priority=True),
        Binding("T", "take_me_there", "Take me there", priority=True),
        Binding("question_mark", "help", "Help", priority=True),
        Binding("ctrl+k", "quick_switch", "Quick switch", priority=True),
        Binding("y", "yank_prompt", "Yank prompt", priority=True),
        Binding("b", "yank_branch", "Yank branch name", priority=True),
        Binding("P", "yank_path", "Yank worktree path", priority=True),
        Binding("F", "open_in_file_manager", "Open in file manager", priority=True),
        Binding("U", "mute_all_idle", "Mute all idle", priority=True),
        Binding("q", "quit", "Quit"),
    ]

    # Actions that remain available while the embedded TermView has focus.
    # Everything else (single-letter bindings) is suppressed so keystrokes go
    # to the child claude REPL instead of triggering global hotkeys.
    # Letting "take_me_there" fire here would steal "T" from the embedded
    # claude REPL. The bar's button is always clickable; the user can also
    # press Ctrl+B to release focus, then T.
    _TERM_FOCUS_ALLOWED_ACTIONS = {"quit", "quick_switch"}

    def check_action(self, action: str, parameters: tuple) -> bool | None:
        """Suppress global bindings when the embedded terminal is focused.

        Without this, every priority=True binding (n, r, s, d, …) steals the
        keystroke before the TermView can forward it to the PTY.
        """
        focused = self.focused
        if isinstance(focused, TermView) and focused.is_pty_running:
            if action not in self._TERM_FOCUS_ALLOWED_ACTIONS:
                return False
        return True

    def __init__(self, repo_path: Path | None = None, config_path: Path | None = None) -> None:
        super().__init__()
        self.repo_path = (repo_path or Path.cwd()).resolve()
        self.config = Config.load(config_path)
        repo_name = self.repo_path.name
        repo_config = self.config.repos.get(repo_name, RepoConfig(
            path=str(self.repo_path),
            default_branch="main",
        ))
        self.worktree_mgr = WorktreeManager(self.repo_path, repo_config)
        self.repo_config = repo_config
        self.session_mgr = SessionManager(self.worktree_mgr, self.config)
        self._selected: str | None = None
        self._gh_stats: GitHubStats | None = None
        # Banner state: workspace currently surfaced + a set of names dismissed
        # for the current session (don't re-surface until status changes again).
        self._banner_target: str | None = None
        self._banner_dismissed: set[str] = set()

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("  [dim]Loading GitHub stats…[/]", markup=True, id="gh-bar")
        # Attention banner — hidden until a workspace needs attention.
        with Horizontal(id="attention-banner"):
            yield Static("", markup=True, id="attention-text")
            yield Button("Switch to it", id="att-switch", variant="primary")
            yield Button("Resume w/ bypass", id="att-bypass", variant="warning")
            yield Button("Dismiss", id="att-dismiss", variant="default")
        with Horizontal(id="action-bar"):
            yield Button("+ New", id="btn-new", variant="primary")
            yield Button("▶ Start", id="btn-start", variant="success")
            yield Button("■ Stop", id="btn-stop", variant="warning")
            yield Button("📁 Open project", id="btn-open", variant="default")
        with Horizontal(id="main-container"):
            with Vertical(id="sidebar"):
                yield WorkspaceList()
            with Vertical(id="content"):
                yield SessionView()
        yield Static("", id="status-line", markup=True)
        yield Footer()

    def on_mount(self) -> None:
        self._update_status_line()
        self._start_refresh_timer()
        # Load GitHub stats for the initial repo (non-blocking).
        self._load_github_stats()
        # Compute the initial "Next" bar content.
        self._update_attention_banner()

    def _start_refresh_timer(self) -> None:
        self.set_interval(2.0, self._periodic_refresh)

    def _periodic_refresh(self) -> None:
        self._refresh_workspace_list()
        if self._selected:
            self._refresh_session_view()
        self._update_status_line()
        self._update_attention_banner()

    def _update_attention_banner(self) -> None:
        """Always-visible 'Next action' bar.

        Picks the highest-attention non-selected non-dismissed workspace.
        Falls back to suggesting a new session when nothing needs attention.
        Driven by a single primary 'Take me there' button (binding: T).
        """
        from .attention import HIGH_ATTENTION_THRESHOLD, compute_attention
        try:
            banner = self.query_one("#attention-banner", Horizontal)
            text = self.query_one("#attention-text", Static)
            btn_take = self.query_one("#att-switch", Button)
            btn_bypass = self.query_one("#att-bypass", Button)
            btn_dismiss = self.query_one("#att-dismiss", Button)
        except Exception:
            return

        banner.styles.display = "block"
        banner.remove_class("-urgent")
        banner.remove_class("-info")

        candidates = [
            (ws, compute_attention(ws).score)
            for ws in self.session_mgr.workspaces.values()
            if ws.branch != self._selected
            and ws.branch not in self._banner_dismissed
            and not getattr(ws, "muted", False)
        ]
        candidates = [c for c in candidates if c[1] >= HIGH_ATTENTION_THRESHOLD]
        candidates.sort(key=lambda t: t[1], reverse=True)

        if candidates:
            ws, _ = candidates[0]
            self._banner_target = ws.branch
            label = self._label_for_target(ws)
            text.update(f"  Next: {label}")
            btn_take.label = "Take me there →"
            btn_take.variant = "primary"
            btn_take.styles.display = "block"
            btn_bypass.styles.display = (
                "block" if ws.status == SessionStatus.AWAITING_INPUT else "none"
            )
            btn_dismiss.styles.display = "block"
            banner.add_class("-urgent")
            return

        # No high-attention candidate — calm bar suggesting next move.
        self._banner_target = None
        btn_bypass.styles.display = "none"
        btn_dismiss.styles.display = "none"
        btn_take.styles.display = "block"
        n = len(self.session_mgr.workspaces)
        if n == 0:
            text.update("  No workspaces yet — create your first one to get started")
            btn_take.label = "+ Create workspace"
        else:
            text.update(
                f"  All clear. [dim]{n} workspace{'s' if n != 1 else ''}[/] — "
                "parallelize more work?"
            )
            btn_take.label = "+ New session"
        btn_take.variant = "success"
        banner.add_class("-info")

    def _label_for_target(self, ws) -> str:
        if ws.status == SessionStatus.AWAITING_INPUT:
            return f"🔔 [bold]{ws.name}[/] needs you — claude is blocked"
        if ws.status == SessionStatus.MERGE_CONFLICT:
            return f"⚠ [bold]{ws.name}[/] has merge conflicts — resolve or abort"
        if ws.status == SessionStatus.IDLE:
            return f"⚠ [bold]{ws.name}[/] is idle — give it a prompt"
        if ws.status == SessionStatus.ERROR:
            return f"⚠ [bold]{ws.name}[/] errored"
        if ws.status == SessionStatus.DONE:
            return f"✓ [bold]{ws.name}[/] finished — review the result"
        return f"⚠ [bold]{ws.name}[/] needs attention"

    def _refresh_workspace_list(self) -> None:
        try:
            ws_list = self.query_one(WorkspaceList)
            ws_list.workspaces = dict(self.session_mgr.workspaces)
        except Exception:
            pass

    def _refresh_session_view(self) -> None:
        if not self._selected:
            return
        ws = self.session_mgr.workspaces.get(self._selected)
        if not ws:
            return
        try:
            sv = self.query_one(SessionView)
            sv.workspace = ws
            if ws.last_output:
                sv.update_output(ws.last_output)
            sv.refresh_cost()
            sv.sync_busy_state()
        except Exception:
            pass

    def _update_status_line(self) -> None:
        from .attention import HIGH_ATTENTION_THRESHOLD, compute_attention
        total = len(self.session_mgr.workspaces)
        running = sum(
            1 for ws in self.session_mgr.workspaces.values()
            if ws.status == SessionStatus.RUNNING
        )
        needs_attention = sum(
            1
            for ws in self.session_mgr.workspaces.values()
            if compute_attention(ws).score >= HIGH_ATTENTION_THRESHOLD
        )
        try:
            status = self.query_one("#status-line", Static)
            parts = [
                f"[bold]{self.repo_path.name}[/]",
                f"{total} workspace{'s' if total != 1 else ''}",
                f"[green]{running} running[/]" if running else "[dim]none running[/]",
            ]
            if needs_attention:
                parts.append(f"[bold yellow]⚠ {needs_attention} need attention[/]")
            if self._selected:
                parts.append(f"[bold]selected:[/] {self._selected}")
                stats = self.session_mgr.telemetry.workspace_stats(self._selected)
                total_tokens = (
                    stats.input_tokens
                    + stats.output_tokens
                    + stats.cache_read_tokens
                    + stats.cache_creation_tokens
                )
                if total_tokens or stats.usd_cost:
                    parts.append(
                        f"[dim]tokens:[/] {total_tokens:,} · ${stats.usd_cost:.2f}"
                    )
            status.update(" | ".join(parts))
        except Exception:
            pass

    @on(WorkspaceSelected)
    def on_workspace_selected(self, event: WorkspaceSelected) -> None:
        self._selected = event.name
        ws = self.session_mgr.workspaces.get(event.name)
        if ws:
            sv = self.query_one(SessionView)
            sv.workspace = ws
        # Mark as viewed so its attention score drops.
        self.session_mgr.mark_viewed(event.name)
        # Dismiss the banner for this workspace (you just switched to it).
        self._banner_dismissed.add(event.name)
        # Hide banner immediately if it was pointing at this one.
        if self._banner_target == event.name:
            try:
                self.query_one("#attention-banner", Horizontal).styles.display = "none"
            except Exception:
                pass

    # ── Actions ────────────────────────────────────────────────────────

    def action_new_workspace(self) -> None:
        self.push_screen(
            InputModal("Workspace name (will be branch name):", placeholder="feature/my-task"),
            self._on_new_workspace_name,
        )

    @work
    async def _on_new_workspace_name(self, name: str) -> None:
        if not name:
            return
        self.notify(f"Creating workspace '{name}'...")
        try:
            ws = await self.session_mgr.create_workspace(name)
            self._selected = name
            self._refresh_workspace_list()
            self._refresh_session_view()
            self.notify(f"Workspace '{name}' created at {ws.worktree_path}", severity="information")
        except Exception as e:
            self.notify(f"Failed: {e}", severity="error")

    def action_launch_interactive(self) -> None:
        """Launch claude interactively in an external terminal window.

        We don't embed claude's REPL inside the TUI because it's a full-screen
        ink (alternate-screen) app — RichLog can't render alt-screen + cursor
        positioning. External terminals handle it natively.
        """
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        if not self.session_mgr.workspaces.get(self._selected):
            self.notify("Workspace not found", severity="error")
            return
        self._do_launch_interactive()

    @work
    async def _do_launch_interactive(self) -> None:
        name = self._selected
        if not name:
            return
        try:
            await self.session_mgr.launch_interactive(name)
            self.notify(f"Launched interactive session for '{name}'")
        except Exception as e:
            self.notify(f"Failed to launch: {e}", severity="error")

    def action_run_headless(self) -> None:
        """Boot the embedded claude REPL in the Output tab."""
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        ws = self.session_mgr.workspaces.get(self._selected)
        if not ws:
            return
        try:
            sv = self.query_one(SessionView)
        except Exception:
            return
        sv.start_terminal()
        # Reflect RUNNING status so sidebar + status line update.
        self.session_mgr._set_status(ws, SessionStatus.RUNNING)
        self.notify(f"Started embedded claude session for '{ws.name}'")

    @on(SessionView.StopRequested)
    def _on_inline_stop(self, event: SessionView.StopRequested) -> None:
        self._selected = event.workspace_name
        self.action_stop_session()

    def action_stop_session(self) -> None:
        """Detach from the embedded terminal.

        Under tmux, the underlying claude session keeps running — you can
        reattach later or end it permanently with Kill (shift+S).
        """
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        try:
            sv = self.query_one(SessionView)
            sv.stop_terminal()
        except Exception:
            pass
        self._do_stop()

    def action_kill_session(self) -> None:
        """Terminate the underlying claude process (kills the tmux session)."""
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        self.push_screen(
            ConfirmModal(
                f"Kill claude in '{self._selected}'? The tmux session and any "
                "in-progress claude run will end."
            ),
            self._on_kill_confirm,
        )

    def _on_kill_confirm(self, confirmed: bool) -> None:
        if not confirmed or not self._selected:
            return
        try:
            sv = self.query_one(SessionView)
            killed = sv.kill_terminal()
        except Exception:
            killed = False
        if killed:
            self.notify(f"Killed claude in '{self._selected}'")
        else:
            self.notify(
                "No persistent session to kill (already stopped)",
                severity="warning",
            )
        self._do_stop()

    @work
    async def _do_stop(self) -> None:
        if self._selected:
            await self.session_mgr.stop(self._selected)
            ws = self.session_mgr.workspaces.get(self._selected)
            if ws:
                self.session_mgr._set_status(ws, SessionStatus.IDLE)
            self.notify(f"Stopped '{self._selected}'")
            self._refresh_workspace_list()

    def action_view_diff(self) -> None:
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        try:
            diff = self.session_mgr.get_diff(self._selected)
            self.push_screen(DiffScreen(f"Diff: {self._selected}", diff))
        except Exception as e:
            self.notify(f"Failed to get diff: {e}", severity="error")

    def action_view_log(self) -> None:
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        try:
            log = self.session_mgr.get_log(self._selected)
            self.push_screen(LogScreen(f"Git Log: {self._selected}", log or "(no commits yet)"))
        except Exception as e:
            self.notify(f"Failed: {e}", severity="error")

    def action_view_output(self) -> None:
        if not self._selected:
            return
        ws = self.session_mgr.workspaces.get(self._selected)
        if not ws:
            return
        content = ws.last_output or "(no output)"
        if ws.output_log_path and ws.output_log_path.exists():
            try:
                content = ws.output_log_path.read_text()
            except Exception:
                pass
        self.push_screen(LogScreen(f"Output: {self._selected}", content))

    def action_view_files(self) -> None:
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        try:
            changes = self.session_mgr.get_file_changes(self._selected)
            if not changes:
                self.notify("No file changes", severity="information")
                return
            lines = []
            for ch in changes:
                lines.append(f"{ch['status']}\t{ch['file']}")
            self.push_screen(LogScreen(f"Changed Files: {self._selected}", "\n".join(lines)))
        except Exception as e:
            self.notify(f"Failed: {e}", severity="error")

    def action_checkpoint(self) -> None:
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        self.push_screen(
            InputModal("Checkpoint message:", placeholder="Completed auth module"),
            self._on_checkpoint,
        )

    def _on_checkpoint(self, message: str) -> None:
        if not message or not self._selected:
            return
        cp = self.session_mgr.checkpoint(self._selected, message)
        if cp:
            self.notify(f"Checkpoint created: {cp.message} ({cp.commit_hash[:8]})")
            self._refresh_session_view()
        else:
            self.notify("Failed to create checkpoint", severity="error")

    def action_revert(self) -> None:
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        ws = self.session_mgr.workspaces.get(self._selected)
        if not ws or not ws.checkpoints:
            self.notify("No checkpoints to revert to", severity="warning")
            return
        # Show checkpoints and ask which one
        lines = []
        for i, cp in enumerate(ws.checkpoints):
            lines.append(f"{i}: {cp.message} ({cp.commit_hash[:8]})")
        prompt = "Revert to checkpoint #:\n" + "\n".join(lines)
        self.push_screen(
            InputModal(prompt, placeholder="0"),
            self._on_revert,
        )

    def _on_revert(self, index_str: str) -> None:
        if not index_str or not self._selected:
            return
        try:
            idx = int(index_str)
        except ValueError:
            self.notify("Invalid checkpoint number", severity="error")
            return
        if self.session_mgr.revert(self._selected, idx):
            self.notify(f"Reverted to checkpoint {idx}")
            self._refresh_session_view()
        else:
            self.notify("Revert failed", severity="error")

    def action_merge(self) -> None:
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        ws = self.session_mgr.workspaces.get(self._selected)
        if ws and ws.status == SessionStatus.RUNNING:
            self.notify("Stop the session before merging", severity="warning")
            return
        # If this workspace is already mid-conflict, re-open the resolver
        # instead of starting a fresh merge.
        if ws and ws.status == SessionStatus.MERGE_CONFLICT:
            conflicts = self.session_mgr.worktree_mgr.list_conflicts()
            if conflicts:
                self.push_screen(
                    MergeConflictModal(self._selected, conflicts),
                    self._on_conflict_action,
                )
                return
            # No conflicts left but status is stale — try to complete.
            result = self.session_mgr.complete_merge(self._selected)
            if result.success:
                self.notify(f"Merge of '{self._selected}' completed")
                return
        self.push_screen(
            ConfirmModal(f"Merge '{self._selected}' into base branch?"),
            self._on_merge_confirm,
        )

    def _on_merge_confirm(self, confirmed: bool) -> None:
        if not confirmed or not self._selected:
            return
        result = self.session_mgr.merge(self._selected)
        if result.success:
            self.notify(f"Merged '{self._selected}' into base")
            return
        if result.conflicts:
            # Conflict — open the resolution modal. The workspace status is
            # already MERGE_CONFLICT (set by SessionManager.merge), so it's
            # pushed to the front of the attention list automatically.
            self.push_screen(
                MergeConflictModal(self._selected, result.conflicts),
                self._on_conflict_action,
            )
            return
        # Pre-flight failure (dirty repo, etc.) — just toast.
        self.notify(result.message, severity="warning", timeout=8)

    def _on_conflict_action(self, action: str | None) -> None:
        """Dispatch the user's choice from MergeConflictModal."""
        if not self._selected or action is None:
            return
        name = self._selected
        if action == MergeConflictAction.ABORT:
            result = self.session_mgr.abort_merge(name)
            if result.success:
                self.notify(f"Aborted merge of '{name}' — main repo restored")
            else:
                self.notify(result.message, severity="error")
            return
        if action == MergeConflictAction.OPEN_EDITOR:
            self._open_conflicts_in_editor(name)
            return
        if action == MergeConflictAction.COMPLETE:
            result = self.session_mgr.complete_merge(name)
            if result.success:
                self.notify(f"Merge of '{name}' completed")
            elif result.conflicts:
                # Still has markers — reopen the modal.
                self.notify(
                    f"{len(result.conflicts)} file(s) still conflicted",
                    severity="warning",
                )
                self.push_screen(
                    MergeConflictModal(name, result.conflicts),
                    self._on_conflict_action,
                )
            else:
                self.notify(result.message, severity="error")

    def _open_conflicts_in_editor(self, name: str) -> None:
        """Spawn $EDITOR with the conflicted files, then reopen the modal."""
        import os
        import shutil
        import subprocess

        conflicts = self.session_mgr.worktree_mgr.list_conflicts()
        if not conflicts:
            self.notify("No conflicts to open", severity="warning")
            return
        editor = os.environ.get("EDITOR") or shutil.which("nano") or shutil.which("vi")
        if not editor:
            self.notify(
                "No editor found. Set $EDITOR or install nano/vi.",
                severity="error",
            )
            return
        repo = self.session_mgr.worktree_mgr.repo_path
        paths = [str(repo / f) for f in conflicts]
        # Suspend the TUI so the editor takes over the terminal.
        with self.suspend():
            try:
                subprocess.run([editor, *paths])
            except Exception as e:
                self.notify(f"Editor failed: {e}", severity="error")
                return
        # Re-list conflicts after the editor closes — user may have resolved some.
        remaining = self.session_mgr.worktree_mgr.list_conflicts()
        if remaining:
            self.push_screen(
                MergeConflictModal(name, remaining),
                self._on_conflict_action,
            )
        else:
            # All resolved → offer to complete.
            self.notify("All conflicts resolved — completing merge…")
            result = self.session_mgr.complete_merge(name)
            if result.success:
                self.notify(f"Merge of '{name}' completed")
            else:
                self.notify(result.message, severity="error")

    def action_remove_workspace(self) -> None:
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        self.push_screen(
            ConfirmModal(f"Remove workspace '{self._selected}'? This deletes the worktree and branch."),
            self._on_remove_confirm,
        )

    @work
    async def _on_remove_confirm(self, confirmed: bool) -> None:
        if not confirmed or not self._selected:
            return
        name = self._selected
        try:
            await self.session_mgr.remove_workspace(name, force=True)
            self._selected = None
            self._refresh_workspace_list()
            sv = self.query_one(SessionView)
            sv.workspace = None
            self.notify(f"Removed workspace '{name}'")
        except Exception as e:
            self.notify(f"Failed to remove: {e}", severity="error")

    def action_add_todo(self) -> None:
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        self.push_screen(
            InputModal("Todo item:", placeholder="Write tests for auth module"),
            self._on_add_todo,
        )

    def _on_add_todo(self, text: str) -> None:
        if not text or not self._selected:
            return
        ws = self.session_mgr.workspaces.get(self._selected)
        if ws:
            ws.todos.append({"text": text, "done": False})
            self.notify(f"Todo added: {text}")
            self._refresh_session_view()

    def action_help(self) -> None:
        self.push_screen(HelpScreen())

    @work
    async def action_rebuild_cache(self) -> None:
        cache_paths = list(self.repo_config.cache_paths)
        if not cache_paths:
            self.notify(
                "No cache_paths configured. Edit conductor.json to add entries "
                "like 'node_modules' or '.venv'.",
                severity="warning",
            )
            return
        self.notify("Rebuilding dependency cache...")
        try:
            loop = asyncio.get_event_loop()
            warmed = await loop.run_in_executor(
                None, self.worktree_mgr.rebuild_cache, cache_paths
            )
            self.notify(
                f"Rebuilt cache ({len(warmed)} path{'s' if len(warmed) != 1 else ''}): "
                + ", ".join(warmed) if warmed else "Rebuilt cache (no paths found in repo)",
                severity="information",
            )
        except Exception as e:
            self.notify(f"Cache rebuild failed: {e}", severity="error")

    # ── Project picker & GitHub stats ──────────────────────────────────

    @work
    async def action_open_project(self) -> None:
        result: Path | None = await self.push_screen_wait(
            ProjectPickerModal(start=self.repo_path.parent)
        )
        if result is None:
            return
        if not (result / ".git").exists():
            self.notify(f"{result} is not a git repository", severity="error")
            return
        self.repo_path = result.resolve()
        repo_name = self.repo_path.name
        self.repo_config = self.config.repos.get(
            repo_name, RepoConfig(path=str(self.repo_path), default_branch="main")
        )
        self.worktree_mgr = WorktreeManager(self.repo_path, self.repo_config)
        self.session_mgr = SessionManager(self.worktree_mgr, self.config)
        self._selected = None
        self._refresh_workspace_list()
        self._update_status_line()
        self._load_github_stats()
        self.notify(f"Opened {self.repo_path}", severity="information")

    @work
    async def _load_github_stats(self) -> None:
        try:
            bar = self.query_one("#gh-bar", Static)
        except Exception:
            return
        bar.update("  [dim]Loading GitHub stats…[/]")
        stats = await fetch_stats(self.repo_path)
        self._gh_stats = stats
        bar.update(stats.render())

    # ── Parallel-session popup ─────────────────────────────────────────

    @work
    async def action_new_session_popup(self) -> None:
        cfg: NewSessionConfig | None = await self.push_screen_wait(
            NewSessionModal(default_base=self.repo_config.default_branch or "main")
        )
        if cfg is None:
            return
        try:
            ws = await self.session_mgr.create_workspace(
                cfg.name,
                base_branch=cfg.base_branch,
                prompt=cfg.prompt,
            )
        except Exception as e:
            self.notify(f"Couldn't create workspace: {e}", severity="error")
            return
        self._selected = ws.branch
        self._refresh_workspace_list()
        self._refresh_session_view()
        # If prompt was supplied, kick off a headless run so the user sees
        # output immediately. The `Interactive` switch instead opens an
        # external terminal — useful for ad-hoc poking around.
        if cfg.prompt:
            try:
                await self.session_mgr.launch(ws.name, cfg.prompt)
                self.notify(
                    f"Created '{ws.name}' and started headless run",
                    severity="information",
                )
            except Exception as e:
                self.notify(f"Created workspace but launch failed: {e}", severity="error")
        elif cfg.interactive:
            self.action_launch_interactive()
            self.notify(f"Created '{ws.name}' and launched external terminal", severity="information")
        else:
            self.notify(f"Created workspace {ws.name}", severity="information")

    # ── Button handlers ────────────────────────────────────────────────

    @on(Button.Pressed, "#btn-new")
    def _btn_new(self) -> None:
        self.action_new_session_popup()

    @on(Button.Pressed, "#btn-start")
    def _btn_start(self) -> None:
        # Same UX as the `r` binding — focus / submit the inline prompt bar.
        self.action_run_headless()

    @on(Button.Pressed, "#btn-stop")
    def _btn_stop(self) -> None:
        self.action_stop_session()

    @on(Button.Pressed, "#btn-open")
    def _btn_open(self) -> None:
        self.action_open_project()

    # ── Attention-banner handlers ──────────────────────────────────────

    @on(Button.Pressed, "#att-switch")
    def _att_switch(self) -> None:
        self.action_take_me_there()

    def action_mute_all_idle(self) -> None:
        """Mute every workspace that is currently IDLE and unmuted."""
        from .bulk import select_idle_unmuted

        targets = select_idle_unmuted(self.session_mgr.workspaces.values())
        if not targets:
            self.notify("No idle workspaces to mute")
            return
        for name in targets:
            self.session_mgr.toggle_mute(name)
        self._refresh_workspace_list()
        self.notify(f"Muted {len(targets)} idle workspace(s)")

    def action_yank_prompt(self) -> None:
        """Copy the selected workspace's prompt to the system clipboard."""
        ws = self.session_mgr.workspaces.get(self._selected)
        if ws is None:
            self.notify("Select a workspace first", severity="warning")
            return
        prompt = (ws.prompt or "").strip()
        if not prompt:
            self.notify("No prompt to copy on this workspace", severity="warning")
            return
        self._yank(prompt, label=f"prompt ({len(prompt)} chars)")

    def action_yank_branch(self) -> None:
        ws = self.session_mgr.workspaces.get(self._selected)
        if ws is None:
            self.notify("Select a workspace first", severity="warning")
            return
        self._yank(ws.branch, label=f"branch '{ws.branch}'")

    def action_open_in_file_manager(self) -> None:
        from .opener import open_in_file_manager

        ws = self.session_mgr.workspaces.get(self._selected)
        if ws is None:
            self.notify("Select a workspace first", severity="warning")
            return
        if open_in_file_manager(ws.worktree_path):
            self.notify(f"Opened {ws.worktree_path}")
        else:
            self.notify("No file manager launcher found (xdg-open, gio)", severity="error")

    def action_yank_path(self) -> None:
        ws = self.session_mgr.workspaces.get(self._selected)
        if ws is None:
            self.notify("Select a workspace first", severity="warning")
            return
        self._yank(str(ws.worktree_path), label="worktree path")

    def _yank(self, text: str, label: str) -> None:
        from .clipboard import copy_to_clipboard

        if copy_to_clipboard(text):
            self.notify(f"Copied {label}")
        else:
            self.notify(
                "No clipboard tool found (install wl-clipboard or xclip)",
                severity="error",
            )

    def action_quick_switch(self) -> None:
        """Ctrl-K command palette: filter workspaces and jump to one."""
        items = [
            (ws.name, ws.branch) for ws in self.session_mgr.workspaces.values()
        ]
        if not items:
            return

        def _on_pick(name: str | None) -> None:
            if name and name in self.session_mgr.workspaces:
                self.on_workspace_selected(WorkspaceSelected(name))
                self._refresh_workspace_list()

        self.push_screen(QuickSwitchModal(items), _on_pick)

    def action_take_me_there(self) -> None:
        """Jump to the highest-attention workspace, or create one if none qualify.

        - If a high-attention target exists: select it, scroll the sidebar to
          it, focus the embedded terminal if running.
        - If a target is AWAITING_INPUT: also focus the embedded REPL so the
          user can immediately type a response.
        - If nothing needs attention: open the New Workspace modal so the
          user can parallelize another session.
        """
        if self._banner_target:
            target = self._banner_target
            self.on_workspace_selected(WorkspaceSelected(target))
            self._refresh_workspace_list()
            # If the target has a live embedded REPL, focus it so the user
            # can immediately type — that's the whole point of "take me there".
            try:
                sv = self.query_one(SessionView)
                sv.focus_terminal()
            except Exception:
                pass
            self._update_attention_banner()
            return
        # No workspace needs attention — offer to create another.
        self.action_new_workspace()

    @on(Button.Pressed, "#att-bypass")
    def _att_bypass(self) -> None:
        if not self._banner_target:
            return
        ws = self.session_mgr.workspaces.get(self._banner_target)
        if not ws:
            return
        # Switch to that workspace and re-launch with bypass.
        self.on_workspace_selected(WorkspaceSelected(ws.branch))
        if not ws.prompt:
            self.notify(
                f"{ws.name}: no prompt to resume — type one in the prompt bar",
                severity="warning",
            )
            return
        self._launch_bypass(ws.branch, ws.prompt)

    @work
    async def _launch_bypass(self, name: str, prompt: str) -> None:
        try:
            await self.session_mgr.launch(name, prompt, bypass_permissions=True)
            self.notify(f"Resumed {name} with --dangerously-skip-permissions")
        except Exception as e:
            self.notify(f"Resume failed: {e}", severity="error")

    @on(Button.Pressed, "#att-dismiss")
    def _att_dismiss(self) -> None:
        if self._banner_target:
            self._banner_dismissed.add(self._banner_target)
            self._update_attention_banner()

    # ── Mute & mark-awaiting ───────────────────────────────────────────

    def action_toggle_mute(self) -> None:
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        new = self.session_mgr.toggle_mute(self._selected)
        if new is None:
            return
        self.notify(f"{self._selected} {'muted' if new else 'unmuted'}")
        # Clear it from dismissed (so unmute re-surfaces if attention rises).
        self._banner_dismissed.discard(self._selected)
        self._refresh_workspace_list()
        self._update_attention_banner()

    def action_mark_awaiting(self) -> None:
        """Manually mark the selected workspace as AWAITING_INPUT (escape hatch
        when the auto-detection misses a stuck session)."""
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        ws = self.session_mgr.workspaces.get(self._selected)
        if not ws:
            return
        self.session_mgr._set_status(ws, SessionStatus.AWAITING_INPUT)
        self.notify(f"{self._selected} marked AWAITING_INPUT")
        self._refresh_workspace_list()
        self._update_attention_banner()
