SHELL := /bin/bash

REPO_ROOT := $(shell pwd)
BACKEND_DIR := $(REPO_ROOT)/backend
COMPOSE_LOCAL := docker compose -p lms_local -f docker-compose.yml
COMPOSE_VM := docker compose -p lms_vm -f docker-compose.vm.yml

TEST_DB_PORT ?= 55432
TEST_REDIS_PORT ?= 56379

.PHONY: help up down restart logs ps seed seeds demo worker test lint validate maintenance verify env samples frontend-install frontend-check check-env check-files check compose-check test-deps backend-test

# Pick the env file and API port based on whether the Compose stack is up.
# Falls back to local development (`backend/.env`, port 8000) when Docker is
# unavailable.
COMPOSE_BACKEND_UP := $(shell docker info >/dev/null 2>&1 && docker compose -p lms_local -f docker-compose.yml ps -q backend 2>/dev/null | grep -Eq '^[0-9a-f]{12,}$$' && echo yes || echo no)
ifeq ($(COMPOSE_BACKEND_UP),yes)
DEMO_ENV_FILE := .env
DEMO_PORT := 4500
else
DEMO_ENV_FILE := backend/.env
DEMO_PORT := 8000
endif

help:
	@echo "Logs Manager - Fullstack assignment targets:"
	@echo ""
	@echo "  make up              Start local Docker Compose stack (docker-compose.yml, project: lms_local)"
	@echo "  make down            Stop and remove local Docker Compose stack"
	@echo "  make restart         Restart local Docker Compose stack"
	@echo "  make logs            Follow container logs"
	@echo "  make ps              Show container status"
	@echo "  make env             Create .env from .env.example and provision a strong INGEST_API_KEY"
	@echo "  make seed            Seed demo tenants, users, rules and sample events (idempotent)"
	@echo "  make demo            Run the brute-force simulator against the running stack"
	@echo "  make worker          Run the alert/retention/notification worker (local or Compose)"
	@echo "  make test            Run backend pytest tests"
	@echo "  make verify          Run acceptance checklist against running stack"
	@echo "  make maintenance     Run retention maintenance once"
	@echo "  make backend-shell   Shell into backend container"
	@echo "  make frontend-install  Install frontend dependencies (npm ci)"
	@echo "  make frontend-check  Frontend lint + typecheck + production build"
	@echo "  make check-env       Environment sync check (example files only; safe for CI)"
	@echo "  make check-files     File size and configuration validation"
	@echo "  make check           check-env + check-files + saas-check + frontend-check"
	@echo "  make compose-check   Validate Docker Compose files parse"
	@echo "  make saas-check      Validate render.yaml and frontend/vercel.json"
	@echo "  make saas-smoke      Smoke test a deployed SaaS URL (SAAS_BACKEND_URL, SAAS_FRONTEND_URL)"
	@echo "  make set-password    Set a user password (IDENTIFIER=email-or-username PASSWORD=...)"
	@echo "  make set-api-key     Rotate a tenant ingestion key (TENANT=... [KEY=...])"
	@echo "  make test-deps       Start only db + redis for backend tests"

up: env
	$(COMPOSE_LOCAL) up -d --build

down:
	$(COMPOSE_LOCAL) down

restart:
	$(COMPOSE_LOCAL) restart

logs:
	$(COMPOSE_LOCAL) logs -f

ps:
	$(COMPOSE_LOCAL) ps

env:
	@test -f .env || cp .env.example .env
	@python3 -c 'import pathlib,re,secrets; p=pathlib.Path(".env"); t=p.read_text(); m=re.search(r"^INGEST_API_KEY=(.*)$$", t, re.M); v=(m.group(1) if m else "").strip(); bad=(not v) or len(v)<24 or any(x in v.lower() for x in ("change_me","changeme","placeholder","dev-ingest-key","your_","example")); t=re.sub(r"^INGEST_API_KEY=.*$$", "INGEST_API_KEY="+secrets.token_hex(32), t, flags=re.M) if bad else t; p.write_text(t); print("Provisioned a strong INGEST_API_KEY in .env" if bad else "Using the existing INGEST_API_KEY from .env")'

seed: env
	@if [ "$(COMPOSE_BACKEND_UP)" = "yes" ]; then \
		echo "Seeding via Docker Compose..."; \
		$(COMPOSE_LOCAL) exec -T backend python scripts/seed_demo_data.py; \
	else \
		echo "Seeding against the local backend (backend/.env)..."; \
		cd $(BACKEND_DIR) && set -a && . ./.env && set +a && .venv/bin/python scripts/seed_demo_data.py; \
	fi

seeds: seed

