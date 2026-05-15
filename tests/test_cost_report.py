from __future__ import annotations

import json

from orchestrator.cost_report import format_cost_report, load_telemetry


def test_load_missing(tmp_path):
    assert load_telemetry(tmp_path / "no.json") == {}


def test_load_corrupt(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("not json")
    assert load_telemetry(p) == {}


def test_load_wrong_shape(tmp_path):
    p = tmp_path / "weird.json"
    p.write_text(json.dumps(["list", "not", "dict"]))
    assert load_telemetry(p) == {}


def test_format_empty():
    assert "No telemetry" in format_cost_report({})


def test_format_basic():
    telem = {
        "workspaces": {
            "feat/auth": {
                "input_tokens": 100,
                "output_tokens": 200,
                "cache_read_tokens": 50,
                "cache_creation_tokens": 25,
                "usd_cost": 0.012,
                "model": "claude-opus-4-7",
            }
        },
        "all_time": {
            "input_tokens": 100,
            "output_tokens": 200,
            "usd_cost": 0.012,
        },
    }
    out = format_cost_report(telem)
    assert "feat/auth" in out
    assert "claude-opus-4-7" in out
    assert "$0.01" in out
    assert "100" in out
    assert "All-time" in out


def test_format_handles_missing_fields():
    telem = {"workspaces": {"a": {}}}
    out = format_cost_report(telem)
    assert "a" in out
    assert "0" in out


def test_format_skips_non_dict_entries():
    telem = {"workspaces": {"good": {"input_tokens": 5}, "bad": "not-a-dict"}}
    out = format_cost_report(telem)
    assert "good" in out
    assert "bad" not in out
