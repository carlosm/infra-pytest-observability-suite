"""PromQL query-result contract assertions."""

from __future__ import annotations

from typing import Any

from obs_contract.exceptions import ContractViolation


def assert_vector_nonempty(result: dict[str, Any], *, msg: str = "") -> list[dict[str, Any]]:
    """Assert an instant PromQL query result is non-empty vector/matrix."""
    series = list(result.get("result", []))
    if not series:
        detail = f": {msg}" if msg else ""
        raise ContractViolation(f"PromQL result unexpectedly empty{detail}")
    return series


def scalar(result: dict[str, Any]) -> float:
    """Extract single scalar value from an instant Prometheus vector query."""
    series = assert_vector_nonempty(result, msg="cannot extract scalar")
    val = series[0].get("value")
    if not isinstance(val, list) or len(val) != 2:
        raise ContractViolation(f"Expected vector [ts, value], got {series[0]!r}")
    return float(val[1])


def assert_between(value: float, low: float, high: float, *, name: str = "value") -> float:
    """Assert numeric metric reading falls within expected closed interval [low, high]."""
    if not (low <= value <= high):
        raise ContractViolation(f"{name}={value} outside [{low}, {high}]")
    return value
