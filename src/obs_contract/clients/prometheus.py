"""Thin Prometheus HTTP API v1 client with scrape & rule-eval barriers."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from obs_contract.exceptions import ObsClientError
from obs_contract.wait import eventually


def _parse_iso(ts: str) -> float:
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    return datetime.fromisoformat(ts).timestamp()


class PrometheusClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:9090",
        *,
        transport: httpx.BaseTransport | None = None,
        timeout_s: float = 5.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(base_url=self.base_url, timeout=timeout_s, transport=transport)

    def close(self) -> None:
        self._client.close()

    def ready(self) -> bool:
        try:
            return self._client.get("/-/ready").status_code == 200
        except httpx.HTTPError:
            return False

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        resp = self._client.get(path, params=params)
        if resp.status_code >= 400:
            raise ObsClientError(f"GET {path} -> HTTP {resp.status_code}: {resp.text[:200]}")
        body: dict[str, Any] = resp.json()
        if body.get("status") != "success":
            raise ObsClientError(f"Prometheus API error on {path}: {body}")
        data: dict[str, Any] = body.get("data", {})
        return data

    def query(self, promql: str) -> dict[str, Any]:
        return self._get("/api/v1/query", params={"query": promql})

    def targets(self, state: str = "active") -> list[dict[str, Any]]:
        data = self._get("/api/v1/targets", params={"state": state})
        return list(data.get("activeTargets", []))

    def rules(self, rule_type: str | None = None) -> list[dict[str, Any]]:
        params = {"type": rule_type} if rule_type else None
        data = self._get("/api/v1/rules", params=params)
        return list(data.get("groups", []))

    def alerts(self) -> list[dict[str, Any]]:
        data = self._get("/api/v1/alerts")
        return list(data.get("alerts", []))

    def last_scrape_epoch(self, job: str) -> float:
        for t in self.targets("active"):
            if t.get("labels", {}).get("job") == job:
                ls = str(t.get("lastScrape", ""))
                if ls and not ls.startswith("0001-"):
                    return _parse_iso(ls)
        return 0.0

    def wait_for_scrape_after(
        self,
        job: str,
        t0: float,
        *,
        timeout: float = 15.0,
        time_scale: float = 1.0,
    ) -> float:
        def _check() -> float | None:
            latest = self.last_scrape_epoch(job)
            return latest if latest > t0 else None

        return eventually(
            _check,
            timeout=timeout,
            interval=0.25,
            time_scale=time_scale,
            description=f"Prometheus scrape for job={job} after {t0}",
        )

    def wait_for_eval_after(
        self,
        group: str,
        t0: float,
        *,
        timeout: float = 15.0,
        time_scale: float = 1.0,
    ) -> float:
        def _check() -> float | None:
            for g in self.rules():
                if g.get("name") == group:
                    le = str(g.get("lastEvaluation", ""))
                    if le and not le.startswith("0001-"):
                        ep = _parse_iso(le)
                        if ep > t0:
                            return ep
            return None

        return eventually(
            _check,
            timeout=timeout,
            interval=0.25,
            time_scale=time_scale,
            description=f"Prometheus rule evaluation for group={group}",
        )
