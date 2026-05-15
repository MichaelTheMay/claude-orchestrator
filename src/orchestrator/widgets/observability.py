"""Live observability panel for the Output tab.

Renders next to the embedded TermView and surfaces metrics that aren't
visible from the terminal stream itself:
- PTY status / uptime / idle time / I/O volume
- Token & cost totals (from TokenLedger)
- Git diff stats (files / +/-)
- Workspace progress (todos done/total, checkpoints)
"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

from rich.text import Text
from textual.app import ComposeResult
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Static

from ..models import SessionStatus, Workspace


def _fmt_duration(seconds: float) -> str:
    if seconds < 1:
        return "0s"
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60}s"
    h = seconds // 3600
    m = (seconds % 3600) // 60
    return f"{h}h {m}m"


def _fmt_bytes(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.2f} MB"


def _git_diff_stats(worktree: Path) -> tuple[int, int, int]:
    """Return (files_changed, insertions, deletions) for the worktree."""
    try:
        out = subprocess.run(
            ["git", "-C", str(worktree), "diff", "--shortstat", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return (0, 0, 0)
    text = out.stdout.strip()
    if not text:
        return (0, 0, 0)
    # Example: " 3 files changed, 42 insertions(+), 9 deletions(-)"
    files = ins = dels = 0
    for token in text.split(","):
        token = token.strip()
        if "file" in token:
            files = int(token.split()[0])
        elif "insertion" in token:
            ins = int(token.split()[0])
        elif "deletion" in token:
            dels = int(token.split()[0])
    return (files, ins, dels)


class ObservabilityPanel(Widget):
    """Right-hand metrics column shown alongside the embedded TermView."""

    DEFAULT_CSS = """
    ObservabilityPanel {
        width: 32;
        min-width: 28;
        height: 1fr;
        border-left: solid $primary 30%;
        padding: 0 1;
        background: $panel;
    }

    ObservabilityPanel > Static {
        margin-bottom: 1;
    }
    """

    tick: reactive[int] = reactive(0)

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self._workspace: Workspace | None = None
        self._term = None  # set by SessionView each refresh
        self._cached_diff: tuple[int, int, int] = (0, 0, 0)
        self._last_diff_at: float = 0.0

    def bind(self, workspace: Workspace | None, term) -> None:
        """Called by SessionView to point the panel at the active session."""
        self._workspace = workspace
        self._term = term

    def on_mount(self) -> None:
        # Refresh ~1Hz — cheap, only re-renders a few Static widgets.
        self.set_interval(1.0, self._refresh)

    def _refresh(self) -> None:
        self.tick += 1
        try:
            self.query_one("#obs-body", Static).update(self._render_body())
        except Exception:
            pass

    def compose(self) -> ComposeResult:
        yield Static(" [bold]OBSERVABILITY[/]", markup=True, id="obs-header")
        yield Static(self._render_body(), markup=True, id="obs-body")

    # ── Rendering ──────────────────────────────────────────────────────

    def _render_body(self) -> str:
        ws = self._workspace
        if ws is None:
            return "[dim]No workspace selected.[/]"

        lines: list[str] = []
        lines.append(self._section_session(ws))
        lines.append("")
        lines.append(self._section_pty())
        lines.append("")
        lines.append(self._section_tokens(ws))
        lines.append("")
        lines.append(self._section_git(ws))
        lines.append("")
        lines.append(self._section_workspace(ws))
        return "\n".join(lines)

    def _section_session(self, ws: Workspace) -> str:
        status_styles = {
            SessionStatus.IDLE: ("dim", "IDLE"),
            SessionStatus.RUNNING: ("green", "RUNNING"),
            SessionStatus.PAUSED: ("yellow", "PAUSED"),
            SessionStatus.DONE: ("cyan", "DONE"),
            SessionStatus.ERROR: ("red", "ERROR"),
            SessionStatus.AWAITING_INPUT: ("bold magenta", "AWAITING INPUT"),
            SessionStatus.MERGE_CONFLICT: ("bold red", "MERGE CONFLICT"),
        }
        color, label = status_styles.get(ws.status, ("white", ws.status.value.upper()))
        muted = "  [dim]🔇[/]" if getattr(ws, "muted", False) else ""
        return (
            f"[bold]session[/]\n"
            f"  status   [{color}]{label}[/]{muted}\n"
            f"  branch   {ws.branch}\n"
            f"  age      {ws.age}"
        )

    def _section_pty(self) -> str:
        term = self._term
        if term is None:
            return "[bold]terminal[/]\n  [dim]not started[/]"
        m = term.metrics()
        if not m["running"]:
            return "[bold]terminal[/]\n  [dim]stopped[/]"
        idle = m["idle_s"]
        idle_color = "green" if idle < 5 else ("yellow" if idle < 30 else "red")
        return (
            f"[bold]terminal[/]\n"
            f"  pid      {m['pid']}\n"
            f"  uptime   {_fmt_duration(m['uptime_s'])}\n"
            f"  idle     [{idle_color}]{_fmt_duration(idle)}[/]\n"
            f"  size     {m['cols']}×{m['rows']}\n"
            f"  rx       {_fmt_bytes(m['bytes_in'])}  ({m['reads']} reads)\n"
            f"  tx       {_fmt_bytes(m['bytes_out'])}"
        )

    def _section_tokens(self, ws: Workspace) -> str:
        try:
            telemetry = self.app.session_mgr.telemetry  # type: ignore[attr-defined]
        except Exception:
            return "[bold]tokens[/]\n  [dim]unavailable[/]"
        s = telemetry.workspace_stats(ws.branch)
        totals = telemetry.all_time_totals()
        total_tok = s.input_tokens + s.output_tokens + s.cache_read_tokens + s.cache_creation_tokens
        if total_tok == 0:
            return (
                f"[bold]tokens[/]\n"
                f"  [dim]no headless usage yet[/]\n"
                f"  all-time ${totals.usd_cost:.2f}"
            )
        return (
            f"[bold]tokens[/]\n"
            f"  in       {s.input_tokens:,}\n"
            f"  out      {s.output_tokens:,}\n"
            f"  cached   {s.cache_read_tokens:,}\n"
            f"  cost     [bold]${s.usd_cost:.2f}[/]\n"
            f"  all-time ${totals.usd_cost:.2f}"
        )

    def _section_git(self, ws: Workspace) -> str:
        # Cache diff results for 3 seconds — git diff is cheap but not free.
        now = time.monotonic()
        if now - self._last_diff_at > 3.0:
            try:
                self._cached_diff = _git_diff_stats(Path(ws.worktree_path))
            except Exception:
                self._cached_diff = (0, 0, 0)
            self._last_diff_at = now
        files, ins, dels = self._cached_diff
        if files == 0 and ins == 0 and dels == 0:
            return "[bold]git[/]\n  [dim]clean[/]"
        return (
            f"[bold]git[/]\n"
            f"  files    {files}\n"
            f"  [green]+{ins}[/]  [red]-{dels}[/]"
        )

    def _section_workspace(self, ws: Workspace) -> str:
        todos = ws.todos or []
        done = sum(1 for t in todos if t.get("done"))
        cps = len(ws.checkpoints or [])
        events_n = len(getattr(ws, "events", []) or [])
        return (
            f"[bold]progress[/]\n"
            f"  todos    {done}/{len(todos)}\n"
            f"  ckpts    {cps}\n"
            f"  events   {events_n}"
        )
