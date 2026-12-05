# bondengine: one-command build, verify and run.
#
#   make run     build images, run the end-to-end pipeline, start API + dashboard
#   make help    list every target

COMPOSE ?= docker compose
PYTHON  ?= python3

# Files the demo writes into ./out are owned by you, not root.
export HOST_UID := $(shell id -u 2>/dev/null || echo 1000)
export HOST_GID := $(shell id -g 2>/dev/null || echo 1000)

.DEFAULT_GOAL := help
.PHONY: help run build demo up down logs ps test verify bench clean \
        install test-local dev-api dev-web

help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  \033[36m%-11s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- docker
run: build demo up ## Build, run the end-to-end pipeline, start API + dashboard
	@echo ""
	@echo "  Dashboard  http://localhost:3000"
	@echo "  API docs   http://localhost:8000/docs"
	@echo "  Reports    ./out   (prices, analytics, schedule, book build, elasticity, benchmark)"
	@echo "  Stop with  make down"

build: ## Build both images (web build also runs lint, typecheck and unit tests)
	$(COMPOSE) build

demo: ## One-shot pipeline: pricing, analytics, book build, elasticity, oracle parity, benchmark
	@mkdir -p out
	$(COMPOSE) run --rm demo

up: ## Start API and dashboard in the background and wait until both are healthy
	$(COMPOSE) up -d --wait api web

down: ## Stop and remove the containers
	$(COMPOSE) down

logs: ## Follow container logs
	$(COMPOSE) logs -f

ps: ## Show container status
	$(COMPOSE) ps

test: ## Run the full Python test suite inside the API image
	$(COMPOSE) run --rm --no-deps --entrypoint python api -m pytest -q -p no:cacheprovider

verify: ## Re-prove engine vs 50-digit oracle parity inside the API image
	$(COMPOSE) run --rm --no-deps api verify --n 500

bench: ## Throughput benchmark (100k instruments) inside the API image
	$(COMPOSE) run --rm --no-deps api bench --n 100000

clean: ## Remove containers, images and generated reports
	$(COMPOSE) down --rmi local --remove-orphans
	rm -rf out

# ----------------------------------------------------------------- local
install: ## Local setup without Docker: pinned Python deps + dashboard deps
	$(PYTHON) -m pip install -r requirements.txt
	cd web && npm ci

test-local: ## Run Python and dashboard tests locally
	PYTHONPATH=src $(PYTHON) -m pytest -q
	cd web && npm test

dev-api: ## Run the API locally on :8000
	PYTHONPATH=src $(PYTHON) -m bondengine serve --port 8000

dev-web: ## Run the dashboard dev server on :3000 (needs dev-api)
	cd web && npm run dev
