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
| **Swipe / Style embeddings / Scraping / Telegram labeling** | `PROJECT_OVERVIEW.md` + `AI_FEATURES.md` | **`TASKS_AI.md` ← AI team starts here** |

> **Current focus**: AI team is building the style-based data pipeline (scraping + Telegram approval bot).  
> Social service is stable and in PR — AI work is the active track.

---

## AI Team - Fast Onboarding

**What you're building first**: a vibe-aware data pipeline for style understanding.

The model goal is not generic fashion compatibility. The goal is to learn whether an image or outfit is compatible with a requested app "vibe" such as `old_money`, `streetwear`, `dark_academia`, `techwear`, or `clean_girl`.

**Start with**: `TASKS_AI.md` -> TASK-AI-01 (vibe taxonomy), then dataset discovery, scraping, dedup, Telegram human review, optional local VLM descriptions, and model training.

**Primary candidate sources**:
- Pinterest-style boards/search results
- Google Images via a compliant provider such as SerpAPI
- Fashion/editorial sites and brand lookbooks when allowed
- Existing datasets such as Polyvore, Fashionpedia, and DeepFashion as supplemental baselines

**Key env vars to set** (copy `.env.example` -> `.env`):
```
TELEGRAM_BOT_TOKEN          # create via @BotFather
TELEGRAM_APPROVAL_CHAT_ID   # private Telegram review group/channel ID
SERPAPI_KEY                 # optional, for Google Images through SerpAPI
OLLAMA_HOST                 # optional local VLM, default http://localhost:11434
VLM_MODEL                   # optional, e.g. qwen2.5-vl:7b
```

---

## Quick commands

```bash
# Start everything
docker compose up --build -d

# Run all tests (gateway must be up first)
pytest tests/ -v --tb=short

# Lint (zero errors required before any commit)
ruff check \
  services/user-service/user_svc/ \
  services/content-service/content_svc/ \
  services/league-service/league_svc/ \
  services/ai-service/ai_svc/ \
  --select E,F,W --ignore E501

# Logs
docker compose logs -f user-service

# Check CI status
gh run list --limit 5

# Open PR (always from a feature/ or fix/ branch)
gh pr create --base main --reviewer yusufduman78
```

---

## CI / Test quick reference

| What | Where |
|---|---|
| CI pipeline | `.github/workflows/ci.yml` |
| Test suite | `tests/` (4 files, ~50 tests) |
| Shared fixtures | `tests/conftest.py` |
| Auth tests | `tests/test_auth_flow.py` |
| League/battle tests | `tests/test_battle_flow.py` |
| Gateway routing tests | `tests/test_gateway_routes.py` |
| Production-readiness tests | `tests/test_production.py` |

**Key rules for test authors:**
- Test emails → `@example.com` only (email-validator rejects `.test` TLD)
- Never hardcode `localhost` ports — use `client` fixture (points at gateway `:8000`)
- Direct service ports (`8001–8004`) only in `TestHealthEndpoints` parametrize
- See `AGENTS.md → CI Pipeline` for full details

---

## Branch protection status

> ⚠️ Real branch protection requires **public repo** or **GitHub Pro** (private + free = no API access).
>
> Currently enforced via `.github/workflows/protect-main.yml` — fails CI when a direct push (single-parent commit) to `main` is detected.
>
> **Never push directly to `main`.** Always: `feature/` or `fix/` branch → PR → CI green → merge.
