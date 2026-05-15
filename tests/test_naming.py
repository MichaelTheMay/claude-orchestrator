from __future__ import annotations

import pytest

from orchestrator.naming import validate_workspace_name


@pytest.mark.parametrize("name", [
    "auth",
    "feat/auth-refactor",
    "fix/bug-123",
    "user/alice/experiment",
    "v2",
    "a",
])
def test_valid_names(name):
    assert validate_workspace_name(name) is None


@pytest.mark.parametrize("name,reason_fragment", [
    ("", "empty"),
    ("  ", "whitespace"),
    ("has space", "forbidden"),
    ("/leading", "start"),
    ("trailing/", "end"),
    (".hidden", "start or end with '.'"),
    ("dotty.", "start or end with '.'"),
    ("a..b", "'..'"),
    ("ref@{0}", "'@{'"),
    ("a//b", "consecutive"),
    ("HEAD", "reserved"),
    ("FETCH_HEAD", "reserved"),
    ("with:colon", "forbidden"),
    ("star*", "forbidden"),
    ("quote\"x", "forbidden"),
    ("back`tick", "forbidden"),
    ("---", "alphanumeric"),
])
def test_invalid_names(name, reason_fragment):
    msg = validate_workspace_name(name)
    assert msg is not None
    assert reason_fragment in msg


def test_too_long():
    assert "too long" in validate_workspace_name("a" * 200)


def test_control_char_rejected():
    assert validate_workspace_name("a\x01b") is not None


def test_none_input():
    assert validate_workspace_name(None) == "name is required"
