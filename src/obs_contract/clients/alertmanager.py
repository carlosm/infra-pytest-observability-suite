"""Thin Alertmanager HTTP API v2 client with auto-expiring silence helper."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from obs_contract.exceptions import ObsClientError


class AlertmanagerClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:9093",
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

    def alerts(self, *, active: bool = True, silenced: bool = False) -> list[dict[str, Any]]:
        resp = self._client.get(
            "/api/v2/alerts",
            params={"active": str(active).lower(), "silenced": str(silenced).lower()},
        )
        if resp.status_code >= 400:
            raise ObsClientError(f"Alertmanager alerts error {resp.status_code}: {resp.text}")
        return list(resp.json())

    def post_alerts(self, alerts: list[dict[str, Any]]) -> None:
        resp = self._client.post("/api/v2/alerts", json=alerts)
        if resp.status_code >= 400:
            raise ObsClientError(f"POST /api/v2/alerts failed {resp.status_code}: {resp.text}")

    def create_silence(
        self,
        matchers: list[dict[str, Any]],
        *,
        duration_s: int = 300,
        comment: str = "pytest-obs-contract silence",
    ) -> str:
        now = datetime.now(tz=UTC)
        payload = {
            "matchers": matchers,
            "startsAt": now.isoformat().replace("+00:00", "Z"),
            "endsAt": (now + timedelta(seconds=duration_s)).isoformat().replace("+00:00", "Z"),
            "createdBy": "obs-contract",
            "comment": comment,
        }
        resp = self._client.post("/api/v2/silences", json=payload)
        if resp.status_code >= 400:
            raise ObsClientError(f"POST /api/v2/silences failed {resp.status_code}: {resp.text}")
        return str(resp.json()["silenceID"])

    def expire_silence(self, silence_id: str) -> None:
        resp = self._client.delete(f"/api/v2/silence/{silence_id}")
        if resp.status_code >= 400 and resp.status_code != 404:
            raise ObsClientError(f"DELETE silence failed {resp.status_code}: {resp.text}")

    @contextmanager
    def silence(
        self,
        matchers: list[dict[str, Any]],
        *,
        duration_s: int = 300,
        comment: str = "pytest-obs-contract silence",
    ) -> Iterator[str]:
        sid = self.create_silence(matchers, duration_s=duration_s, comment=comment)
        try:
            yield sid
        finally:
            self.expire_silence(sid)
