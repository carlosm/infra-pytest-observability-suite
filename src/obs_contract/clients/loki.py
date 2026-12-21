"""Thin Grafana Loki push & query_range client."""

from __future__ import annotations

from typing import Any

import httpx

from obs_contract.exceptions import ObsClientError


class LokiClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:3100",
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
            return self._client.get("/ready").status_code == 200
        except httpx.HTTPError:
            return False

    def push(self, streams: list[dict[str, Any]]) -> None:
        resp = self._client.post("/loki/api/v1/push", json={"streams": streams})
        if resp.status_code >= 400:
            raise ObsClientError(f"Loki push failed {resp.status_code}: {resp.text[:200]}")

    def query_range(
        self,
        logql: str,
        *,
        start_ns: int | None = None,
        end_ns: int | None = None,
        limit: int = 200,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"query": logql, "limit": limit}
        if start_ns is not None:
            params["start"] = str(start_ns)
        if end_ns is not None:
            params["end"] = str(end_ns)
        resp = self._client.get("/loki/api/v1/query_range", params=params)
        if resp.status_code >= 400:
            raise ObsClientError(f"Loki query_range failed {resp.status_code}: {resp.text[:200]}")
        body: dict[str, Any] = resp.json()
        return dict(body.get("data", {}))
