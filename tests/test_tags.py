from __future__ import annotations

import json

import pytest

from orchestrator.tags import TagStore, parse_tag_spec


def test_load_missing_returns_empty(tmp_path):
    store = TagStore(tmp_path)
    assert store.load() == {}


def test_save_then_load_round_trip(tmp_path):
    store = TagStore(tmp_path)
    store.save({"a": ["x", "y"], "b": ["z"]})
    assert store.load() == {"a": ["x", "y"], "b": ["z"]}


def test_set_tags_dedupes_and_sorts(tmp_path):
    store = TagStore(tmp_path)
    store.set_tags("auth", ["beta", "alpha", "alpha", "  beta  "])
    assert store.get_tags("auth") == ["alpha", "beta"]


def test_set_empty_clears_entry(tmp_path):
    store = TagStore(tmp_path)
    store.set_tags("auth", ["x"])
    store.set_tags("auth", [])
    assert store.get_tags("auth") == []
    assert "auth" not in store.load()


def test_load_corrupt_file_returns_empty(tmp_path):
    store = TagStore(tmp_path)
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_text("not json {")
    assert store.load() == {}


def test_load_wrong_shape_returns_empty(tmp_path):
    store = TagStore(tmp_path)
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_text(json.dumps(["not", "a", "dict"]))
    assert store.load() == {}


def test_load_filters_non_string_tags(tmp_path):
    store = TagStore(tmp_path)
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_text(json.dumps({"a": ["ok", 42, None, "good"]}))
    assert store.load() == {"a": ["ok", "good"]}


@pytest.mark.parametrize("spec,want", [
    ("auth=alpha,beta", ("auth", ["alpha", "beta"])),
    ("auth=alpha", ("auth", ["alpha"])),
    ("auth=", ("auth", [])),
    ("auth= a , b , ", ("auth", ["a", "b"])),
])
def test_parse_tag_spec_valid(spec, want):
    assert parse_tag_spec(spec) == want


@pytest.mark.parametrize("bad", ["no-equals", "=tagonly"])
def test_parse_tag_spec_invalid(bad):
    with pytest.raises(ValueError):
        parse_tag_spec(bad)
