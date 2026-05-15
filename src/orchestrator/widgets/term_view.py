"""Embedded terminal widget — true VT100 emulation via pyte.

Spawns a child process under a pty and emulates a terminal so full-screen
TUIs like the claude REPL render correctly inside the Textual app: alt
screen, cursor positioning, colors, line wrapping, scroll regions.

Bidirectional: keys typed in this widget are forwarded to the child PTY,
exactly like running claude in your host terminal.
"""
from __future__ import annotations

import asyncio
import errno
import fcntl
import os
import pty
import select
import signal
import struct
import termios
from pathlib import Path

import pyte
from rich.style import Style
from rich.text import Text
from textual import events
from textual.reactive import reactive
from textual.widget import Widget


# Map standard ANSI colour names (pyte returns these as strings) to Rich
# 256-color indices for stable rendering across terminals.
_ANSI_NAMES = {
    "black": "color(0)",
    "red": "color(1)",
    "green": "color(2)",
    "brown": "color(3)",
    "blue": "color(4)",
    "magenta": "color(5)",
    "cyan": "color(6)",
    "white": "color(7)",
    "default": "default",
}


def _resolve_color(value: str) -> str:
    """Translate a pyte colour value to a Rich-compatible spec."""
    if not value:
        return "default"
    if value in _ANSI_NAMES:
        return _ANSI_NAMES[value]
    # Hex colour (24-bit), digits (256-color index), or other rich-friendly spec.
    if len(value) == 6:
        return f"#{value}"
    return value


# Control sequences emitted for cursor / function keys.
_KEY_SEQUENCES = {
    "up": "\x1b[A",
    "down": "\x1b[B",
    "right": "\x1b[C",
    "left": "\x1b[D",
    "home": "\x1b[H",
    "end": "\x1b[F",
    "pageup": "\x1b[5~",
    "pagedown": "\x1b[6~",
    "delete": "\x1b[3~",
    "insert": "\x1b[2~",
    "f1": "\x1bOP",
    "f2": "\x1bOQ",
    "f3": "\x1bOR",
    "f4": "\x1bOS",
}


