"""Thin httpx clients for Prometheus, Alertmanager, Loki, Toxiproxy, and webhook sink."""

from obs_contract.clients.alertmanager import AlertmanagerClient
from obs_contract.clients.loki import LokiClient
from obs_contract.clients.prometheus import PrometheusClient
from obs_contract.clients.sink import WebhookSinkClient
from obs_contract.clients.toxiproxy import ToxiproxyClient

__all__ = [
    "AlertmanagerClient",
    "LokiClient",
    "PrometheusClient",
    "ToxiproxyClient",
    "WebhookSinkClient",
]
