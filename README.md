# Infra Pytest Observability Suite (`pytest-obs-contract`)

[![CI](https://github.com/carlosm/infra-pytest-observability-suite/actions/workflows/ci.yml/badge.svg)](https://github.com/carlosm/infra-pytest-observability-suite/actions/workflows/ci.yml)

> **Test the monitoring, not just the app** — a reusable pytest plugin (`pytest11`) and runtime resilience suite that proves Prometheus metrics, SLO recording rules, Alertmanager routes, and Loki logs actually work under scrape timeouts, dropped packets, and fault injection.

Paired directly with [k8s-gitops-observability-lab](https://github.com/carlosm/k8s-gitops-observability-lab) (`airq-api` SUT & SLO recording rules) and [agentic-ops-toolkit](https://github.com/carlosm/agentic-ops-toolkit).

## Architecture

```mermaid
flowchart LR
  P[pytest + obs_contract plugin] --> PC[Prom / AM / Loki / Sink httpx clients]
  PC --> PROM[Prometheus v3.1.0 - 1s scrape & eval]
  PROM -->|Toxiproxy :19101| EXP[obs-synthetic-exporter & airq-api]
  PROM --> AM[Alertmanager v0.28.1]
  AM -->|Toxiproxy :19094| SINK[obs-webhook-sink /pager & /ticket]
  PC --> LOKI[Loki v3.3.2]
```

## Contract & Resilience Coverage

| Contract / Suite | Marker | What It Proves |
|---|---|---|
| Exposition & cardinality budgets | `unit` + `integration` | RED metric naming, `_total` counters, `0.3s` SLO histogram bucket, UUID/IP/ID rejection in route labels |
| Recording rule continuity | `airq` | Every recording rule expression from `k8s-gitops-observability-lab` returns live vectors (catches silent metric renames) |
| Alert pipeline & inhibition | `integration` | Firing -> Alertmanager webhook `/pager` with `runbook_url` -> `resolved`; `page` inhibits `ticket` for same service+`run_id` |
| Scrape & webhook fault injection | `resilience` | Toxiproxy `latency > scrape_timeout`, `reset_peer`, and `proxy_disabled` trigger `SuiteTargetDown`, increment `alertmanager_notifications_failed_total`, and auto-recover |
| Loki structured logging | `integration` | Seeded JSON log lines pushed cleanly with bounded stream labels and exact line counts |

## Determinism Policy

- Zero `time.sleep()` calls: tests synchronize on `eventually()` with Prometheus `lastScrape` / `lastEvaluation` barriers and `--obs-time-scale`.
- Per-test `run_id` label isolates metrics, alerts, logs, and webhook payloads across runs.
- Context-managed `toxiproxy.toxic()` and `alertmanager.silence()` always reset clean on teardown.

## Quickstart

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"

# Offline unit suite (network-free, enforced with --disable-socket)
.venv/bin/pytest -m unit --disable-socket --cov=obs_contract

# Full live Docker Compose stack (Prometheus, Alertmanager, Loki, Toxiproxy)
docker compose -f compose/compose.yaml up -d --build
.venv/bin/pytest -m "integration and not airq" --obs-require-stack
```
