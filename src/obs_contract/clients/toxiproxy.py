"""Toxiproxy HTTP admin client with context-managed fault injection and guaranteed reset."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx

from obs_contract.exceptions import ObsClientError


class ToxiproxyClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8474",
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
            return self._client.get("/version").status_code == 200
        except httpx.HTTPError:
            return False

    def proxies(self) -> dict[str, Any]:
        resp = self._client.get("/proxies")
        if resp.status_code >= 400:
            raise ObsClientError(f"GET /proxies failed {resp.status_code}: {resp.text}")
        return dict(resp.json())

    def set_enabled(self, proxy: str, enabled: bool) -> None:
        resp = self._client.post(f"/proxies/{proxy}", json={"enabled": enabled})
        if resp.status_code >= 400:
            raise ObsClientError(f"Toggle proxy {proxy} failed {resp.status_code}: {resp.text}")

    def add_toxic(
        self,
        proxy: str,
        *,
        toxic_type: str,
        attributes: dict[str, Any],
        name: str = "injected",
        stream: str = "downstream",
        toxicity: float = 1.0,
    ) -> dict[str, Any]:
        payload = {
            "name": name,
            "type": toxic_type,
            "stream": stream,
            "toxicity": toxicity,
            "attributes": attributes,
        }
        resp = self._client.post(f"/proxies/{proxy}/toxics", json=payload)
        if resp.status_code >= 400:
            raise ObsClientError(f"Add toxic on {proxy} failed {resp.status_code}: {resp.text}")
        return dict(resp.json())

    def remove_toxic(self, proxy: str, name: str = "injected") -> None:
        resp = self._client.delete(f"/proxies/{proxy}/toxics/{name}")
        if resp.status_code >= 400 and resp.status_code != 404:
            raise ObsClientError(f"Delete toxic on {proxy} failed {resp.status_code}: {resp.text}")

    def reset(self) -> None:
        resp = self._client.post("/reset")
        if resp.status_code >= 400:
            raise ObsClientError(f"POST /reset failed {resp.status_code}: {resp.text}")

    @contextmanager
    def toxic(
        self,
        proxy: str,
        *,
        toxic_type: str | None = None,
        attributes: dict[str, Any] | None = None,
        disable_proxy: bool = False,
        name: str = "injected",
    ) -> Iterator[None]:
        """Inject fault into proxy and always restore proxy cleanliness on exit."""
        try:
            if disable_proxy:
                self.set_enabled(proxy, False)
            elif toxic_type:
                self.add_toxic(
                    proxy,
                    toxic_type=toxic_type,
                    attributes=attributes or {},
                    name=name,
                )
            yield
        finally:
            self.reset()
