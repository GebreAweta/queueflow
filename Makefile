.PHONY: help setup dev-services dev-services-stop migrate seed backend frontend worker beat test test-backend test-frontend lint docker-up docker-down

help:
	@echo "QueueFlow commands:"
	@echo "  make migrate            Run Alembic migrations"
	@echo "  make seed               Seed demo data (development only)"
	@echo "  make backend            Start FastAPI dev server"
	@echo "  make frontend           Start Next.js dev server"
	@echo "  make worker             Start Celery worker"
	@echo "  make beat               Start Celery beat scheduler"
	@echo "  make test               Run all tests"
	@echo "  make test-backend       Run pytest suite"
	@echo "  make docker-up          Start dev stack via Docker Compose"
	@echo "  make docker-down        Stop dev stack"

migrate:
	cd backend && ../.venv/bin/python -m alembic upgrade head

seed:
	cd backend && ../.venv/bin/python -m app.core.seed

backend:
	cd backend && ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

frontend:
	cd frontend && npm run dev

worker:
	cd backend && ../.venv/bin/python -m celery -A app.workers.celery_app:celery_app worker --loglevel=INFO

beat:
	cd backend && ../.venv/bin/python -m celery -A app.workers.celery_app:celery_app beat --loglevel=INFO

test: test-backend

test-backend:
	cd backend && ../.venv/bin/python -m pytest -v

docker-up:
	docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d

docker-down:
	docker compose -f docker-compose.yml -f docker-compose.dev.yml down