class TermView(Widget, can_focus=True):
    """A pyte-backed terminal that hosts a child PTY process."""

    DEFAULT_CSS = """
    TermView {
        height: 1fr;
        width: 1fr;
        background: $background;
    }
    """

    # When the widget repaints, we re-render the pyte screen into a Rich Text.
    _render_tick: reactive[int] = reactive(0)

    def __init__(
        self,
        cwd: Path | None = None,
        command: list[str] | None = None,
        cols: int = 100,
        rows: int = 30,
        scrollback: int = 4000,
        **kw,
    ) -> None:
        super().__init__(**kw)
        self._cwd = cwd
        self._command = list(command) if command else ["claude"]
        self._cols = cols
        self._rows = rows
        # HistoryScreen gives us scrollback.
        self._screen = pyte.HistoryScreen(cols, rows, history=scrollback, ratio=0.5)
        self._screen.set_mode(pyte.modes.LNM)
        self._stream = pyte.ByteStream(self._screen)
        self._pid: int | None = None
        self._fd: int | None = None
        self._reader_task: asyncio.Task | None = None
        self._pty_running = False

    # ── Lifecycle ──────────────────────────────────────────────────────

    def start(self) -> None:
        if self._pty_running:
            return
        try:
            pid, fd = pty.fork()
        except OSError as exc:
            self._screen.write_process_input(
                f"\r\n[term] failed to fork pty: {exc}\r\n".encode()
            )
            return

        if pid == 0:
            # Child.
            try:
                if self._cwd:
                    os.chdir(str(self._cwd))
                env = os.environ.copy()
                env["TERM"] = "xterm-256color"
                env["COLORTERM"] = "truecolor"
                env["LINES"] = str(self._rows)
                env["COLUMNS"] = str(self._cols)
                os.execvpe(self._command[0], self._command, env)
            except Exception as exc:  # noqa: BLE001
                os.write(2, f"exec failed: {exc}\n".encode())
                os._exit(127)

        # Parent.
        self._pid = pid
        self._fd = fd
        # Non-blocking master.
        flags = fcntl.fcntl(fd, fcntl.F_GETFL)
        fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        self._set_winsize(self._rows, self._cols)
        loop = asyncio.get_event_loop()
        loop.add_reader(fd, self._on_readable)
        self._pty_running = True

    def stop(self, kill: bool = False) -> None:
        if not self._pty_running:
            return
        loop = asyncio.get_event_loop()
        if self._fd is not None:
            try:
                loop.remove_reader(self._fd)
            except Exception:
                pass
        if self._pid:
            try:
                os.kill(self._pid, signal.SIGKILL if kill else signal.SIGTERM)
            except ProcessLookupError:
                pass
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
        self._fd = None
        self._pid = None
        self._pty_running = False

    @property
    def is_pty_running(self) -> bool:
        return self._pty_running

    # ── PTY i/o ────────────────────────────────────────────────────────

    def _on_readable(self) -> None:
        if self._fd is None:
            return
        try:
            data = os.read(self._fd, 4096)
        except OSError as exc:
            if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                return
            # Child exited or pipe closed.
            self._reap_child()
            self._render_tick += 1
            return
        if not data:
            self._reap_child()
            self._render_tick += 1
            return
        try:
            self._stream.feed(data)
        except Exception:
            pass
        # Force a re-render.
        self._render_tick += 1

    def _reap_child(self) -> None:
        loop = asyncio.get_event_loop()
        if self._fd is not None:
            try:
                loop.remove_reader(self._fd)
            except Exception:
                pass
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
        if self._pid:
            try:
                os.waitpid(self._pid, os.WNOHANG)
            except ChildProcessError:
                pass
            self._pid = None
        self._pty_running = False

    def _write(self, data: bytes) -> None:
        if self._fd is None:
            return
        try:
            os.write(self._fd, data)
        except OSError:
            pass

    # ── Sizing ─────────────────────────────────────────────────────────

    def on_resize(self, event: events.Resize) -> None:
        # Use widget's content region as the terminal canvas.
        cols = max(20, event.size.width)
        rows = max(5, event.size.height)
        if cols == self._cols and rows == self._rows:
            return
        self._cols = cols
        self._rows = rows
        self._screen.resize(rows, cols)
        if self._fd is not None:
            self._set_winsize(rows, cols)
        self._render_tick += 1

    def _set_winsize(self, rows: int, cols: int) -> None:
        if self._fd is None:
            return
        try:
            fcntl.ioctl(
                self._fd,
                termios.TIOCSWINSZ,
                struct.pack("HHHH", rows, cols, 0, 0),
            )
        except OSError:
            pass

    # ── Key forwarding ─────────────────────────────────────────────────

    async def on_key(self, event: events.Key) -> None:
        if not self._pty_running:
            return
        # Special keys.
        if event.key in _KEY_SEQUENCES:
            self._write(_KEY_SEQUENCES[event.key].encode())
            event.stop()
            return
        if event.key == "enter":
            self._write(b"\r")
            event.stop()
            return
        if event.key in ("backspace", "ctrl+h"):
            self._write(b"\x7f")
            event.stop()
            return
        if event.key == "tab":
            self._write(b"\t")
            event.stop()
            return
        if event.key == "escape":
            self._write(b"\x1b")
            event.stop()
            return
        if event.key == "space":
            self._write(b" ")
            event.stop()
            return
        # ctrl+<letter> → 0x01..0x1a
        if event.key.startswith("ctrl+") and len(event.key) == 6:
            ch = event.key[5]
            if "a" <= ch <= "z":
                self._write(bytes([ord(ch) - ord("a") + 1]))
                event.stop()
                return
        # Printable character.
        if event.character and event.character.isprintable():
            self._write(event.character.encode("utf-8"))
            event.stop()

    # ── Rendering ──────────────────────────────────────────────────────

    def render(self) -> Text:
        """Render the pyte screen as a styled Rich Text."""
        # `_render_tick` is read so Textual knows to re-render on each tick.
        _ = self._render_tick
        screen = self._screen
        text = Text(no_wrap=True)
        buf = screen.buffer
        for y in range(screen.lines):
            line = buf[y]
            line_runs: list[tuple[str, Style]] = []
            cur_chars: list[str] = []
            cur_style: Style | None = None
            for x in range(screen.columns):
                cell = line[x]
                style = self._cell_style(cell, cursor=(y == screen.cursor.y and x == screen.cursor.x))
                if cur_style is None:
                    cur_style = style
                if style == cur_style:
                    cur_chars.append(cell.data or " ")
                else:
                    line_runs.append(("".join(cur_chars), cur_style))
                    cur_chars = [cell.data or " "]
                    cur_style = style
            if cur_chars:
                line_runs.append(("".join(cur_chars), cur_style or Style()))
            for chunk, style in line_runs:
                text.append(chunk, style=style)
            if y < screen.lines - 1:
                text.append("\n")
        return text

    @staticmethod
    def _cell_style(cell: pyte.screens.Char, cursor: bool = False) -> Style:
        fg = _resolve_color(cell.fg) if cell.fg else "default"
        bg = _resolve_color(cell.bg) if cell.bg else "default"
        if cursor:
            # Invert at cursor cell.
            fg, bg = bg, fg
        kwargs = {}
        if cell.bold:
            kwargs["bold"] = True
        if cell.italics:
            kwargs["italic"] = True
        if cell.underscore:
            kwargs["underline"] = True
        if cell.strikethrough:
            kwargs["strike"] = True
        if cell.reverse:
            fg, bg = bg, fg
        if cell.blink:
            kwargs["blink"] = True
        try:
            return Style(color=fg if fg != "default" else None,
                         bgcolor=bg if bg != "default" else None,
                         **kwargs)
        except Exception:
            return Style()
