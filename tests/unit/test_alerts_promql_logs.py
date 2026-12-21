from __future__ import annotations

import json

import pytest

from obs_contract.assertions import (
    assert_alert_firing,
    assert_between,
    assert_count,
    assert_json_fields,
    assert_notification,
    assert_stream_label_budget,
    assert_vector_nonempty,
    scalar,
)
from obs_contract.exceptions import ContractViolation

pytestmark = pytest.mark.unit


def test_promql_assertions() -> None:
    res = {"resultType": "vector", "result": [{"metric": {"job": "x"}, "value": [1, "0.42"]}]}
    assert len(assert_vector_nonempty(res)) == 1
    assert assert_between(scalar(res), 0.1, 0.5, name="ratio") == 0.42
    with pytest.raises(ContractViolation):
        assert_vector_nonempty({"result": []})
    with pytest.raises(ContractViolation):
        assert_between(0.9, 0.0, 0.5)


def test_alert_and_webhook_assertions() -> None:
    alerts = [
        {
            "labels": {"alertname": "SuiteHighErrorRatio", "severity": "page"},
            "annotations": {"runbook_url": "https://example.invalid/rb.md"},
            "state": "firing",
        }
    ]
    assert assert_alert_firing(alerts, "SuiteHighErrorRatio", require_runbook=True)
    with pytest.raises(ContractViolation):
        assert_alert_firing(alerts, "MissingAlert")

    webhooks = [
        {
            "status": "firing",
            "commonLabels": {"run_id": "abc"},
            "alerts": [
                {
                    "labels": {"alertname": "SuiteHighErrorRatio"},
                    "annotations": {"runbook_url": "https://example.invalid/rb.md"},
                }
            ],
        }
    ]
    assert assert_notification(webhooks, "SuiteHighErrorRatio", run_id="abc", require_runbook=True)
    with pytest.raises(ContractViolation):
        assert_notification(webhooks, "SuiteHighErrorRatio", status="resolved", run_id="abc")


def test_log_assertions() -> None:
    streams = [{"stream": {"app": "airq-api"}, "values": []}]
    assert_stream_label_budget(streams)
    with pytest.raises(ContractViolation):
        assert_stream_label_budget([{"stream": {"trace_id": "123"}, "values": []}])

    lines = [json.dumps({"level": "info", "status": 200, "run_id": "r1"})]
    parsed = assert_json_fields(lines, ("level", "status", "run_id"))
    assert parsed[0]["status"] == 200
    assert_count(lines, 1)
    with pytest.raises(ContractViolation):
        assert_count(lines, 2)
