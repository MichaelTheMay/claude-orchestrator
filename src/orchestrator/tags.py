"""Per-workspace freeform tags, persisted at .conductor/tags.json.

Separate from the StateStore so a tag-write doesn't risk corrupting
the main state file. Atomic-replace on save.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


class TagStore:
    def __init__(self, repo_path: Path) -> None:
        self.path = Path(repo_path) / ".conductor" / "tags.json"

    def load(self) -> dict[str, list[str]]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
        if not isinstance(data, dict):
            return {}
        out: dict[str, list[str]] = {}
        for k, v in data.items():
            if isinstance(k, str) and isinstance(v, list):
                out[k] = [t for t in v if isinstance(t, str)]
        return out

    def save(self, tags: dict[str, list[str]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            prefix=".tags-", suffix=".json.tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(tags, f, indent=2, sort_keys=True)
            os.replace(tmp_path, self.path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def set_tags(self, workspace: str, tags: list[str]) -> dict[str, list[str]]:
        normed = sorted({t.strip() for t in tags if t.strip()})
        all_tags = self.load()
        if normed:
            all_tags[workspace] = normed
        else:
            all_tags.pop(workspace, None)
        self.save(all_tags)
        return all_tags

    def get_tags(self, workspace: str) -> list[str]:
        return self.load().get(workspace, [])


def parse_tag_spec(spec: str) -> tuple[str, list[str]]:
    """Parse 'name=tag1,tag2' into ('name', ['tag1', 'tag2']).

    Empty tag list (e.g. 'name=') clears the workspace's tags.
    """
    if "=" not in spec:
        raise ValueError(f"expected NAME=tag1,tag2 (got {spec!r})")
    name, raw = spec.split("=", 1)
    name = name.strip()
    if not name:
        raise ValueError("workspace name is empty")
    tags = [t.strip() for t in raw.split(",") if t.strip()]
    return name, tags
