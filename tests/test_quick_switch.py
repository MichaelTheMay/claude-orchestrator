from __future__ import annotations

from orchestrator.widgets.modals import filter_workspaces


ITEMS = [
    ("auth-refactor", "feat/auth-refactor"),
    ("payment-bug", "fix/payments"),
    ("ui-polish", "feat/ui-polish"),
    ("docs", "chore/docs"),
]


def test_empty_query_returns_all_in_order():
    assert filter_workspaces(ITEMS, "") == ITEMS


def test_substring_match_on_name():
    assert filter_workspaces(ITEMS, "auth") == [("auth-refactor", "feat/auth-refactor")]


def test_substring_match_on_branch():
    assert filter_workspaces(ITEMS, "payments") == [("payment-bug", "fix/payments")]


def test_case_insensitive():
    assert filter_workspaces(ITEMS, "AUTH") == [("auth-refactor", "feat/auth-refactor")]


def test_no_match_returns_empty():
    assert filter_workspaces(ITEMS, "zzz") == []


def test_multiple_matches_preserve_order():
    out = filter_workspaces(ITEMS, "feat/")
    assert out == [
        ("auth-refactor", "feat/auth-refactor"),
        ("ui-polish", "feat/ui-polish"),
    ]


def test_does_not_mutate_input():
    original = list(ITEMS)
    filter_workspaces(ITEMS, "")
    filter_workspaces(ITEMS, "auth")
    assert ITEMS == original
