from __future__ import annotations

import time
from pathlib import Path

import httpx
import pytest
import yaml
from pydantic import BaseModel

from obs_contract.assertions import (
    assert_buckets_include,
    assert_label_budget,
    assert_metric,
    assert_naming,
    assert_no_id_like_values,
    assert_vector_nonempty,
    parse_exposition,
    scalar,
)
from obs_contract.clients import PrometheusClient
from obs_contract.wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.airq]


class ReadingResponse(BaseModel):
    station_id: str
    aqi: int | float


def test_airq_metrics_contract_and_cardinality_cap(sut_urls: tuple[str, str]) -> None:
    pub, adm = sut_urls
    # Verify route label normalization prevents cardinality explosion on unmatched paths
    for i in range(30):
        httpx.get(f"{pub}/api/v1/does-not-exist-{i}", timeout=2.0)

    raw = httpx.get(f"{adm}/metrics", timeout=3.0).text
    fams = parse_exposition(raw)
    assert_naming(fams)
    assert_metric(fams, "http_requests", metric_type="counter")
    assert_metric(fams, "airq_fault_injection_active", metric_type="gauge")
    assert_buckets_include(fams, "http_request_duration_seconds", ["0.1", "0.3", "+Inf"])
    assert_label_budget(fams, "http_requests", {"route": 12, "status_code": 6})
    assert_no_id_like_values(fams)


def test_airq_recording_rules_not_empty_in_prometheus(
    prom: PrometheusClient,
    sut_urls: tuple[str, str],
    lab_rules_path: Path,
    obs_time_scale: float,
) -> None:
    pub, _ = sut_urls
    for _ in range(5):
        r = httpx.get(f"{pub}/api/v1/readings/lp-west-01", timeout=2.0)
        if r.status_code == 200:
            ReadingResponse.model_validate(r.json())

    t0 = time.time()
    prom.wait_for_scrape_after("airq-api", t0, timeout=10.0, time_scale=obs_time_scale)

    doc = yaml.safe_load(lab_rules_path.read_text(encoding="utf-8"))
    rec_names = [
        rule["record"]
        for grp in doc.get("groups", [])
        for rule in grp.get("rules", [])
        if "record" in rule
    ]
    assert rec_names
    eventually(
        lambda: all(prom.query(name).get("result") for name in rec_names),
        timeout=15.0,
        time_scale=obs_time_scale,
        description="all airq-api recording rules return non-empty vectors",
    )
    for name in rec_names:
        assert_vector_nonempty(prom.query(name), msg=f"recording rule {name} produced no data")


def test_airq_fault_injection_drives_slo_error_expression(
    prom: PrometheusClient,
    sut_urls: tuple[str, str],
    obs_time_scale: float,
) -> None:
    pub, adm = sut_urls
    try:
        httpx.post(
            f"{adm}/admin/fault",
            json={"error_rate": 1.0, "latency_ms": 0},
            timeout=2.0,
        ).raise_for_status()
        for _ in range(15):
            httpx.get(f"{pub}/api/v1/readings/lp-west-01", timeout=2.0)

        t0 = time.time()
        prom.wait_for_scrape_after("airq-api", t0, timeout=10.0, time_scale=obs_time_scale)
        eventually(
            lambda: scalar(prom.query("slo:sli_error:ratio_rate5m")) > (14.4 * 0.005),
            timeout=15.0,
            time_scale=obs_time_scale,
            description="airq-api 5m error burn rate crosses 14.4x SLO threshold",
        )
    finally:
        httpx.post(f"{adm}/admin/fault", json={"error_rate": 0.0, "latency_ms": 0}, timeout=2.0)
