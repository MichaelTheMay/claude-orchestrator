"""Token usage and cost telemetry from Claude Code stream-json output."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


# verify pricing — Anthropic public pricing as of 2026; tuple is (input, output, cache_read) per 1M tokens
PRICING: dict[str, tuple[float, float, float]] = {
    "claude-opus-4": (15.0, 75.0, 1.50),
    "claude-sonnet-4": (3.0, 15.0, 0.30),
    "claude-haiku-4": (1.0, 5.0, 0.10),
}


def _price_for_model(model: str) -> tuple[float, float, float] | None:
    if not model:
        return None
    # Match by family prefix: claude-opus-4-*, claude-sonnet-4-*, claude-haiku-4-*
    for prefix, prices in PRICING.items():
        if model.startswith(prefix):
            return prices
    return None


@dataclass
class TokenStats:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    model: str = ""
    usd_cost: float = 0.0

    def add(self, other: "TokenStats") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_creation_tokens += other.cache_creation_tokens
        self.usd_cost += other.usd_cost
        if other.model:
            self.model = other.model


class TokenLedger:
    """Per-workspace + all-time token & cost tracker, persisted as JSON."""

    def __init__(self, persist_path: Path | None = None):
        self.persist_path = persist_path
        self._workspaces: dict[str, TokenStats] = {}
        self._all_time: TokenStats = TokenStats()
        if persist_path is not None:
            self.load()

    def record(self, branch: str, event: dict) -> None:
        """Parse one stream-json event and apply its usage delta."""
        if not isinstance(event, dict):
            return
        etype = event.get("type", "")
        if etype not in ("assistant", "message_delta", "message"):
            # We only care about events that carry message.usage
            return
        message = event.get("message") or {}
        usage = message.get("usage") if isinstance(message, dict) else None
        if not isinstance(usage, dict):
            return

        model = message.get("model", "") if isinstance(message, dict) else ""
        input_tokens = int(usage.get("input_tokens", 0) or 0)
        output_tokens = int(usage.get("output_tokens", 0) or 0)
        cache_read = int(usage.get("cache_read_input_tokens", 0) or 0)
        cache_creation = int(usage.get("cache_creation_input_tokens", 0) or 0)

        if input_tokens == 0 and output_tokens == 0 and cache_read == 0 and cache_creation == 0:
            return

        prices = _price_for_model(model)
        cost = 0.0
        if prices is not None:
            in_price, out_price, cache_price = prices
            cost = (
                input_tokens * in_price
                + output_tokens * out_price
                + cache_read * cache_price
                + cache_creation * in_price  # treat cache creation like input
            ) / 1_000_000.0

        delta = TokenStats(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_tokens=cache_read,
            cache_creation_tokens=cache_creation,
            model=model,
            usd_cost=cost,
        )

        ws_stats = self._workspaces.setdefault(branch, TokenStats())
        ws_stats.add(delta)
        self._all_time.add(delta)

        self.save()

    def workspace_stats(self, branch: str) -> TokenStats:
        return self._workspaces.get(branch, TokenStats())

    def all_time_totals(self) -> TokenStats:
        return self._all_time

    def save(self) -> None:
        if self.persist_path is None:
            return
        try:
            self.persist_path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "workspaces": {k: asdict(v) for k, v in self._workspaces.items()},
                "all_time": asdict(self._all_time),
            }
            self.persist_path.write_text(json.dumps(data, indent=2))
        except Exception:
            pass

    def load(self) -> None:
        if self.persist_path is None or not self.persist_path.exists():
            return
        try:
            data = json.loads(self.persist_path.read_text())
            self._workspaces = {
                k: TokenStats(**v) for k, v in data.get("workspaces", {}).items()
            }
            at = data.get("all_time")
            if isinstance(at, dict):
                self._all_time = TokenStats(**at)
        except Exception:
            self._workspaces = {}
            self._all_time = TokenStats()
