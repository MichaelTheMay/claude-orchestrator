"""Reusable prompt templates loaded from ~/.config/conductor/prompts.json.

Format: a JSON object mapping label → prompt text.

  {
    "ship-it": "Open a PR and request review",
    "test-failing": "Find the failing test and fix the root cause"
  }
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def default_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "conductor" / "prompts.json"


def load_templates(path: Path | None = None) -> dict[str, str]:
    p = path or default_path()
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text())
    except (json.JSONDecodeError, OSError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        str(k): str(v)
        for k, v in data.items()
        if isinstance(k, str) and isinstance(v, str)
    }


def format_template_list(templates: dict[str, str]) -> str:
    if not templates:
        return "No templates. Create ~/.config/conductor/prompts.json with {label: prompt} entries.\n"
    lines = []
    label_w = max(len(k) for k in templates)
    for label in sorted(templates):
        prompt = templates[label]
        preview = prompt if len(prompt) <= 60 else prompt[:57] + "..."
        lines.append(f"  {label:<{label_w}}  {preview}")
    return "\n".join(lines) + "\n"
