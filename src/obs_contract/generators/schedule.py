"""Deterministic error-budget spreading (exact ratio without random drift)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TrafficProfile:
    total_requests: int
    error_ratio: float = 0.0
    latency_good_ms: float = 45.0
    latency_slow_ms: float = 420.0
    slow_ratio: float = 0.0
    route: str = "/api/v1/readings"


def spread_flags(total: int, ratio: float) -> list[bool]:
    """Produce exactly `round(total * ratio)` True entries evenly spread via Bresenham."""
    if total < 0:
        raise ValueError("total must be >= 0")
    if not (0.0 <= ratio <= 1.0):
        raise ValueError("ratio must be in [0.0, 1.0]")
    if total == 0:
        return []
    errors = round(total * ratio)
    flags: list[bool] = []
    accum = 0
    for _ in range(total):
        accum += errors
        if accum >= total:
            accum -= total
            flags.append(True)
        else:
            flags.append(False)
    return flags
