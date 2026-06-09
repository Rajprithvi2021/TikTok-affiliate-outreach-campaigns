# Automated Follow-Up System — developer entrypoints
#
#   make demo       end-to-end flow against a throwaway Postgres (one command)
#   make demo-llm   the real classifier/prompt vs sample replies (needs OPENAI_API_KEY)
#   make test       run the unit tests
#   make venv       create backend/.venv and install deps
#
# Requires: Docker (for Postgres) and Python 3.11+. Picks python3.13/3.12/3.11 if present.

PY := $(shell command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3)
VENV := backend/.venv
VPY := $(VENV)/bin/python
PG_CONTAINER := followup-demo-pg
PG_PORT := 5433
DEMO_DB_URL := postgresql+asyncpg://postgres:postgres@localhost:$(PG_PORT)/postgres

.PHONY: venv test demo demo-llm pg-up pg-down

venv:
	$(PY) -m venv $(VENV)
	$(VPY) -m pip install --quiet --upgrade pip
	$(VPY) -m pip install --quiet -r backend/requirements.txt

pg-up:
	@docker rm -f $(PG_CONTAINER) >/dev/null 2>&1 || true
	@docker run -d --name $(PG_CONTAINER) -e POSTGRES_PASSWORD=postgres \
		-p $(PG_PORT):5432 postgres:16-alpine >/dev/null
	@echo "waiting for postgres..."
	@until docker exec $(PG_CONTAINER) pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done
	@echo "postgres ready on :$(PG_PORT)"

pg-down:
	@docker rm -f $(PG_CONTAINER) >/dev/null 2>&1 || true

demo: venv pg-up
	-cd backend && DATABASE_URL=$(DEMO_DB_URL) ../$(VPY) scripts/demo_system.py
	@$(MAKE) --no-print-directory pg-down

demo-llm: venv
	cd backend && ../$(VPY) scripts/demo_classifier.py

test: venv
	cd backend && ../$(VPY) -m pytest -q
