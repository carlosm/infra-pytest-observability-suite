# Decisiones — infra-pytest-observability-suite

- **Sin `sleep()`:** `eventually()` parametrizado con `clock` y `sleep` inyectables para testeo determinista y barreras reales contra APIs de Prometheus.
- **Marcador estricto:** `pytest_collection_modifyitems` exige exactamente uno de `unit` o `integration` por test.
- **Toxiproxy + sink:** permiten probar en compose caídas de scrape, timeouts de red, reinicios e inhibición en Alertmanager sin Kubernetes.
