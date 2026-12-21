"""pytest11 plugin registering observability options, strict markers, fixtures, & diag."""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Generator, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from obs_contract.clients import (
    AlertmanagerClient,
    LokiClient,
    PrometheusClient,
    ToxiproxyClient,
    WebhookSinkClient,
)


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("obs-contract")
    group.addoption("--prom-url", default=os.getenv("OBS_PROM_URL", "http://127.0.0.1:9090"))
    group.addoption("--am-url", default=os.getenv("OBS_AM_URL", "http://127.0.0.1:9093"))
    group.addoption("--loki-url", default=os.getenv("OBS_LOKI_URL", "http://127.0.0.1:3100"))
    group.addoption(
        "--toxiproxy-url", default=os.getenv("OBS_TOXIPROXY_URL", "http://127.0.0.1:8474")
    )
    group.addoption("--sink-url", default=os.getenv("OBS_SINK_URL", "http://127.0.0.1:18080"))
    group.addoption(
        "--exporter-url", default=os.getenv("OBS_EXPORTER_URL", "http://127.0.0.1:9101")
    )
    group.addoption("--sut-url", default=os.getenv("OBS_SUT_URL", "http://127.0.0.1:8080"))
    group.addoption(
        "--sut-admin-url", default=os.getenv("OBS_SUT_ADMIN_URL", "http://127.0.0.1:8081")
    )
    group.addoption("--lab-rules", default=os.getenv("OBS_LAB_RULES", ""))
    group.addoption(
        "--obs-require-stack",
        action="store_true",
        default=os.getenv("OBS_REQUIRE_STACK", "").lower() in {"1", "true", "yes"},
        help="Fail instead of skipping when integration backends are unreachable.",
    )
    group.addoption(
        "--obs-time-scale",
        type=float,
        default=float(os.getenv("OBS_TIME_SCALE", "1.0")),
        help="Multiplier applied to all polling deadlines in slow CI runners.",
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "unit: Offline contract test (no network sockets).")
    config.addinivalue_line("markers", "integration: Live observability stack contract test.")
    config.addinivalue_line("markers", "resilience: Fault-injection / restart integration test.")
    config.addinivalue_line("markers", "airq: Integration test targeting airq-api.")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    # Only enforce unit vs integration marker hygiene inside this suite itself or when
    # marker keywords already exist; keeps external pytester/consumer suites clean unless tagged.
    for item in items:
        has_unit = item.get_closest_marker("unit") is not None
        has_int = item.get_closest_marker("integration") is not None
        if has_unit and has_int:
            raise pytest.UsageError(
                f"Test {item.nodeid} cannot be marked both 'unit' and 'integration'."
            )
        if not has_unit and not has_int:
            raise pytest.UsageError(
                f"Test {item.nodeid} must carry @pytest.mark.unit or @pytest.mark.integration."
            )


def _require_or_skip(ready: bool, name: str, require_stack: bool) -> None:
    if ready:
        return
    msg = f"Observability backend {name!r} is unreachable."
    if require_stack:
        pytest.fail(msg)
    pytest.skip(msg)


@pytest.fixture(scope="session")
def obs_time_scale(request: pytest.FixtureRequest) -> float:
    return float(request.config.getoption("--obs-time-scale"))


@pytest.fixture(scope="session")
def prom(request: pytest.FixtureRequest) -> Iterator[PrometheusClient]:
    client = PrometheusClient(str(request.config.getoption("--prom-url")))
    _require_or_skip(
        client.ready(), "prometheus", bool(request.config.getoption("--obs-require-stack"))
    )
    yield client
    client.close()


@pytest.fixture(scope="session")
def alertmanager(request: pytest.FixtureRequest) -> Iterator[AlertmanagerClient]:
    client = AlertmanagerClient(str(request.config.getoption("--am-url")))
    _require_or_skip(
        client.ready(), "alertmanager", bool(request.config.getoption("--obs-require-stack"))
    )
    yield client
    client.close()


