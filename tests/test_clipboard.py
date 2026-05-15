from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from orchestrator import clipboard


@pytest.fixture
def calls(monkeypatch):
    """Capture every subprocess.run call made by the clipboard module."""
    captured: list[dict] = []

    def fake_run(cmd, **kwargs):
        captured.append({"cmd": list(cmd), "input": kwargs.get("input", b"")})
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(clipboard.subprocess, "run", fake_run)
    return captured


def _which_factory(available: set[str]):
    return lambda binary: f"/usr/bin/{binary}" if binary in available else None


def test_wayland_preferred(monkeypatch, calls):
    monkeypatch.setattr(clipboard.shutil, "which", _which_factory({"wl-copy", "xclip", "xsel"}))
    assert clipboard.copy_to_clipboard("hello") is True
    assert len(calls) == 1
    assert calls[0]["cmd"] == ["wl-copy"]
    assert calls[0]["input"] == b"hello"


def test_xclip_fallback(monkeypatch, calls):
    monkeypatch.setattr(clipboard.shutil, "which", _which_factory({"xclip", "xsel"}))
    assert clipboard.copy_to_clipboard("hi") is True
    assert calls[0]["cmd"] == ["xclip", "-selection", "clipboard"]


def test_xsel_last_resort(monkeypatch, calls):
    monkeypatch.setattr(clipboard.shutil, "which", _which_factory({"xsel"}))
    assert clipboard.copy_to_clipboard("ok") is True
    assert calls[0]["cmd"] == ["xsel", "-b", "-i"]


def test_no_tool_returns_false(monkeypatch, calls):
    monkeypatch.setattr(clipboard.shutil, "which", _which_factory(set()))
    assert clipboard.copy_to_clipboard("nope") is False
    assert calls == []


def test_nonzero_exit_returns_false(monkeypatch):
    monkeypatch.setattr(clipboard.shutil, "which", _which_factory({"wl-copy"}))

    def fake_run(cmd, **kwargs):
        return SimpleNamespace(returncode=1, stdout=b"", stderr=b"err")

    monkeypatch.setattr(clipboard.subprocess, "run", fake_run)
    assert clipboard.copy_to_clipboard("x") is False


def test_unicode_encoded_as_utf8(monkeypatch, calls):
    monkeypatch.setattr(clipboard.shutil, "which", _which_factory({"wl-copy"}))
    assert clipboard.copy_to_clipboard("héllo 🎉") is True
    assert calls[0]["input"] == "héllo 🎉".encode("utf-8")


def test_oserror_falls_through(monkeypatch):
    monkeypatch.setattr(clipboard.shutil, "which", _which_factory({"wl-copy", "xclip"}))
    attempts: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        attempts.append(list(cmd))
        if cmd[0] == "wl-copy":
            raise OSError("boom")
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(clipboard.subprocess, "run", fake_run)
    assert clipboard.copy_to_clipboard("y") is True
    assert attempts == [["wl-copy"], ["xclip", "-selection", "clipboard"]]
