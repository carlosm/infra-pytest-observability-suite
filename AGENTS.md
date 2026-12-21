# AGENTS.md — infra-pytest-observability-suite

Reusable pytest plugin (`pytest-obs-contract`) + Docker Compose resilience suite for Prometheus, Alertmanager, Loki, and Toxiproxy.

## Rules
- Keep `tests/unit/` 100% network-free (enforced with `--disable-socket` in CI).
- Never use `time.sleep()` in tests or assertions; always use `obs_contract.wait.eventually()` with Prometheus `lastScrape`/`lastEvaluation` barriers.
- Every test must carry exactly one of `@pytest.mark.unit` or `@pytest.mark.integration`.
