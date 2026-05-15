"""Read-only cost reporter that parses .conductor/telemetry.json.

Independent of TokenLedger so this module is safe to use from CLI flags
without bringing in the full session/telemetry stack.
"""
from __future__ import annotations

import json
from pathlib import Path


def load_telemetry(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def format_cost_report(telemetry: dict) -> str:
    workspaces = telemetry.get("workspaces") or {}
    all_time = telemetry.get("all_time") or {}
    if not isinstance(workspaces, dict):
        workspaces = {}
    if not isinstance(all_time, dict):
        all_time = {}

    rows = []
    for branch, stats in sorted(workspaces.items()):
        if not isinstance(stats, dict):
            continue
        rows.append(
            {
                "branch": branch,
                "in": int(stats.get("input_tokens") or 0),
                "out": int(stats.get("output_tokens") or 0),
                "cache_r": int(stats.get("cache_read_tokens") or 0),
                "cache_c": int(stats.get("cache_creation_tokens") or 0),
                "cost": float(stats.get("usd_cost") or 0.0),
                "model": str(stats.get("model") or ""),
            }
        )

    if not rows:
        return "No telemetry recorded yet.\n"

    branch_w = max(len(r["branch"]) for r in rows)
    branch_w = max(branch_w, len("BRANCH"))

    header = (
        f"{'BRANCH':<{branch_w}}  {'IN':>9}  {'OUT':>9}  "
        f"{'CACHE_R':>9}  {'CACHE_C':>9}  {'USD':>7}  MODEL"
    )
    out_lines = [header, "-" * len(header)]
    for r in rows:
        out_lines.append(
            f"{r['branch']:<{branch_w}}  {r['in']:>9}  {r['out']:>9}  "
            f"{r['cache_r']:>9}  {r['cache_c']:>9}  ${r['cost']:>6.2f}  {r['model']}"
        )

    total_in = int(all_time.get("input_tokens") or 0)
    total_out = int(all_time.get("output_tokens") or 0)
    total_cost = float(all_time.get("usd_cost") or 0.0)
    out_lines.append("")
    out_lines.append(
        f"All-time: {total_in:,} in / {total_out:,} out / ${total_cost:.2f}"
    )
    return "\n".join(out_lines) + "\n"
