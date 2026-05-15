from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from orchestrator import opener


def _which(present: set[str]):
    return lambda name: f"/usr/bin/{name}" if name in present else None


def test_uses_xdg_open(monkeypatch):
    calls: list[list[str]] = []

    def fake_popen(cmd, **kwargs):
        calls.append(list(cmd))
        return SimpleNamespace(pid=42)

    monkeypatch.setattr(opener.shutil, "which", _which({"xdg-open"}))
    monkeypatch.setattr(opener.subprocess, "Popen", fake_popen)
    assert opener.open_in_file_manager(Path("/tmp/foo")) is True
    assert calls[0] == ["xdg-open", "/tmp/foo"]


def test_falls_back_to_gio(monkeypatch):
    calls: list[list[str]] = []

    def fake_popen(cmd, **kwargs):
        calls.append(list(cmd))
        return SimpleNamespace(pid=1)

    monkeypatch.setattr(opener.shutil, "which", _which({"gio", "gnome-open"}))
    monkeypatch.setattr(opener.subprocess, "Popen", fake_popen)
    assert opener.open_in_file_manager(Path("/tmp")) is True
    assert calls[0] == ["gio", "open", "/tmp"]


def test_nothing_available(monkeypatch):
    monkeypatch.setattr(opener.shutil, "which", _which(set()))
    assert opener.open_in_file_manager(Path("/tmp")) is False


def test_oserror_falls_through(monkeypatch):
    monkeypatch.setattr(opener.shutil, "which", _which({"xdg-open", "gio"}))
    attempts: list[str] = []

    def fake_popen(cmd, **kwargs):
        attempts.append(cmd[0])
        if cmd[0] == "xdg-open":
            raise OSError("boom")
        return SimpleNamespace(pid=2)

    monkeypatch.setattr(opener.subprocess, "Popen", fake_popen)
    assert opener.open_in_file_manager(Path("/tmp")) is True
    assert attempts == ["xdg-open", "gio"]