demo: env
	@set -a; . ./$(DEMO_ENV_FILE); set +a; \
	python3 $(REPO_ROOT)/samples/simulator.py \
		--rate 20 --duration 15 --scenario bruteforce \
		--tenants "$${INGEST_DEFAULT_TENANT:-demoa}" \
		--url "$${DEMO_URL:-http://localhost:$(DEMO_PORT)}" \
		--api-key "$${INGEST_API_KEY:?INGEST_API_KEY missing; run make env}" \
		--syslog-host "$${DEMO_SYSLOG_HOST:-127.0.0.1}" \
		--syslog-port "$${SYSLOG_HOST_PORT:-$${SYSLOG_UDP_PORT:-514}}"

worker:
	@if [ "$(COMPOSE_BACKEND_UP)" = "yes" ]; then \
		echo "Starting worker in the Compose backend container..."; \
		$(COMPOSE_LOCAL) exec backend python -m app.worker; \
	else \
		echo "Starting local worker (Ctrl+C to stop)..."; \
		cd $(BACKEND_DIR) && set -a && . ./.env && set +a && .venv/bin/python -m app.worker; \
	fi

backend-up: up
backend-down: down
backend-ps: ps
backend-shell:
	$(COMPOSE_LOCAL) exec backend sh

backend-test:
	@cd $(BACKEND_DIR) && TEST_DATABASE_URL="postgresql+asyncpg://logs:postgres_pass@localhost:$(TEST_DB_PORT)/logs_manager_test?sslmode=disable" TEST_REDIS_PORT=$(TEST_REDIS_PORT) ./.venv/bin/python -m pytest -q

test: backend-test

frontend-install:
	cd $(REPO_ROOT)/frontend && npm ci

frontend-check:
	cd $(REPO_ROOT)/frontend && npm run lint && npx tsc -b && npm run build

check-env:
	python3 $(REPO_ROOT)/scripts/check_env_sync.py

check-files:
	@bash $(REPO_ROOT)/scripts/check_file_sizes.sh

check: check-env check-files saas-check frontend-check

compose-check:
	docker compose -p lms_local -f docker-compose.yml config -q
	BACKEND_IMAGE=example/backend INGEST_IMAGE=example/ingest FRONTEND_IMAGE=example/frontend DOMAIN=example.com docker compose -p lms_vm -f docker-compose.vm.yml config -q

saas-check:
	@python3 $(REPO_ROOT)/scripts/check_saas_config.py

saas-smoke:
	@bash $(REPO_ROOT)/scripts/smoke_saas.sh "$${SAAS_BACKEND_URL:?set SAAS_BACKEND_URL}" "$${SAAS_FRONTEND_URL:-}"

set-password:
	@test -n "$$IDENTIFIER" -a -n "$$PASSWORD" || (echo "usage: make set-password IDENTIFIER=admin@demo.local PASSWORD=..."; exit 1)
	cd $(BACKEND_DIR) && .venv/bin/python3 scripts/set_password.py "$$IDENTIFIER" "$$PASSWORD"

set-api-key:
	@test -n "$$TENANT" || (echo "usage: make set-api-key TENANT=... [KEY=...]"; exit 1)
	cd $(BACKEND_DIR) && .venv/bin/python3 scripts/set_api_key.py "$$TENANT" "$${KEY:-}"

test-deps: env
	$(COMPOSE_LOCAL) up -d db redis

backend-migrate:
	@cd $(BACKEND_DIR) && .venv/bin/python -m alembic upgrade head

maintenance:
	$(COMPOSE_LOCAL) exec -T backend python -m app.services.retention --days $${RETENTION_DAYS:-7}

validate:
	@echo "Validating configuration..."
	@test -f docker-compose.yml && echo "Compose (local): OK" || (echo "Compose (local): MISSING"; exit 1)
	@test -f docker-compose.vm.yml && echo "Compose (VM): OK" || (echo "Compose (VM): MISSING"; exit 1)
	@test -f .env.example && echo ".env.example: OK" || (echo ".env.example: MISSING"; exit 1)
	@test -f $(BACKEND_DIR)/app/main.py && echo "FastAPI app: OK" || (echo "FastAPI app: MISSING"; exit 1)
	@test -d $(REPO_ROOT)/ingest && echo "Ingest directory: OK" || (echo "Ingest dir: MISSING"; exit 1)
	@test -f $(REPO_ROOT)/samples/simulator.py && echo "Simulator: OK" || (echo "Simulator: MISSING"; exit 1)
	@echo "Validation complete"

lint:
	@bash $(REPO_ROOT)/scripts/check_file_sizes.sh
	@test -f docker-compose.yml && echo "Compose (local): OK" || (echo "Compose (local): MISSING"; exit 1)
	@test -f docker-compose.vm.yml && echo "Compose (VM): OK" || (echo "Compose (VM): MISSING"; exit 1)
	@test -f Caddyfile && echo "Caddyfile: OK" || (echo "Caddyfile: MISSING"; exit 1)

verify: env
	@set -a; . $(REPO_ROOT)/.env; set +a; \
	bash $(REPO_ROOT)/scripts/acceptance_check.sh

samples:
	@ls -la $(REPO_ROOT)/samples/