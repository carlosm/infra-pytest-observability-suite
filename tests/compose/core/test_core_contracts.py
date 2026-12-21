from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from obs_contract.assertions import (
    assert_alert_firing,
    assert_count,
    assert_json_fields,
    assert_naming,
    assert_notification,
    assert_stream_label_budget,
    parse_exposition,
    scalar,
)
from obs_contract.clients import (
    AlertmanagerClient,
    LokiClient,
    PrometheusClient,
    ToxiproxyClient,
    WebhookSinkClient,
)
from obs_contract.generators.logs import generate_loki_streams
from obs_contract.wait import eventually

pytestmark = pytest.mark.integration


def test_stack_health_and_exporter_contract(
    prom: PrometheusClient,
    toxiproxy: ToxiproxyClient,
    exporter_url: str,
) -> None:
    groups = {g["name"] for g in prom.rules()}
    assert "obs.suite.fast" in groups
    proxies = toxiproxy.proxies()
    assert {"exporter_scrape", "am_webhook"}.issubset(proxies.keys())
    raw = httpx.get(f"{exporter_url}/metrics", timeout=3.0).text
    assert_naming(parse_exposition(raw))


def test_scrape_roundtrip_with_scrape_barrier(
    prom: PrometheusClient,
    exporter_url: str,
    run_id: str,
    obs_time_scale: float,
) -> None:
    httpx.post(
        f"{exporter_url}/control",
        json={"run_id": run_id, "inc_requests": 17, "status_code": "200"},
        timeout=3.0,
    ).raise_for_status()
    t0 = time.time()
    prom.wait_for_scrape_after("synthetic-exporter", t0, timeout=10.0, time_scale=obs_time_scale)
    res = prom.query(f'obs_synthetic_requests_total{{run_id="{run_id}",status_code="200"}}')
    assert scalar(res) == 17.0


def test_alert_routing_and_inhibition(
    alertmanager: AlertmanagerClient,
    sink: WebhookSinkClient,
    run_id: str,
    obs_time_scale: float,
) -> None:
    now = datetime.now(tz=UTC)
    ends = (now + timedelta(seconds=60)).isoformat().replace("+00:00", "Z")
    # Post both page and ticket for same service+run_id: page should inhibit ticket
    alertmanager.post_alerts(
        [
            {
                "labels": {
                    "alertname": "SuitePageTest",
                    "severity": "page",
                    "service": "billing",
                    "run_id": run_id,
                },
                "annotations": {"runbook_url": "https://example.invalid/rb.md"},
                "endsAt": ends,
            },
            {
                "labels": {
                    "alertname": "SuiteTicketTest",
                    "severity": "ticket",
                    "service": "billing",
                    "run_id": run_id,
                },
                "annotations": {"runbook_url": "https://example.invalid/rb.md"},
                "endsAt": ends,
            },
        ]
    )
    eventually(
        lambda: assert_notification(
            sink.received(path="/pager", run_id=run_id),
            "SuitePageTest",
            run_id=run_id,
            require_runbook=True,
        ),
        timeout=10.0,
        time_scale=obs_time_scale,
        description="pager webhook received",
    )
    assert sink.received(path="/ticket", run_id=run_id) == []


def test_alert_pipeline_firing_to_resolved(
    prom: PrometheusClient,
    alertmanager: AlertmanagerClient,
    sink: WebhookSinkClient,
    exporter_url: str,
    run_id: str,
    obs_time_scale: float,
) -> None:
    try:
        httpx.post(
            f"{exporter_url}/control",
            json={"run_id": run_id, "error_ratio": 1.0},
            timeout=3.0,
        ).raise_for_status()
        eventually(
            lambda: assert_alert_firing(
                alertmanager.alerts(active=True),
                "SuiteHighErrorRatio",
                labels={"run_id": run_id},
                require_runbook=True,
            ),
            timeout=15.0,
            time_scale=obs_time_scale,
            description="SuiteHighErrorRatio active in Alertmanager",
        )
        eventually(
            lambda: assert_notification(
                sink.received(path="/pager", run_id=run_id),
                "SuiteHighErrorRatio",
                status="firing",
                run_id=run_id,
                require_runbook=True,
            ),
            timeout=15.0,
            time_scale=obs_time_scale,
            description="SuiteHighErrorRatio firing webhook delivered",
        )
    finally:
        httpx.post(
            f"{exporter_url}/control",
            json={"run_id": run_id, "error_ratio": 0.0},
            timeout=3.0,
        )

    eventually(
        lambda: assert_notification(
            sink.received(path="/pager", run_id=run_id),
            "SuiteHighErrorRatio",
            status="resolved",
            run_id=run_id,
        ),
        timeout=20.0,
        time_scale=obs_time_scale,
        description="SuiteHighErrorRatio resolved webhook delivered",
    )


def test_loki_push_and_json_contract(loki: LokiClient, run_id: str, obs_time_scale: float) -> None:
    now_ns = int(time.time() * 1_000_000_000) - 5_000_000_000
    streams = generate_loki_streams(
        run_id=run_id, total=10, error_ratio=0.3, base_ns=now_ns, step_ns=100_000_000
    )
    loki.push(streams)

    def _query() -> list[str] | None:
        data = loki.query_range(
            f'{{app="synthetic-api", run_id="{run_id}"}}',
            start_ns=now_ns - 5_000_000_000,
            end_ns=now_ns + 5_000_000_000,
            limit=50,
        )
        res = list(data.get("result", []))
        lines = [v[1] for st in res for v in st.get("values", [])]
        if len(lines) < 10:
            return None
        assert_stream_label_budget(res)
        return lines

    lines = eventually(_query, timeout=10.0, time_scale=obs_time_scale, description="Loki query")
    assert_count(lines, 10)
    assert_json_fields(lines, ("level", "run_id", "route", "status"))
