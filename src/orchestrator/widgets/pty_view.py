"""Embedded PTY widget for in-TUI interactive subprocesses."""
from __future__ import annotations

import asyncio
import fcntl
import os
import pty
import signal
import struct
import termios
from pathlib import Path

from rich.text import Text
from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import RichLog


# Key → bytes translation table for the Textual key names we care about.
_KEY_BYTES: dict[str, bytes] = {
    "enter": b"\r",
    "return": b"\r",
    "backspace": b"\x7f",
    "tab": b"\t",
    "escape": b"\x1b",
    "up": b"\x1b[A",
    "down": b"\x1b[B",
    "right": b"\x1b[C",
    "left": b"\x1b[D",
    "home": b"\x1b[H",
    "end": b"\x1b[F",
    "pageup": b"\x1b[5~",
    "pagedown": b"\x1b[6~",
    "delete": b"\x1b[3~",
    "space": b" ",
}


class PTYWidget(Widget):
    """A widget that hosts a subprocess inside a PTY and renders its output."""

    DEFAULT_CSS = """
    PTYWidget {
        height: 1fr;
        width: 1fr;
    }
    PTYWidget RichLog {
        height: 1fr;
        background: $surface;
    }
    """

    can_focus = True

    def __init__(
        self,
        cwd: Path,
        command: list[str] | None = None,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self._cwd = Path(cwd)
        self._command = list(command) if command else ["claude"]
        self._pid: int | None = None
        self._master_fd: int | None = None
        self._reader_added: bool = False
        self._log: RichLog | None = None

    def compose(self) -> ComposeResult:
        log = RichLog(
            id="pty-log",
            wrap=False,
            highlight=False,
            markup=False,
            max_lines=10000,
            auto_scroll=True,
        )
        self._log = log
        yield log

    def on_mount(self) -> None:
        try:
            self._spawn()
        except Exception as e:  # pragma: no cover - defensive
            if self._log is not None:
                self._log.write(Text(f"[pty error: {e}]"))
        self.focus()

    def _spawn(self) -> None:
        pid, master_fd = pty.fork()
        if pid == 0:
            # Child process.
            try:
                os.chdir(str(self._cwd))
            except Exception:
                pass
            env = os.environ.copy()
            env.setdefault("TERM", "xterm-256color")
            try:
                os.execvpe(self._command[0], self._command, env)
            except Exception:
                os._exit(127)
        # Parent.
        self._pid = pid
        self._master_fd = master_fd
        # Non-blocking master fd.
        flags = fcntl.fcntl(master_fd, fcntl.F_GETFL)
        fcntl.fcntl(master_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        # Initial winsize from widget size (fallback to 24x80).
        self._resize_pty()
        # Hook into the asyncio loop for readability.
        loop = asyncio.get_event_loop()
        loop.add_reader(master_fd, self._on_readable)
        self._reader_added = True

    def _on_readable(self) -> None:
        if self._master_fd is None:
            return
        try:
            data = os.read(self._master_fd, 4096)
        except (BlockingIOError, InterruptedError):
            return
        except OSError:
            self._teardown(send_signal=False)
            return
        if not data:
            # EOF.
            self._teardown(send_signal=False)
            return
        try:
            text = data.decode("utf-8", errors="replace")
        except Exception:
            text = repr(data)
        if self._log is not None:
            try:
                self._log.write(Text.from_ansi(text))
            except Exception:
                self._log.write(text)

    def _resize_pty(self) -> None:
        if self._master_fd is None:
            return
        try:
            size = self.size
            cols = max(int(size.width), 20)
            rows = max(int(size.height), 5)
        except Exception:
            cols, rows = 80, 24
        try:
            fcntl.ioctl(
                self._master_fd,
                termios.TIOCSWINSZ,
                struct.pack("HHHH", rows, cols, 0, 0),
            )
        except Exception:
            pass

    def on_resize(self, event) -> None:  # noqa: ARG002
        self._resize_pty()

    def on_key(self, event) -> None:
        if self._master_fd is None:
            return
        key = event.key
        data: bytes | None = None

        # Ctrl+letter combinations.
        if key.startswith("ctrl+") and len(key) == 6:
            ch = key[-1].lower()
            if "a" <= ch <= "z":
                data = bytes([ord(ch) - ord("a") + 1])
            elif ch == "@":
                data = b"\x00"
            elif ch == "[":
                data = b"\x1b"
            elif ch == "\\":
                data = b"\x1c"
            elif ch == "]":
                data = b"\x1d"

        if data is None:
            data = _KEY_BYTES.get(key)

        if data is None and event.character:
            ch = event.character
            if ch and (ch.isprintable() or ch in ("\n", "\t")):
                try:
                    data = ch.encode("utf-8")
                except Exception:
                    data = None

        if data is None:
            return

        try:
            os.write(self._master_fd, data)
        except OSError:
            self._teardown(send_signal=False)

        event.stop()
        event.prevent_default()

    def _teardown(self, send_signal: bool = True) -> None:
        fd = self._master_fd
        pid = self._pid
        if self._reader_added and fd is not None:
            try:
                loop = asyncio.get_event_loop()
                loop.remove_reader(fd)
            except Exception:
                pass
            self._reader_added = False
        if fd is not None:
            try:
                os.close(fd)
            except Exception:
                pass
            self._master_fd = None
        if pid is not None:
            if send_signal:
                try:
                    os.kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                except Exception:
                    pass
                # Schedule SIGKILL after 2s if still alive.
                try:
                    loop = asyncio.get_event_loop()
                    loop.call_later(2.0, self._force_kill, pid)
                except Exception:
                    pass
            else:
                # Reap if possible.
                try:
                    os.waitpid(pid, os.WNOHANG)
                except Exception:
                    pass
            self._pid = None
        if self._log is not None:
            try:
                self._log.write(Text("\n[process ended]"))
            except Exception:
                pass

    def _force_kill(self, pid: int) -> None:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        except Exception:
            return
        try:
            os.kill(pid, signal.SIGKILL)
        except Exception:
            pass
        try:
            os.waitpid(pid, os.WNOHANG)
        except Exception:
            pass

    def on_unmount(self) -> None:
        self._teardown(send_signal=True)
