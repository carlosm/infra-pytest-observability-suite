"""Exposition-format parser and cardinality/naming/bucket contract assertions."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field

from prometheus_client.parser import text_string_to_metric_families

from obs_contract.exceptions import ContractViolation

UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
NUMERIC_SEGMENT_RE = re.compile(r"/\d+(?:/|$)")
METRIC_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class ParsedSample:
    name: str
    labels: dict[str, str]
    value: float


@dataclass
class ParsedFamily:
    name: str
    metric_type: str
    help_text: str
    samples: list[ParsedSample] = field(default_factory=list)


def parse_exposition(text: str) -> dict[str, ParsedFamily]:
    """Parse OpenMetrics/Prometheus text exposition payload into families."""
    families: dict[str, ParsedFamily] = {}
    for fam in text_string_to_metric_families(text):
        parsed = ParsedFamily(name=fam.name, metric_type=fam.type, help_text=fam.documentation)
        for sample in fam.samples:
            parsed.samples.append(
                ParsedSample(
                    name=sample.name,
                    labels=dict(sample.labels),
                    value=float(sample.value),
                )
            )
        families[fam.name] = parsed
    return families


def assert_metric(
    families: dict[str, ParsedFamily],
    name: str,
    *,
    metric_type: str | None = None,
    labels: dict[str, str] | None = None,
    min_value: float | None = None,
) -> list[ParsedSample]:
    """Assert a metric family exists (optionally matching type, label subset, and min value)."""
    if name not in families:
        raise ContractViolation(f"Metric family {name!r} missing from exposition output.")
    fam = families[name]
    if metric_type and fam.metric_type != metric_type:
        raise ContractViolation(
            f"Metric {name!r} has type {fam.metric_type!r}, expected {metric_type!r}."
        )
    matched: list[ParsedSample] = []
    for sample in fam.samples:
        if labels and any(sample.labels.get(k) != v for k, v in labels.items()):
            continue
        if min_value is not None and sample.value < min_value:
            continue
        matched.append(sample)
    if not matched:
        raise ContractViolation(
            f"No samples for {name!r} matched labels={labels} min_value={min_value}."
        )
    return matched


def assert_naming(
    families: dict[str, ParsedFamily],
    metric_prefixes: tuple[str, ...] = ("airq_", "http_", "obs_"),
) -> None:
    """Enforce Prometheus naming rules (snake_case, _total counters, base SI units)."""
    for name, fam in families.items():
        if not any(name.startswith(p) for p in metric_prefixes):
            continue
        if not METRIC_NAME_RE.match(name):
            raise ContractViolation(f"Metric {name!r} violates lowercase snake_case naming.")
        if fam.metric_type == "counter" and fam.samples:
            # prometheus_client normalizes counter family names without `_total` in .name,
            # while emitted samples MUST end with `_total`.
            sample_names = {s.name for s in fam.samples}
            if not any(sn.endswith("_total") for sn in sample_names):
                raise ContractViolation(
                    f"Counter metric {name!r} must emit samples ending in '_total'."
                )
        for bad_unit in ("_ms", "_milliseconds", "_kilobytes", "_mb"):
            if name.endswith(bad_unit):
                raise ContractViolation(
                    f"Metric {name!r} uses non-base unit {bad_unit!r}; use '_seconds' or '_bytes'."
                )


def assert_label_budget(
    families: dict[str, ParsedFamily],
    name: str,
    max_distinct_per_label: dict[str, int],
) -> None:
    """Fail if distinct label cardinality exceeds per-label budget (catches route leaks)."""
    if name not in families:
        raise ContractViolation(f"Metric family {name!r} not found.")
    fam = families[name]
    for label_key, max_allowed in max_distinct_per_label.items():
        distinct = {s.labels[label_key] for s in fam.samples if label_key in s.labels}
        if len(distinct) > max_allowed:
            raise ContractViolation(
                f"Metric {name!r} label {label_key!r} has {len(distinct)} values "
                f"(budget <= {max_allowed}): {sorted(distinct)[:5]}"
            )


def assert_buckets_include(
    families: dict[str, ParsedFamily],
    histogram_name: str,
    required_le: list[str],
) -> None:
    """Ensure SLO target latency thresholds match exact histogram `le` bucket boundaries."""
    if histogram_name not in families:
        raise ContractViolation(f"Histogram {histogram_name!r} missing.")
    fam = families[histogram_name]
    if fam.metric_type != "histogram":
        raise ContractViolation(f"Metric {histogram_name!r} is {fam.metric_type!r}, not histogram.")
    present = {
        s.labels["le"] for s in fam.samples if s.name.endswith("_bucket") and "le" in s.labels
    }
    missing = [b for b in required_le if b not in present]
    if missing:
        raise ContractViolation(
            f"Histogram {histogram_name!r} missing required SLO bucket(s): {missing}"
        )


def _looks_like_ip(val: str) -> bool:
    try:
        ipaddress.ip_address(val)
        return True
    except ValueError:
        return False


def assert_no_id_like_values(
    families: dict[str, ParsedFamily],
    *,
    label_keys: tuple[str, ...] = ("route", "path", "handler", "status_code"),
) -> None:
    """Reject unbounded ID-like label values (UUIDs, IPs, numeric path segments)."""
    for fam in families.values():
        for sample in fam.samples:
            for key in label_keys:
                val = sample.labels.get(key)
                if not val:
                    continue
                if UUID_RE.match(val):
                    raise ContractViolation(f"UUID found in label {key}={val!r} on {sample.name}.")
                if NUMERIC_SEGMENT_RE.search(val):
                    raise ContractViolation(
                        f"Unnormalized numeric ID in {key}={val!r} on {sample.name}."
                    )
                if _looks_like_ip(val):
                    raise ContractViolation(
                        f"IP address literal in {key}={val!r} on {sample.name}."
                    )
