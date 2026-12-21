from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from obs_contract.assertions import (
    assert_buckets_include,
    assert_label_budget,
    assert_metric,
    assert_naming,
    assert_no_id_like_values,
    parse_exposition,
)
from obs_contract.exceptions import ContractViolation

pytestmark = pytest.mark.unit
GOLDEN = Path(__file__).resolve().parents[1] / "data" / "airq_metrics.prom"


def test_golden_airq_metrics_pass_all_contracts() -> None:
    fams = parse_exposition(GOLDEN.read_text(encoding="utf-8"))
    assert_naming(fams)
    assert_metric(fams, "http_requests", metric_type="counter", labels={"status_code": "200"})
    assert_metric(fams, "airq_fault_injection_active", metric_type="gauge")
    assert_label_budget(fams, "http_requests", {"route": 8, "status_code": 6})
    assert_buckets_include(fams, "http_request_duration_seconds", ["0.05", "0.1", "0.3", "+Inf"])
    assert_no_id_like_values(fams)


def test_negative_naming_and_missing_slo_bucket_fail() -> None:
    bad_prom = (
        "# TYPE airq_latency_ms histogram\n"
        'airq_latency_ms_bucket{le="0.1"} 1.0\n'
        'airq_latency_ms_bucket{le="+Inf"} 1.0\n'
        "airq_latency_ms_count 1.0\n"
        "airq_latency_ms_sum 0.05\n"
    )
    fams = parse_exposition(bad_prom)
    with pytest.raises(ContractViolation, match="non-base unit"):
        assert_naming(fams)
    with pytest.raises(ContractViolation, match="0.3"):
        assert_buckets_include(fams, "airq_latency_ms", ["0.3"])


@given(uid=st.uuids())
def test_hypothesis_uuid_in_route_label_always_rejected(uid: uuid.UUID) -> None:
    text = (
        "# TYPE http_requests_total counter\n"
        f'http_requests_total{{route="{uid}",status_code="200"}} 1.0\n'
    )
    fams = parse_exposition(text)
    with pytest.raises(ContractViolation, match="UUID"):
        assert_no_id_like_values(fams)


def test_numeric_path_and_ip_rejected() -> None:
    for val in ("/items/12345", "10.0.0.4"):
        txt = f'# TYPE http_requests_total counter\nhttp_requests_total{{route="{val}"}} 1.0\n'
        with pytest.raises(ContractViolation):
            assert_no_id_like_values(parse_exposition(txt))