@pytest.fixture(scope="session")
def loki(request: pytest.FixtureRequest) -> Iterator[LokiClient]:
    client = LokiClient(str(request.config.getoption("--loki-url")))
    _require_or_skip(client.ready(), "loki", bool(request.config.getoption("--obs-require-stack")))
    yield client
    client.close()


@pytest.fixture(scope="session")
def toxiproxy(request: pytest.FixtureRequest) -> Iterator[ToxiproxyClient]:
    client = ToxiproxyClient(str(request.config.getoption("--toxiproxy-url")))
    _require_or_skip(
        client.ready(), "toxiproxy", bool(request.config.getoption("--obs-require-stack"))
    )
    yield client
    client.reset()
    client.close()


@pytest.fixture(scope="session")
def sink(request: pytest.FixtureRequest) -> Iterator[WebhookSinkClient]:
    client = WebhookSinkClient(str(request.config.getoption("--sink-url")))
    _require_or_skip(
        client.ready(), "webhook-sink", bool(request.config.getoption("--obs-require-stack"))
    )
    client.clear()
    yield client
    client.close()


@pytest.fixture(scope="session")
def exporter_url(request: pytest.FixtureRequest) -> str:
    url = str(request.config.getoption("--exporter-url")).rstrip("/")
    try:
        ok = httpx.get(f"{url}/healthz", timeout=2.0).status_code == 200
    except httpx.HTTPError:
        ok = False
    _require_or_skip(
        ok, "synthetic-exporter", bool(request.config.getoption("--obs-require-stack"))
    )
    return url


@pytest.fixture(scope="session")
def sut_urls(request: pytest.FixtureRequest) -> tuple[str, str]:
    pub = str(request.config.getoption("--sut-url")).rstrip("/")
    adm = str(request.config.getoption("--sut-admin-url")).rstrip("/")
    try:
        ok = httpx.get(f"{adm}/healthz", timeout=2.0).status_code == 200
    except httpx.HTTPError:
        ok = False
    _require_or_skip(ok, "airq-api", bool(request.config.getoption("--obs-require-stack")))
    return pub, adm


@pytest.fixture(scope="session")
def lab_rules_path(request: pytest.FixtureRequest) -> Path:
    raw = str(request.config.getoption("--lab-rules"))
    if raw:
        p = Path(raw)
        if p.is_file():
            return p
    default = Path("lab/charts/airq-api/rules/airq-api.rules.yaml")
    if default.is_file():
        return default
    pytest.skip("Lab rules file not available (pass --lab-rules).")
    raise AssertionError("unreachable")


@pytest.fixture
def run_id() -> str:
    return uuid.uuid4().hex[:10]


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[Any]
) -> Generator[None, Any, None]:
    """Attach live Prometheus/AM/Toxiproxy/Sink snapshot when an integration test fails."""
    outcome = yield
    rep: pytest.TestReport = outcome.get_result()
    if rep.when != "call" or not rep.failed:
        return
    if item.get_closest_marker("integration") is None:
        return

    cfg = item.config
    diag: dict[str, Any] = {}
    for key, opt, path in [
        ("prom_targets", "--prom-url", "/api/v1/targets?state=active"),
        ("prom_alerts", "--prom-url", "/api/v1/alerts"),
        ("am_alerts", "--am-url", "/api/v2/alerts"),
        ("toxiproxy", "--toxiproxy-url", "/proxies"),
        ("sink", "--sink-url", "/received"),
    ]:
        base = str(cfg.getoption(opt)).rstrip("/")
        try:
            r = httpx.get(f"{base}{path}", timeout=2.0)
            diag[key] = r.json() if r.status_code < 400 else f"HTTP {r.status_code}"
        except Exception as exc:
            diag[key] = f"unreachable ({exc})"

    rep.sections.append(
        ("obs-contract diagnostics", json.dumps(diag, indent=2, default=str)[:4000])
    )
