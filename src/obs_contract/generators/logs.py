"""Deterministic seeded JSON log generator formatted for Loki push API."""

from __future__ import annotations

import json
import random
from typing import Any

from obs_contract.generators.schedule import spread_flags


def generate_loki_streams(
    *,
    run_id: str,
    total: int = 20,
    error_ratio: float = 0.25,
    base_ns: int = 1_766_226_600_000_000_000,
    step_ns: int = 1_000_000_000,
    seed: int = 42,
    app: str = "synthetic-api",
) -> list[dict[str, Any]]:
    """Generate deterministic structured JSON logs ready for `/loki/api/v1/push`."""
    rng = random.Random(seed)
    err_flags = spread_flags(total, error_ratio)
    values: list[list[str]] = []
    for idx, is_err in enumerate(err_flags):
        ts_ns = str(base_ns + idx * step_ns)
        status = 503 if is_err else 200
        level = "error" if is_err else "info"
        latency_ms = round(rng.uniform(220.0, 500.0) if is_err else rng.uniform(12.0, 60.0), 1)
        record = {
            "level": level,
            "run_id": run_id,
            "app": app,
            "route": "/api/v1/readings",
            "status": status,
            "latency_ms": latency_ms,
            "seq": idx,
        }
        values.append([ts_ns, json.dumps(record, separators=(",", ":"), sort_keys=True)])
    return [{"stream": {"app": app, "run_id": run_id}, "values": values}]
