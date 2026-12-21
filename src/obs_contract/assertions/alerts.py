"""Prometheus/Alertmanager alert and webhook payload assertions."""

from __future__ import annotations

from typing import Any

from obs_contract.exceptions import ContractViolation


def assert_alert_firing(
    alerts: list[dict[str, Any]],
    alertname: str,
    *,
    labels: dict[str, str] | None = None,
    require_runbook: bool = False,
) -> dict[str, Any]:
    """Assert `alertname` is active/firing with optional required labels & runbook URL."""
    for alert in alerts:
        alabels = alert.get("labels", {})
        if alabels.get("alertname") != alertname:
            continue
        state = alert.get("state") or alert.get("status", {}).get("state")
        if state not in {"firing", "active"}:
            continue
        if labels and any(alabels.get(k) != v for k, v in labels.items()):
            continue
        if require_runbook and not alert.get("annotations", {}).get("runbook_url"):
            raise ContractViolation(f"Alert {alertname!r} firing without runbook_url annotation.")
        return alert
    raise ContractViolation(
        f"Expected firing alert {alertname!r} matching {labels or {}}, found {len(alerts)} alerts."
    )


def assert_notification(
    notifications: list[dict[str, Any]],
    alertname: str,
    *,
    status: str = "firing",
    run_id: str | None = None,
    require_runbook: bool = False,
) -> dict[str, Any]:
    """Assert Alertmanager webhook v4 payload includes the expected alert and status."""
    for payload in notifications:
        if payload.get("status") != status:
            continue
        if run_id and payload.get("commonLabels", {}).get("run_id") != run_id:
            continue
        for item in payload.get("alerts", []):
            if item.get("labels", {}).get("alertname") != alertname:
                continue
            if require_runbook and not item.get("annotations", {}).get("runbook_url"):
                raise ContractViolation(
                    f"Webhook notification for {alertname!r} lacks annotations.runbook_url."
                )
            return payload
    raise ContractViolation(
        f"No webhook notification status={status!r} for alertname={alertname!r} run_id={run_id!r}."
    )
