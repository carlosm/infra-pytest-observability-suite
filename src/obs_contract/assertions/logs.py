"""Loki structured logging and stream cardinality assertions."""

from __future__ import annotations

import json
from typing import Any

from obs_contract.exceptions import ContractViolation


def assert_stream_label_budget(
    streams: list[dict[str, Any]],
    *,
    forbidden_labels: tuple[str, ...] = ("trace_id", "request_id", "user_id"),
    max_streams: int = 20,
) -> None:
    """Verify Loki streams stay low-cardinality and avoid per-request labels."""
    if len(streams) > max_streams:
        raise ContractViolation(
            f"Loki returned {len(streams)} streams (> max_streams={max_streams})."
        )
    for st in streams:
        labels = st.get("stream", {})
        bad = [k for k in forbidden_labels if k in labels]
        if bad:
            raise ContractViolation(f"High-cardinality stream label(s) present: {bad}")


def assert_json_fields(lines: list[str], required_fields: tuple[str, ...]) -> list[dict[str, Any]]:
    """Verify log lines parse as JSON objects containing all required structured keys."""
    if not lines:
        raise ContractViolation("No log lines supplied to assert_json_fields.")
    parsed: list[dict[str, Any]] = []
    for idx, line in enumerate(lines):
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ContractViolation(f"Log line #{idx} is not valid JSON: {line!r}") from exc
        if not isinstance(obj, dict):
            raise ContractViolation(f"Log line #{idx} JSON is not an object.")
        missing = [k for k in required_fields if k not in obj]
        if missing:
            raise ContractViolation(f"Log line #{idx} missing required keys {missing}: {obj}")
        parsed.append(obj)
    return parsed


def assert_count(lines: list[str], expected: int) -> None:
    """Assert exact log line count matches expected count."""
    if len(lines) != expected:
        raise ContractViolation(f"Expected {expected} log lines, got {len(lines)}.")
