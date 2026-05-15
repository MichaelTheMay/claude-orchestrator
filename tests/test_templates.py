from __future__ import annotations

import json

from orchestrator.templates import default_path, format_template_list, load_templates


def test_load_missing(tmp_path):
    assert load_templates(tmp_path / "absent.json") == {}


def test_load_basic(tmp_path):
    p = tmp_path / "p.json"
    p.write_text(json.dumps({"a": "do a", "b": "do b"}))
    assert load_templates(p) == {"a": "do a", "b": "do b"}


def test_load_corrupt(tmp_path):
    p = tmp_path / "p.json"
    p.write_text("not json")
    assert load_templates(p) == {}


def test_load_filters_non_string_values(tmp_path):
    p = tmp_path / "p.json"
    p.write_text(json.dumps({"a": "ok", "b": 42, "c": None, "d": "fine"}))
    assert load_templates(p) == {"a": "ok", "d": "fine"}


def test_format_empty():
    assert "No templates" in format_template_list({})


def test_format_truncates_long_prompts():
    long = "x" * 200
    out = format_template_list({"k": long})
    assert "..." in out
    assert long not in out


def test_format_sorted_by_label():
    out = format_template_list({"zebra": "z", "apple": "a", "mango": "m"})
    lines = [ln.strip() for ln in out.strip().splitlines()]
    assert lines[0].startswith("apple")
    assert lines[1].startswith("mango")
    assert lines[2].startswith("zebra")


def test_default_path_respects_xdg(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert default_path() == tmp_path / "conductor" / "prompts.json"
