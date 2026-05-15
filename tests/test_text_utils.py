from __future__ import annotations

import pytest

from orchestrator.text_utils import (
    format_relative_from_epoch,
    format_relative_time,
    slugify,
)


@pytest.mark.parametrize("inp,want", [
    ("Add Foo Bar", "add-foo-bar"),
    ("hello", "hello"),
    ("   spaced   out   ", "spaced-out"),
    ("Mixed_Case_123", "mixed-case-123"),
    ("with/slash and:colon", "with-slash-and-colon"),
    ("---leading and trailing---", "leading-and-trailing"),
    ("!!!", "workspace"),
    ("", "workspace"),
    ("a", "a"),
])
def test_slugify_cases(inp, want):
    assert slugify(inp) == want


def test_slugify_truncates():
    out = slugify("a" * 200, max_len=10)
    assert len(out) == 10
    assert out == "a" * 10


def test_slugify_strip_trailing_hyphen_after_truncate():
    out = slugify("hello-world-foo", max_len=6)
    assert not out.endswith("-")


@pytest.mark.parametrize("sec,want", [
    (0, "0s ago"),
    (5, "5s ago"),
    (59, "59s ago"),
    (60, "1m ago"),
    (3599, "59m ago"),
    (3600, "1h ago"),
    (86399, "23h ago"),
    (86400, "1d ago"),
    (3 * 86400, "3d ago"),
])
def test_format_relative_time_buckets(sec, want):
    assert format_relative_time(sec) == want


def test_format_relative_time_negative_clamps_to_zero():
    assert format_relative_time(-5) == "0s ago"


def test_format_relative_from_epoch():
    assert format_relative_from_epoch(100.0, now=160.0) == "1m ago"
