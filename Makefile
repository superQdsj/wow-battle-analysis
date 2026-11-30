PYTHON ?= python3

.PHONY: test regress accept migrate-preview cache-check clean

# Development: missing caches skip tests and checks, and are reported.
test:
	$(PYTHON) tools/run_tests.py

regress:
	$(PYTHON) tools/regress.py

# Acceptance (before merging): nothing may be skipped.
accept:
	$(PYTHON) tools/run_tests.py --strict
	$(PYTHON) tools/regress.py --strict

migrate-preview:
	$(PYTHON) tools/migrate_data.py

cache-check:
	$(PYTHON) tools/cache_integrity.py

clean:
	find . -name __pycache__ -type d -prune -not -path './data/*' -exec rm -rf {} +
