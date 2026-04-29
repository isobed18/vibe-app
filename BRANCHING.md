# 🌿 PROJECT VIBE — Git Branching & Environment Strategy

> **Owner**: VIBE-ORCHESTRATOR  
> **Created**: 2026-04-08  

---

## Branch Architecture

```
main                          ← Protected. Production-ready releases only.
│
├── develop                   ← Integration branch. All agent branches merge here.
│   │
│   ├── orchestrator          ← VIBE-ORCHESTRATOR: docs/manager/, project config
│   │
│   ├── social/dev            ← VIBE-SOCIAL: backend/, tastematch/, docs/social-app/
│   │
│   └── ai/dev                ← VIBE-AI: pipeline/, experiments/, docs/ai-stylist/
│
```

### Branch Rules

| Branch | Owner | Can Modify | Cannot Touch |
|---|---|---|---|
| `main` | Orchestrator only | Merge only (from develop) | Direct commits |
| `develop` | Orchestrator only | Merge only (from agent branches) | Direct commits |
| `orchestrator` | VIBE-ORCHESTRATOR | `docs/manager/`, `CODEOWNERS`, `.gitignore`, `envs/`, `BRANCHING.md`, root config | `backend/`, `tastematch/`, `pipeline/` |
| `social/dev` | VIBE-SOCIAL | `backend/`, `tastematch/`, `docs/social-app/` | `pipeline/`, `docs/ai-stylist/`, `docs/manager/` |
| `ai/dev` | VIBE-AI | `pipeline/`, `experiments/`, `docs/ai-stylist/`, `data/brand_scrapes/` | `backend/`, `tastematch/`, `docs/social-app/`, `docs/manager/` |

### Why This Works (No Conflicts)

Each agent modifies **completely disjoint directories**. When merging into `develop`:
- `social/dev` only has changes in `backend/`, `tastematch/`, `docs/social-app/`
- `ai/dev` only has changes in `pipeline/`, `experiments/`, `docs/ai-stylist/`
- `orchestrator` only has changes in `docs/manager/`, root config files

**Result**: Fast-forward or clean 3-way merges with **zero conflicts** every time.

---

## Environment Strategy

### VIBE-SOCIAL → Python `venv`

```
Type:       Python venv (lightweight, no CUDA needed)
Location:   envs/social/.venv/
Python:     System Python 3.13.9
Setup:      .\envs\social\setup.ps1
Activate:   envs\social\.venv\Scripts\activate
Deps:       envs/social/requirements.txt
Focus:      FastAPI, PostgreSQL (asyncpg), Redis, Celery, FFmpeg bindings
```

**Why venv?** The social backend is a standard web app — no GPU/CUDA needed. A lightweight venv is faster to create and uses less disk than conda.

### VIBE-AI → Conda Environment

```
Type:       Conda environment
Name:       vibe-ai
Python:     3.11 (PyTorch compatibility)
Setup:      .\envs\ai\setup.ps1
Activate:   conda activate vibe-ai
Deps:       envs/ai/requirements.txt (after conda PyTorch install)
Focus:      PyTorch + CUDA, FashionCLIP, Playwright, Ollama SDK
```

**Why conda?** ML pipelines need GPU-accelerated PyTorch with CUDA. Conda manages the complex CUDA/cuDNN dependency tree that pip can't handle reliably. Python 3.11 is used (not 3.13) because PyTorch CUDA packages have better 3.11 support.

### Environment Isolation Diagram

```
┌─────────────────────────────────────────────────────┐
│  Project Root: c:\Users\ishak\WardrobeAware          │
│                                                       │
│  ┌───────────────────┐   ┌───────────────────┐       │
│  │  envs/social/.venv │   │  conda: vibe-ai   │       │
│  │  Python 3.13.9    │   │  Python 3.11      │       │
│  │                   │   │                   │       │
│  │  FastAPI          │   │  PyTorch+CUDA     │       │
│  │  SQLAlchemy       │   │  FashionCLIP      │       │
│  │  Redis            │   │  Playwright       │       │
│  │  Celery           │   │  Ollama SDK       │       │
│  │  asyncpg          │   │  SegFormer        │       │
│  │  websockets       │   │  BeautifulSoup    │       │
│  │  minio            │   │  FAISS            │       │
│  │                   │   │                   │       │
│  │  Activates:       │   │  Activates:       │       │
│  │  social\.venv\    │   │  conda activate   │       │
│  │  Scripts\activate  │   │  vibe-ai          │       │
│  └───────────────────┘   └───────────────────┘       │
│           │                        │                  │
│           ▼                        ▼                  │
│     backend/                 pipeline/                │
│     tastematch/              recommender/ (read)      │
│                              src/ (read)              │
│                              experiments/             │
└─────────────────────────────────────────────────────┘
```

---

## Git Workflow

### Agent Commit Cycle

```bash
# VIBE-SOCIAL working on their branch:
git checkout social/dev
# ... make changes to backend/, tastematch/, docs/social-app/ ...
git add backend/ tastematch/ docs/social-app/
git commit -m "feat(social): implement league CRUD endpoints [S2.1]"
git push origin social/dev

# VIBE-AI working on their branch:
git checkout ai/dev
# ... make changes to pipeline/, docs/ai-stylist/ ...
git add pipeline/ docs/ai-stylist/
git commit -m "feat(ai): Zara scraper v1 - 73 products scraped [A1.3]"
git push origin ai/dev
```

### Orchestrator Merge Cycle (Weekly or as needed)

```bash
# Merge agent work into develop (should always fast-forward)
git checkout develop
git merge social/dev --ff-only     # Fast-forward: no conflicts
git merge ai/dev --ff-only         # Fast-forward: no conflicts
git merge orchestrator --ff-only   # Fast-forward: no conflicts
git push origin develop

# Promote to main (at milestones)
git checkout main
git merge develop --ff-only
git push origin main
```

### Commit Message Convention

```
<type>(<scope>): <description> [<task-id>]

Types: feat, fix, docs, refactor, test, chore
Scopes: social, ai, manager, infra
Task IDs: S1.1, S2.3, A1.3, A2.2 (from roadmap)

Examples:
  feat(social): implement battle voting endpoint [S2.3]
  feat(ai): add VLM labeling pipeline with Qwen 2.5-VL [A2.2]
  docs(manager): update sync log with Week 1 review
  fix(social): handle race condition in Redis vote counter [S2.6]
  test(social): add pytest for matchmaking edge cases [S4.1]
  chore(infra): update .gitignore for video artifacts
```

---

## Quick Reference Card

| Action | Command |
|---|---|
| **VIBE-SOCIAL activate env** | `envs\social\.venv\Scripts\activate` |
| **VIBE-AI activate env** | `conda activate vibe-ai` |
| **VIBE-SOCIAL switch branch** | `git checkout social/dev` |
| **VIBE-AI switch branch** | `git checkout ai/dev` |
| **Orchestrator switch branch** | `git checkout orchestrator` |
| **Check current branch** | `git branch --show-current` |
| **See what I own** | `cat CODEOWNERS` |
| **See what's changed** | `git diff --stat develop` |
