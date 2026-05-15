"""Open a path in the desktop file manager (xdg-open / gio open)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


_CANDIDATES = [
    ("xdg-open", ["xdg-open"]),
    ("gio", ["gio", "open"]),
    ("gnome-open", ["gnome-open"]),
]


def open_in_file_manager(path: Path) -> bool:
    """Spawn an OS-level file manager pointing at `path`.

    Returns True if a launcher was found and started (we don't wait for it).
    """
    for binary, cmd in _CANDIDATES:
        if shutil.which(binary) is None:
            continue
        try:
            subprocess.Popen(
                [*cmd, str(path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except OSError:
            continue
    return False
