"""HTTP client querying captured Alertmanager webhooks from obs-webhook-sink."""

from __future__ import annotations

from typing import Any

import httpx

from obs_contract.exceptions import ObsClientError


class WebhookSinkClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:18080",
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
            return self._client.get("/healthz").status_code == 200
        except httpx.HTTPError:
            return False

    def received(
        self, *, path: str | None = None, run_id: str | None = None
    ) -> list[dict[str, Any]]:
        params: dict[str, str] = {}
        if path:
            params["path"] = path
        if run_id:
            params["run_id"] = run_id
        resp = self._client.get("/received", params=params)
        if resp.status_code >= 400:
            raise ObsClientError(f"GET /received failed {resp.status_code}: {resp.text}")
        return list(resp.json().get("items", []))

    def clear(self) -> None:
        resp = self._client.post("/clear")
        if resp.status_code >= 400:
            raise ObsClientError(f"POST /clear failed {resp.status_code}: {resp.text}")
