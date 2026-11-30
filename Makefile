PYTHON ?= python3

.PHONY: test regress migrate-preview cache-check clean

test:
	$(PYTHON) -m unittest discover -s tests
	$(PYTHON) -m unittest research/phase20/test_phase20.py

regress:
	$(PYTHON) tools/regress.py

migrate-preview:
	$(PYTHON) tools/migrate_data.py

cache-check:
	$(PYTHON) tools/cache_integrity.py

clean:
	find . -name __pycache__ -type d -prune -not -path './data/*' -exec rm -rf {} +
