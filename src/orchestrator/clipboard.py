"""System clipboard helper.

Tries Wayland (`wl-copy`) then X11 (`xclip`, `xsel`) — first available wins.
Returns False if none are present so callers can show a useful error.
"""
from __future__ import annotations

import shutil
import subprocess


_CANDIDATES: list[tuple[str, list[str]]] = [
    ("wl-copy", ["wl-copy"]),
    ("xclip", ["xclip", "-selection", "clipboard"]),
    ("xsel", ["xsel", "-b", "-i"]),
]


def copy_to_clipboard(text: str) -> bool:
    """Pipe `text` into the first available clipboard tool.

    Returns True if a tool ran and exited 0, else False.
    """
    for binary, cmd in _CANDIDATES:
        if shutil.which(binary) is None:
            continue
        try:
            proc = subprocess.run(
                cmd,
                input=text.encode("utf-8"),
                check=False,
                capture_output=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if proc.returncode == 0:
            return True
    return False
