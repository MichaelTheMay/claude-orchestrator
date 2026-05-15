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
import time
from pathlib import Path
from typing import Callable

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
        tmux_session: str | None = None,
        **kw,
    ) -> None:
        super().__init__(**kw)
        self._cwd = cwd
        self._command = list(command) if command else ["claude"]
        self._cols = cols
        self._rows = rows
        # If set, the PTY will attach to (or create) this tmux session,
        # making the claude REPL survive conductor restarts.
        self._tmux_session = tmux_session
        # HistoryScreen gives us scrollback.
        self._screen = pyte.HistoryScreen(cols, rows, history=scrollback, ratio=0.5)
        self._screen.set_mode(pyte.modes.LNM)
        self._stream = pyte.ByteStream(self._screen)
        self._pid: int | None = None
        self._fd: int | None = None
        self._reader_task: asyncio.Task | None = None
        self._pty_running = False
        # Observability counters.
        self._started_at: float | None = None
        self._last_output_at: float | None = None
        self._bytes_in: int = 0
        self._bytes_out: int = 0
        self._reads: int = 0
        # Prompt-state detection: fires "running" / "awaiting_input" / "idle"
        # so the SessionManager can flip workspace status (which in turn drives
        # the attention banner, terminal bell, and desktop notification).
        self._state_callback: Callable[[str], None] | None = None
        self._last_state: str | None = None
        # Tracks the last user keystroke — used to suppress AWAITING_INPUT
        # for a brief window after the user types (avoids spurious flips).
        self._last_input_at: float = 0.0

    # ── Lifecycle ──────────────────────────────────────────────────────

    def start(self) -> None:
        if self._pty_running:
            return

        # If we're using a tmux session, make sure it's alive before forking
        # the PTY. The child will exec `tmux attach-session` instead of claude
        # directly, so the claude REPL survives conductor restarts.
        exec_cmd = self._command
        if self._tmux_session is not None:
            from .. import tmux as tmux_mod
            try:
                tmux_mod.ensure_session(
                    name=self._tmux_session,
                    command=self._command,
                    cwd=self._cwd,
                    cols=self._cols,
                    rows=self._rows,
                )
            except Exception as exc:
                self._screen.write_process_input(
                    f"\r\n[term] tmux ensure_session failed: {exc}\r\n".encode()
                )
                return
            exec_cmd = tmux_mod.attach_command(self._tmux_session)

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
                os.execvpe(exec_cmd[0], exec_cmd, env)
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
        self._started_at = time.monotonic()
        self._last_output_at = self._started_at

    def stop(self, kill: bool = False) -> None:
        """Detach from the PTY. Under tmux, the underlying session keeps
        running (claude is preserved); call `kill_tmux_session()` to truly
        end the claude process.
        """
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

    def kill_tmux_session(self) -> bool:
        """Terminate the underlying tmux session (and the claude child).

        No-op if this TermView isn't tmux-backed.
        """
        if self._tmux_session is None:
            return False
        from .. import tmux as tmux_mod
        return tmux_mod.kill_session(self._tmux_session)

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
        self._bytes_in += len(data)
        self._reads += 1
        self._last_output_at = time.monotonic()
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
            self._bytes_out += len(data)
            self._last_input_at = time.monotonic()
        except OSError:
            pass

    # ── Prompt-state detection ─────────────────────────────────────────

    def set_state_callback(self, cb: Callable[[str], None]) -> None:
        """Register a callback that receives prompt-state transitions:
        "running" (claude actively producing output),
        "awaiting_input" (claude paused waiting for the user — permission
        prompt or idle REPL), or
        "idle" (PTY has exited).
        """
        self._state_callback = cb

    def on_mount(self) -> None:
        # Poll the prompt state ~2Hz. Cheap: just reads two counters and a
        # screen tail. Avoids relying on PTY-output edges, which miss
        # "no-output-since-N-seconds" transitions.
        self.set_interval(0.5, self._poll_prompt_state)

    # Keywords that strongly indicate claude is blocked on a user decision.
    _PERMISSION_KEYWORDS = (
        "do you want to proceed",
        "do you want me to",
        "(y/n)",
        "(y/n/a)",
        "[y/n]",
        "press enter",
        "would you like to",
        "approve this",
        "allow this",
        "continue?",
    )

    def _poll_prompt_state(self) -> None:
        new_state = self._detect_prompt_state()
        if new_state == self._last_state:
            return
        self._last_state = new_state
        cb = self._state_callback
        if cb is not None:
            try:
                cb(new_state)
            except Exception:
                pass

    def _detect_prompt_state(self) -> str:
        if not self._pty_running:
            return "idle"
        now = time.monotonic()
        # If the user just typed, give claude a moment to respond before
        # deciding we're still awaiting input.
        since_input = now - self._last_input_at if self._last_input_at else 1e9
        if since_input < 1.5:
            return "running"
        idle_for = now - (self._last_output_at or now)
        # Inspect the visible buffer tail for explicit permission prompts —
        # these fire AWAITING_INPUT immediately regardless of idle time.
        try:
            tail = "\n".join(self._screen.display[-15:]).lower()
        except Exception:
            tail = ""
        if any(kw in tail for kw in self._PERMISSION_KEYWORDS):
            return "awaiting_input"
        # Recent PTY output → claude is actively responding.
        if idle_for < 2.0:
            return "running"
        # PTY alive but quiet for >2s → claude REPL is sitting at the prompt.
        return "awaiting_input"

    # ── Observability accessors ────────────────────────────────────────

    def metrics(self) -> dict:
        """Snapshot of session metrics for the observability panel."""
        now = time.monotonic()
        uptime = (now - self._started_at) if self._started_at else 0.0
        idle = (now - self._last_output_at) if self._last_output_at else 0.0
        return {
            "running": self._pty_running,
            "pid": self._pid,
            "uptime_s": uptime,
            "idle_s": idle,
            "bytes_in": self._bytes_in,
            "bytes_out": self._bytes_out,
            "reads": self._reads,
            "cols": self._cols,
            "rows": self._rows,
        }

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

    # When focused with the PTY running, this widget grabs *all* keys so that
    # app-level single-letter bindings (n, r, s, d, …) don't steal input from
    # the embedded claude REPL. The user can release the grab with ctrl+b
    # (tmux-style) — see `on_key` below.
    _GRAB_RELEASE = "ctrl+b"

    async def on_key(self, event: events.Key) -> None:
        if not self._pty_running:
            return

        # Escape hatch: ctrl+b releases focus to the app so global bindings work.
        if event.key == self._GRAB_RELEASE:
            event.stop()
            event.prevent_default()
            try:
                self.screen.focus_next()
            except Exception:
                pass
            return

        forwarded = self._forward_key(event)

        # ALWAYS consume the key when the PTY is running and we have focus —
        # both stop() (halt bubbling) and prevent_default() (skip app bindings).
        # Without prevent_default(), Textual still runs BINDINGS after on_key.
        event.stop()
        event.prevent_default()
        if not forwarded:
            # Unknown key — silently drop it rather than letting it leak.
            return

    def _forward_key(self, event: events.Key) -> bool:
        """Write the key to the PTY. Returns True if the key was recognized."""
        if event.key in _KEY_SEQUENCES:
            self._write(_KEY_SEQUENCES[event.key].encode())
            return True
        if event.key == "enter":
            self._write(b"\r")
            return True
        if event.key in ("backspace", "ctrl+h"):
            self._write(b"\x7f")
            return True
        if event.key == "tab":
            self._write(b"\t")
            return True
        if event.key == "escape":
            self._write(b"\x1b")
            return True
        if event.key == "space":
            self._write(b" ")
            return True
        # ctrl+<letter> → 0x01..0x1a
        if event.key.startswith("ctrl+") and len(event.key) == 6:
            ch = event.key[5]
            if "a" <= ch <= "z":
                self._write(bytes([ord(ch) - ord("a") + 1]))
                return True
        # Printable character.
        if event.character and event.character.isprintable():
            self._write(event.character.encode("utf-8"))
            return True
        return False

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
        # Underline / strikethrough on whitespace render as a horizontal bar
        # across the whole cell, which makes claude's UI look like every row
        # is underlined whenever an SGR-4 attribute leaks onto trailing
        # padding spaces. Suppress those attributes on blank cells.
        is_blank = (cell.data or " ") == " "
        kwargs = {}
        if cell.bold:
            kwargs["bold"] = True
        if cell.italics:
            kwargs["italic"] = True
        if cell.underscore and not is_blank:
            kwargs["underline"] = True
        if cell.strikethrough and not is_blank:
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
