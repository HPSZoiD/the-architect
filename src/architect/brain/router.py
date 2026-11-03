"""Rule-based fast/heavy routing (P1-T4).

Rules, in order:
1. Explicit manual override.
2. Long input (>= configured character threshold) -> heavy.
3. Heavy intent keyword -> heavy.
4. Everything else -> fast.

Every decision is logged with a human-readable reason.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from architect.core.logging_setup import get_logger
from architect.core.settings import RouterConfig

TIERS = {"fast", "heavy"}


@dataclass(frozen=True, slots=True)
class RoutingDecision:
    tier: str
    reason: str
    override: bool = False


class Router:
    def __init__(self, config: RouterConfig) -> None:
        self.config = config
        self._logger = get_logger("brain.router")
        self._keywords = [(keyword, _keyword_pattern(keyword)) for keyword in config.heavy_keywords]

    def decide(self, text: str, override: str | None = None) -> RoutingDecision:
        decision = self._decide(text, override)
        self._logger.info(
            "routing decision",
            extra={
                "event": "routing",
                "detail": {
                    "tier": decision.tier,
                    "reason": decision.reason,
                    "override": decision.override,
                },
            },
        )
        return decision

    def _decide(self, text: str, override: str | None) -> RoutingDecision:
        if override is not None:
            tier = override.lower()
            if tier not in TIERS:
                raise ValueError(f"Unknown routing override '{override}'; expected fast or heavy.")
            return RoutingDecision(tier, "manual override", override=True)

        normalized = (text or "").strip()
        if not normalized:
            return RoutingDecision("fast", "empty input")

        if len(normalized) >= self.config.heavy_min_chars:
            return RoutingDecision(
                "heavy",
                f"length {len(normalized)} >= {self.config.heavy_min_chars}",
            )

        lowered = normalized.lower()
        for keyword, pattern in self._keywords:
            if pattern.search(lowered):
                return RoutingDecision("heavy", f"heavy keyword '{keyword}'")

        return RoutingDecision("fast", "default fast")


def _keyword_pattern(keyword: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){re.escape(keyword.lower())}(?!\w)")
