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
from .widgets.modals import NewSessionConfig, NewSessionModal, ProjectPickerModal
from .widgets.session_view import SessionView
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

    #prompt-bar {
        height: 3;
        padding: 0 1;
        background: $surface;
        border-bottom: tall $primary-background;
    }

    #prompt-label {
        width: auto;
        content-align: left middle;
        height: 3;
    }

    #prompt-input {
        width: 1fr;
        margin: 0 1;
    }

    #prompt-run-btn {
        min-width: 10;
    }
    """

    BINDINGS = [
        Binding("n", "new_workspace", "New", priority=True),
        Binding("l", "launch_interactive", "Launch", priority=True),
        Binding("r", "run_headless", "Run", priority=True),
        Binding("s", "stop_session", "Stop", priority=True),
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
        Binding("question_mark", "help", "Help", priority=True),
        Binding("q", "quit", "Quit"),
    ]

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

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("  [dim]Loading GitHub stats…[/]", markup=True, id="gh-bar")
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

    def _start_refresh_timer(self) -> None:
        self.set_interval(2.0, self._periodic_refresh)

    def _periodic_refresh(self) -> None:
        self._refresh_workspace_list()
        if self._selected:
            self._refresh_session_view()
        self._update_status_line()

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
        """Focus the inline prompt bar (or submit it if already filled)."""
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        try:
            sv = self.query_one(SessionView)
        except Exception:
            return
        if not sv.submit_prompt_if_filled():
            sv.focus_prompt()

    @on(SessionView.RunPromptRequested)
    def _on_inline_prompt(self, event: SessionView.RunPromptRequested) -> None:
        """Inline prompt bar submitted — launch headless run."""
        self._launch_headless(event.workspace_name, event.prompt)

    @on(SessionView.StopRequested)
    def _on_inline_stop(self, event: SessionView.StopRequested) -> None:
        """Inline Stop button pressed — stop the session."""
        self._selected = event.workspace_name
        self.action_stop_session()

    @work
    async def _launch_headless(self, name: str, prompt: str) -> None:
        try:
            await self.session_mgr.launch(name, prompt)
            self.notify(f"Started '{name}' — output streaming in Output tab")
        except Exception as e:
            self.notify(f"Failed: {e}", severity="error")

    def action_stop_session(self) -> None:
        if not self._selected:
            self.notify("Select a workspace first", severity="warning")
            return
        self._do_stop()

    @work
    async def _do_stop(self) -> None:
        if self._selected:
            await self.session_mgr.stop(self._selected)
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
        self.push_screen(
            ConfirmModal(f"Merge '{self._selected}' into base branch?"),
            self._on_merge_confirm,
        )

    def _on_merge_confirm(self, confirmed: bool) -> None:
        if not confirmed or not self._selected:
            return
        result = self.session_mgr.merge(self._selected)
        if "conflict" in result.lower():
            self.notify(f"Merge conflict: {result}", severity="error")
        else:
            self.notify(f"Merged '{self._selected}' successfully")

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
