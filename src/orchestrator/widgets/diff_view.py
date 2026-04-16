"""Diff viewer widget."""
from __future__ import annotations

from textual.app import ComposeResult
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Label, RichLog, Static


class DiffView(Widget):
    """Displays a syntax-highlighted diff."""

    diff_text: reactive[str] = reactive("", recompose=True)
    title: reactive[str] = reactive("Diff")

    def compose(self) -> ComposeResult:
        yield Label(f" {self.title} ", id="diff-header")
        if not self.diff_text:
            yield Static("  [dim]No changes.[/]", markup=True)
        else:
            log = RichLog(id="diff-log", wrap=False, highlight=True, max_lines=10000)
            yield log

    def on_mount(self) -> None:
        self._render_diff()

    def watch_diff_text(self, value: str) -> None:
        self._render_diff()

    def _render_diff(self) -> None:
        if not self.diff_text:
            return
        try:
            log = self.query_one("#diff-log", RichLog)
        except Exception:
            return

        for line in self.diff_text.split("\n"):
            if line.startswith("+") and not line.startswith("+++"):
                log.write(f"[green]{_escape(line)}[/]")
            elif line.startswith("-") and not line.startswith("---"):
                log.write(f"[red]{_escape(line)}[/]")
            elif line.startswith("@@"):
                log.write(f"[cyan]{_escape(line)}[/]")
            elif line.startswith("diff "):
                log.write(f"[bold yellow]{_escape(line)}[/]")
            else:
                log.write(_escape(line))


def _escape(text: str) -> str:
    """Escape Rich markup characters in diff content."""
    return text.replace("[", "\\[")
