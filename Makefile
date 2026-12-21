.PHONY: lint unit up down integration clean

PYTHON ?= .venv/bin/python
PYTEST ?= .venv/bin/pytest

lint:
	.venv/bin/ruff check src tests
	.venv/bin/mypy src tests

unit:
	.venv/bin/coverage run -m pytest -m unit --disable-socket && .venv/bin/coverage report -m --fail-under=70

up:
	docker compose -f compose/compose.yaml up -d --build

down:
	docker compose -f compose/compose.yaml down -v

integration:
	$(PYTEST) -m "integration and not airq" --obs-require-stack

clean:
	rm -rf reports .pytest_cache .mypy_cache .ruff_cache .hypothesis .coverage
