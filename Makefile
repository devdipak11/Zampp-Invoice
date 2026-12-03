# Matchbook AP — common tasks. On Windows without make, use: .\make.ps1 <target>
PY ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

.PHONY: setup dev test test-unit test-e2e seed data cache cache-bootstrap build docker clean

setup:            ## create venv, install backend + frontend deps, Playwright browser
	python3 -m venv .venv
	.venv/bin/pip install -r backend/requirements-dev.txt
	cd frontend && npm ci && npx playwright install chromium

dev:              ## API on :8000 (reload) + Vite on :5173
	$(PY) scripts/dev.py

test: test-unit test-e2e   ## everything: pytest (unit + golden + API + hardening) and Playwright

test-unit:
	cd backend && ../$(PY) -m pytest

test-e2e: build
	cd frontend && npx playwright test

seed:             ## reset demo data (wipe runs, restore masters)
	cd backend && ../$(PY) -m app.seed

data:             ## regenerate seed JSON, the 12 demo PDFs, scans, manifest and the bootstrap cache
	$(PY) data/generators/make_seed.py
	$(PY) data/generators/make_invoices.py
	$(PY) data/generators/make_scans.py
	$(PY) data/generators/make_cache.py --bootstrap

cache:            ## replace cached extractions with live model readings (needs GEMINI_API_KEY + LLM_MODEL)
	$(PY) data/generators/make_cache.py --live

cache-bootstrap:
	$(PY) data/generators/make_cache.py --bootstrap

build:            ## production frontend build (served by FastAPI from /)
	cd frontend && npm run build

docker:
	docker build -t matchbook-ap .

clean:
	rm -rf frontend/dist data/storage data/matchbook.db*
