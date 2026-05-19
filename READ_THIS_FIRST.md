# Vibe App — Start Here

> **You are an AI coding agent. Read this file first, then follow the chain below.**

This repository is a **social fashion league app** built as a microservices system.  
Before touching any code, read the files in the order shown below.

---

## Reading order

| Order | File | Who reads it | What it covers |
|---|---|---|---|
| 1 | **This file** | Everyone | Navigation map |
| 2 | [`PROJECT_OVERVIEW.md`](PROJECT_OVERVIEW.md) | Everyone | Architecture, services, tech stack, DB schema |
| 3 | [`AGENTS.md`](AGENTS.md) | AI agents & contributors | Git workflow, coding rules, commit conventions, PR process |
| 4a | [`SOCIAL_FEATURES.md`](SOCIAL_FEATURES.md) | Working on social/backend | All social endpoints, data flow, cross-service calls |
| 4b | [`AI_FEATURES.md`](AI_FEATURES.md) | Working on AI/swipe/recommendations | Swipe system, style profile, recommendation logic |
| 5a | [`TASKS_SOCIAL.md`](TASKS_SOCIAL.md) | Social feature assignees | Prioritised task backlog for social features |
| 5b | [`TASKS_AI.md`](TASKS_AI.md) | AI feature assignees | Prioritised task backlog for AI features |

---

## 30-second project summary

- **What**: TikTok-style fashion app where users post outfit videos, rate each other, join leagues and compete in weekly "vibes" (themed challenges).
- **Stack**: FastAPI + SQLAlchemy + SQLite (per service) · Nginx gateway · React Native frontend
- **Services**: `user-service :8001` · `content-service :8002` · `league-service :8003` · `ai-service :8004` · `gateway :8000`
- **CI**: GitHub Actions — lint (ruff) + integration tests (pytest + httpx against docker-compose)
- **Branch policy**: **Never push directly to `main`**. Always `feature/` or `fix/` branch → PR → CI green → merge.

---

## Who owns what

| Domain | Files to read | Task list |
|---|---|---|
| Auth / Users / Follows / Notifications / XP | `PROJECT_OVERVIEW.md` + `SOCIAL_FEATURES.md` | `TASKS_SOCIAL.md` |
| Posts / Ratings / Vibes / Battle feed | `PROJECT_OVERVIEW.md` + `SOCIAL_FEATURES.md` | `TASKS_SOCIAL.md` |
| Leagues / Seasons / Matchups / WebSocket | `PROJECT_OVERVIEW.md` + `SOCIAL_FEATURES.md` | `TASKS_SOCIAL.md` |
| Swipe / Style profile / Recommendations | `PROJECT_OVERVIEW.md` + `AI_FEATURES.md` | `TASKS_AI.md` |

---

## Quick commands

```bash
# Start everything
docker compose up --build -d

# Run all tests
pytest tests/ -v

# Lint
ruff check services/*/user_svc/ services/*/content_svc/ services/*/league_svc/ services/*/ai_svc/ --select E,F,W --ignore E501

# Logs
docker compose logs -f user-service
```
