.PHONY: install dev test lint type-check format server worker review \
       docker-up docker-down docker-build-sandbox migrate help

# ── Setup ────────────────────────────────────────────────────────
install:  ## Install production dependencies
	uv sync

dev:  ## Install all dependencies (including dev)
	uv sync --dev

# ── Quality ──────────────────────────────────────────────────────
test:  ## Run the test suite
	uv run python -m pytest -v

test-cov:  ## Run tests with coverage report
	uv run python -m pytest --cov=code_reviewer --cov-report=term-missing -v

lint:  ## Run Ruff linter
	uv run ruff check src/ tests/

type-check:  ## Run mypy type checker
	uv run mypy src/

format:  ## Auto-format code with Ruff
	uv run ruff format src/ tests/
	uv run ruff check --fix src/ tests/

# ── Run ──────────────────────────────────────────────────────────
server:  ## Start the FastAPI webhook server
	uv run python main.py server

worker:  ## Start a Celery worker
	uv run python main.py worker

review:  ## Run a local review (usage: make review REPO=owner/repo PR=42)
	uv run python main.py review --repo $(REPO) --pr $(PR)

# ── Docker ───────────────────────────────────────────────────────
docker-up:  ## Start Redis + PostgreSQL via Docker Compose
	docker compose up -d redis postgres

docker-down:  ## Stop all Docker Compose services
	docker compose down

docker-build-sandbox:  ## Build the sandbox Docker image
	docker compose --profile build build sandbox

docker-build-all:  ## Build all Docker images
	docker compose build
	docker compose --profile build build sandbox

# ── Database ─────────────────────────────────────────────────────
migrate:  ## Run Alembic migrations
	uv run alembic upgrade head

migration:  ## Create a new migration (usage: make migration MSG="add foo table")
	uv run alembic revision --autogenerate -m "$(MSG)"

# ── Help ─────────────────────────────────────────────────────────
help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-22s\033[0m %s\n", $$1, $$2}'

.DEFAULT_GOAL := help
