from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pytest

from obs_contract.clients import (
    AlertmanagerClient,
    LokiClient,
    PrometheusClient,
    ToxiproxyClient,
    WebhookSinkClient,
)
from obs_contract.exceptions import ObsClientError
from obs_contract.generators.exporter import SyntheticExporterState
from obs_contract.generators.logs import generate_loki_streams
from obs_contract.generators.schedule import spread_flags
from obs_contract.sinks.webhook import SinkStore
from obs_contract.wait import eventually

pytestmark = pytest.mark.unit


def test_deterministic_spread_and_loki_logs() -> None:
    flags = spread_flags(100, 0.07)
    assert len(flags) == 100
    assert sum(flags) == 7
    assert spread_flags(0, 0.5) == []
    with pytest.raises(ValueError):
        spread_flags(-1, 0.5)
    with pytest.raises(ValueError):
        spread_flags(10, 1.5)

    s1 = generate_loki_streams(run_id="r1", total=10, error_ratio=0.3, seed=99)
    s2 = generate_loki_streams(run_id="r1", total=10, error_ratio=0.3, seed=99)
    assert s1 == s2
    assert len(s1[0]["values"]) == 10


def test_synthetic_exporter_state_updates_and_resets() -> None:
    st = SyntheticExporterState()
    st.apply_control(
        {
            "run_id": "r1",
            "error_ratio": 1.0,
            "inc_requests": 5,
            "status_code": "500",
            "observe_seconds": 0.25,
        }
    )
    txt = st.render_metrics().decode("utf-8")
    assert 'obs_synthetic_error_ratio{run_id="r1"} 1.0' in txt
    assert (
        'obs_synthetic_requests_total{route="/api/v1/readings",run_id="r1",status_code="500"} 5.0'
        in txt
    )
    st.apply_control({"reset": True})
    assert "5.0" not in st.render_metrics().decode("utf-8")


def test_eventually_uses_fake_clock_and_surfaces_last_error() -> None:
    now = [0.0]

    def fake_clock() -> float:
        return now[0]

    def fake_sleep(dt: float) -> None:
        now[0] += dt

    attempts = [0]

    def flaky() -> str | None:
        attempts[0] += 1
        if attempts[0] < 3:
            raise ValueError("not ready yet")
        return "ready"

    assert (
        eventually(flaky, timeout=2.0, interval=0.5, clock=fake_clock, sleep=fake_sleep) == "ready"
    )
    assert now[0] == 1.0

    def always_bad() -> str | None:
        raise ValueError("not ready yet")

    with pytest.raises(TimeoutError, match="ValueError: not ready yet"):
        eventually(
            always_bad,
            timeout=0.5,
            interval=0.2,
            clock=fake_clock,
            sleep=fake_sleep,
        )


def test_prometheus_client_scrape_and_eval_barriers() -> None:
    scrapes = [
        "2026-12-20T10:00:00Z",
        "2026-12-20T10:00:02Z",
    ]
    evals = [
        "2026-12-20T10:00:00Z",
        "2026-12-20T10:00:03Z",
    ]
    t_idx = [0]
    e_idx = [0]

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/-/ready":
            return httpx.Response(200)
        if req.url.path == "/api/v1/targets":
            idx = min(t_idx[0], len(scrapes) - 1)
            t_idx[0] += 1
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {
                        "activeTargets": [
                            {"labels": {"job": "airq-api"}, "lastScrape": scrapes[idx]}
                        ]
                    },
                },
            )
        if req.url.path == "/api/v1/rules":
            idx = min(e_idx[0], len(evals) - 1)
            e_idx[0] += 1
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {"groups": [{"name": "slo", "lastEvaluation": evals[idx]}]},
                },
            )
        if req.url.path == "/api/v1/alerts":
            return httpx.Response(200, json={"status": "success", "data": {"alerts": []}})
        return httpx.Response(500, text="boom")

    pc = PrometheusClient(transport=httpx.MockTransport(handler))
    assert pc.ready() is True
    assert pc.alerts() == []
    t0 = datetime.fromisoformat("2026-12-20T10:00:01+00:00").astimezone(UTC).timestamp()
    assert pc.wait_for_scrape_after("airq-api", t0, timeout=5.0) > t0
    assert pc.wait_for_eval_after("slo", t0, timeout=5.0) > t0
    with pytest.raises(ObsClientError):
        pc.query("bad")
    pc.close()


def test_loki_sink_am_toxiproxy_clients_with_mock_transport() -> None:
    loki = LokiClient(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={"data": {"result": []}} if "query_range" in req.url.path else {},
            )
        )
    )
    assert loki.ready() is True
    loki.push([{"stream": {"app": "x"}, "values": [["1", "hi"]]}])
    assert loki.query_range('{app="x"}', start_ns=1, end_ns=2) == {"result": []}
    loki.close()

    sink = WebhookSinkClient(
        transport=httpx.MockTransport(
            lambda req: (
                httpx.Response(200, json={"items": [{"status": "firing"}]})
                if req.url.path == "/received"
                else httpx.Response(200)
            )
        )
    )
    assert sink.ready() is True
    assert len(sink.received(path="/pager", run_id="r1")) == 1
    sink.clear()
    sink.close()

    toxi_calls: list[tuple[str, str]] = []

    def toxi_handler(req: httpx.Request) -> httpx.Response:
        toxi_calls.append((req.method, req.url.path))
        if req.url.path == "/proxies":
            return httpx.Response(200, json={"exporter_scrape": {"enabled": True}})
        return httpx.Response(200, json={"name": "injected"})

    tc = ToxiproxyClient(transport=httpx.MockTransport(toxi_handler))
    assert "exporter_scrape" in tc.proxies()
    with (
        pytest.raises(RuntimeError),
        tc.toxic("exporter_scrape", toxic_type="latency", attributes={"latency": 1200}),
    ):
        raise RuntimeError("boom inside block")
    with tc.toxic("exporter_scrape", disable_proxy=True):
        pass
    assert ("POST", "/reset") in toxi_calls
    tc.close()

    am_calls: list[tuple[str, str]] = []

    def am_handler(req: httpx.Request) -> httpx.Response:
        am_calls.append((req.method, req.url.path))
        if req.url.path == "/api/v2/silences":
            return httpx.Response(200, json={"silenceID": "sil-1"})
        if req.url.path == "/api/v2/alerts" and req.method == "GET":
            return httpx.Response(200, json=[])
        return httpx.Response(200)

    ac = AlertmanagerClient(transport=httpx.MockTransport(am_handler))
    assert ac.ready() is True
    assert ac.alerts() == []
    ac.post_alerts([{"labels": {"alertname": "A"}}])
    with ac.silence([{"name": "run_id", "value": "r1", "isRegex": False}]) as sid:
        assert sid == "sil-1"
    assert ("DELETE", "/api/v2/silence/sil-1") in am_calls
    ac.close()


def test_sink_store_isolation_and_clear() -> None:
    store = SinkStore()
    store.record("/pager", {"commonLabels": {"run_id": "a"}, "status": "firing"})
    store.record("/ticket", {"commonLabels": {"run_id": "b"}, "status": "firing"})
    assert len(store.received(path="/pager", run_id="a")) == 1
    assert len(store.received(run_id="b")) == 1
    store.clear()
    assert store.received() == []
    assert json.dumps([]) == "[]"
