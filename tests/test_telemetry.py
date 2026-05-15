"""Tests for the TokenLedger."""
from __future__ import annotations

import json
from pathlib import Path

from orchestrator.telemetry import TokenLedger, TokenStats


def test_record_basic_usage(tmp_path: Path) -> None:
    ledger = TokenLedger(persist_path=tmp_path / "telemetry.json")
    event = {
        "type": "assistant",
        "message": {
            "model": "claude-sonnet-4-6",
            "usage": {
                "input_tokens": 1000,
                "output_tokens": 500,
                "cache_read_input_tokens": 0,
                "cache_creation_input_tokens": 0,
            },
        },
    }
    ledger.record("feat/x", event)
    stats = ledger.workspace_stats("feat/x")
    assert stats.input_tokens == 1000
    assert stats.output_tokens == 500
    assert stats.model == "claude-sonnet-4-6"
    # Sonnet pricing: 1000 * 3/1M + 500 * 15/1M = 0.003 + 0.0075 = 0.0105
    assert abs(stats.usd_cost - 0.0105) < 1e-9


def test_unknown_model_tracks_tokens_zero_cost(tmp_path: Path) -> None:
    ledger = TokenLedger(persist_path=tmp_path / "telemetry.json")
    ledger.record(
        "x",
        {
            "type": "assistant",
            "message": {
                "model": "some-future-model",
                "usage": {"input_tokens": 1000, "output_tokens": 1000},
            },
        },
    )
    stats = ledger.workspace_stats("x")
    assert stats.input_tokens == 1000
    assert stats.output_tokens == 1000
    assert stats.usd_cost == 0.0


def test_persistence_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "telemetry.json"
    ledger = TokenLedger(persist_path=path)
    ledger.record(
        "a",
        {
            "type": "assistant",
            "message": {
                "model": "claude-opus-4-7",
                "usage": {"input_tokens": 100, "output_tokens": 50},
            },
        },
    )
    assert path.exists()

    ledger2 = TokenLedger(persist_path=path)
    stats = ledger2.workspace_stats("a")
    assert stats.input_tokens == 100
    assert stats.output_tokens == 50
    # Opus: 100 * 15/1M + 50 * 75/1M = 0.0015 + 0.00375 = 0.00525
    assert abs(stats.usd_cost - 0.00525) < 1e-9


def test_events_without_usage_are_skipped(tmp_path: Path) -> None:
    ledger = TokenLedger(persist_path=tmp_path / "telemetry.json")
    ledger.record("x", {"type": "system", "subtype": "init"})
    ledger.record("x", {"type": "assistant", "message": {"model": "claude-sonnet-4-6"}})
    ledger.record("x", {})
    stats = ledger.workspace_stats("x")
    assert stats.input_tokens == 0
    assert stats.output_tokens == 0
    assert stats.usd_cost == 0.0


def test_all_time_totals_accumulate(tmp_path: Path) -> None:
    ledger = TokenLedger(persist_path=tmp_path / "telemetry.json")
    for branch in ("a", "b"):
        ledger.record(
            branch,
            {
                "type": "assistant",
                "message": {
                    "model": "claude-haiku-4-1",
                    "usage": {"input_tokens": 1000, "output_tokens": 1000},
                },
            },
        )
    totals = ledger.all_time_totals()
    assert totals.input_tokens == 2000
    assert totals.output_tokens == 2000
    # Haiku: 2*(1000 * 1/1M + 1000 * 5/1M) = 2 * 0.006 = 0.012
    assert abs(totals.usd_cost - 0.012) < 1e-9
