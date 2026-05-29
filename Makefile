# Vibe — Makefile
# Common development tasks. Works on Linux/Mac/WSL.
# Windows users: use dev-up.ps1 or run commands directly.
#
# Usage:
#   make up        — first run: build images + start all services
#   make dev       — rebuild & restart (faster after first run)
#   make down      — stop all services
#   make reset     — wipe all data + rebuild from scratch
#   make test      — run integration test suite
#   make logs      — tail all service logs
#   make health    — check all service health endpoints
#   make seed      — seed AI swipe items
#   make lint      — run ruff linter on all Python services

.PHONY: up dev down reset test logs health seed lint pull-models

# ── Core lifecycle ────────────────────────────────────────────────────────────

up:
	@echo "Building and starting all services..."
	docker compose up --build -d
	@echo "Waiting for health checks (~30s)..."
	@sleep 30
	@$(MAKE) health

dev:
	@echo "Rebuilding and restarting..."
	docker compose up --build -d
	@sleep 10
	docker compose restart gateway
	@$(MAKE) health

down:
	docker compose down

reset:
	@echo "WARNING: This removes all databases and uploads!"
	@read -p "Continue? [y/N] " confirm && [ "$$confirm" = "y" ]
	docker compose down -v
	docker compose up --build -d
	@sleep 30
	@$(MAKE) health

# ── Testing ───────────────────────────────────────────────────────────────────

test:
	@echo "Running integration tests..."
	pip install -q -r requirements-test.txt
	pytest tests/ -v --tb=short

test-quick:
	pytest tests/test_auth.py tests/test_posts.py -v --tb=short

# ── Logs ─────────────────────────────────────────────────────────────────────

logs:
	docker compose logs -f

logs-gateway:
	docker compose logs -f gateway

logs-ai:
	docker compose logs -f ai-service

logs-league:
	docker compose logs -f league-service

# ── Health check ─────────────────────────────────────────────────────────────

health:
	@echo ""
	@echo "Service health:"
	@for svc in "8000/health" "8001/health" "8002/health" "8003/health" "8004/health"; do \
		port=$$(echo $$svc | cut -d/ -f1); \
		path=$$(echo $$svc | cut -d/ -f2); \
		result=$$(curl -sf http://localhost:$$port/$$path 2>/dev/null || echo '{"status":"DOWN"}'); \
		status=$$(echo $$result | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('status','?'))" 2>/dev/null || echo "?"); \
		echo "  :$$port → $$status"; \
	done
	@echo ""

# ── AI / Seed ─────────────────────────────────────────────────────────────────

seed:
	@echo "Seeding AI swipe items from content service..."
	curl -sf -X POST http://localhost:8004/admin/seed-from-content | python3 -m json.tool || true

# ── Lint ─────────────────────────────────────────────────────────────────────

lint:
	@echo "Linting all Python services..."
	ruff check services/ --select E,F,W --ignore E501
	@echo "Lint passed."

lint-fix:
	ruff check services/ --select E,F,W --ignore E501 --fix

# ── Git LFS models ────────────────────────────────────────────────────────────

pull-models:
	@echo "Pulling model weights from Git LFS..."
	git lfs pull --include="models/item_set_style_fit_cross_negative_v1/best_model.pt"
	git lfs pull --include="models/item_fit_experiments_v2/exp03_intrusion_pw2_itemcount/best_model.pt"
	git lfs pull --include="models/item_set_style_fit_intrusion_negative_v1/best_model.pt"
	git lfs pull --include="models/vibe_classifier_grouped_fashionsiglip_v1/best_model.pt"
	@echo "Models ready."

# ── Mobile app ───────────────────────────────────────────────────────────────

app:
	cd vibe-app && npx expo start

app-install:
	cd vibe-app && npm install
