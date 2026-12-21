from __future__ import annotations

import pytest

from obs_contract.assertions import assert_alert_firing, assert_notification, scalar
from obs_contract.clients import PrometheusClient, ToxiproxyClient, WebhookSinkClient
from obs_contract.wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.resilience]


@pytest.mark.parametrize(
    ("toxic_kwargs"),
    [
        {"toxic_type": "latency", "attributes": {"latency": 1200}},
        {"toxic_type": "reset_peer", "attributes": {}},
        {"disable_proxy": True},
    ],
)
def test_scrape_path_fault_triggers_target_down_and_recovers(
    prom: PrometheusClient,
    toxiproxy: ToxiproxyClient,
    sink: WebhookSinkClient,
    obs_time_scale: float,
    toxic_kwargs: dict[str, object],
) -> None:
    sink.clear()
    with toxiproxy.toxic("exporter_scrape", **toxic_kwargs):  # type: ignore[arg-type]
        eventually(
            lambda: scalar(prom.query('up{job="synthetic-exporter"}')) == 0.0,
            timeout=10.0,
            time_scale=obs_time_scale,
            description="up==0 during Toxiproxy scrape fault",
        )
        eventually(
            lambda: assert_alert_firing(prom.alerts(), "SuiteTargetDown"),
            timeout=15.0,
            time_scale=obs_time_scale,
            description="SuiteTargetDown firing",
        )
        eventually(
            lambda: assert_notification(sink.received(path="/pager"), "SuiteTargetDown"),
            timeout=15.0,
            time_scale=obs_time_scale,
            description="SuiteTargetDown webhook delivered",
        )

    eventually(
        lambda: scalar(prom.query('up{job="synthetic-exporter"}')) == 1.0,
        timeout=10.0,
        time_scale=obs_time_scale,
        description="up==1 recovered after clearing toxic",
    )
    eventually(
        lambda: assert_notification(
            sink.received(path="/pager"), "SuiteTargetDown", status="resolved"
        ),
        timeout=20.0,
        time_scale=obs_time_scale,
        description="SuiteTargetDown resolved after recovery",
    )


def test_receiver_outage_increments_failed_notifications_and_recovers(
    prom: PrometheusClient,
    toxiproxy: ToxiproxyClient,
    sink: WebhookSinkClient,
    obs_time_scale: float,
) -> None:
    # Verify Alertmanager failure metric increments when downstream webhook proxy is disabled
    before = scalar(prom.query('alertmanager_notifications_failed_total{integration="webhook"}'))
    sink.clear()
    with (
        toxiproxy.toxic("am_webhook", disable_proxy=True),
        toxiproxy.toxic("exporter_scrape", disable_proxy=True),
    ):
        eventually(
            lambda: (
                scalar(prom.query('alertmanager_notifications_failed_total{integration="webhook"}'))
                > before
            ),
            timeout=20.0,
            time_scale=obs_time_scale,
            description="Alertmanager failed notifications counter increments",
        )
