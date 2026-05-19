# Vibe App — Agent & Contributor Guide

> Rules for all AI coding agents and human contributors.  
> **Read `READ_THIS_FIRST.md` before this file.**

---

## The Golden Rules

1. **Never push directly to `main`**. Always branch → PR → CI green → merge.
2. **Run `ruff` before every commit**. Zero lint errors required.
3. **Tests must pass** on your branch before requesting merge.
4. **One concern per PR**. Don't mix feature + bugfix + refactor.
5. **Add `X-Request-ID`** to any new inter-service HTTP call.

---

## Branch Naming

```
feature/<short-description>   # new functionality
fix/<short-description>       # bug or CI fix
refactor/<short-description>  # internal restructure, no behaviour change
docs/<short-description>      # documentation only
```

Examples:
- `feature/post-comments`
- `fix/league-ws-disconnect`
- `refactor/content-service-async`

---

## Commit Message Convention

Follow [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <short summary>

<optional body>

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>
```

Types: `feat` · `fix` · `refactor` · `test` · `docs` · `chore` · `ci`  
Scopes: `user-svc` · `content-svc` · `league-svc` · `ai-svc` · `gateway` · `ci` · `tests`

```bash
# Example
git commit -m "feat(league-svc): add season reward distribution endpoint

Distributes XP and RP to all league members when a season closes.
Top 10%: +200 RP +500 XP. Top 25%: +100 RP +250 XP. Others: +50 XP.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>"
```

---

## Git Workflow

```bash
# 1. Start from latest main
git checkout main && git pull origin main

# 2. Create your branch
git checkout -b feature/my-feature

# 3. Work, lint, test locally
ruff check services/*/SERVICE_svc/ --select E,F,W --ignore E501
pytest tests/ -v --tb=short

# 4. Commit with conventional message
git add <specific files>  # never `git add .` blindly
git commit -m "feat(scope): description"

# 5. Push branch
git push -u origin feature/my-feature

# 6. Open PR via gh CLI
gh pr create --base main --head feature/my-feature \
  --title "feat: description" \
  --reviewer yusufduman78 \
  --body "## Summary\n...\n## Test plan\n- [ ] CI passes"

# 7. Wait for CI to go green before requesting review
# 8. Squash-merge after approval
```

---

## Lint Rules

Run before every commit:

```bash
ruff check \
  services/user-service/user_svc/ \
  services/content-service/content_svc/ \
  services/league-service/league_svc/ \
  services/ai-service/ai_svc/ \
  services/user-service/main.py \
  services/content-service/main.py \
  services/league-service/main.py \
  services/ai-service/main.py \
  --select E,F,W --ignore E501
```

Critical rules enforced:
- **E712**: Use `.is_(True)` / `.is_(False)` in SQLAlchemy filters, never `== True`
- **F401**: Remove unused imports
- **E741**: No ambiguous variable names (`l`, `O`, `I`)

---

## Code Patterns — Must Follow

### Adding a new endpoint

```python
# 1. Router file: use explicit dict construction, never model_validate(orm_obj)
#    when the ORM model has relationships
return LeagueOut(**_to_dict(league), member_count=count)  # GOOD
return LeagueOut.model_validate(league)                   # DANGEROUS if relationships exist

# 2. All SQLAlchemy boolean filters use .is_()
db.query(Post).filter(Post.is_active.is_(True))           # GOOD
db.query(Post).filter(Post.is_active == True)             # LINT ERROR

# 3. Inter-service calls always have fallback
def fetch_user_profiles(ids):
    try:
        resp = httpx.get(f"{USER_SERVICE_URL}/internal/users", ...)
        if resp.status_code == 200:
            return resp.json()
    except Exception as exc:
        logger.warning("fetch_user_profiles failed: %s", exc)
    return {}  # caller handles empty dict gracefully

# 4. New cross-service refs use plain String (no FK)
class Matchup(Base):
    challenger_post_id = Column(String, nullable=True)   # GOOD — cross-service ref
    # NOT: challenger_post_id = Column(String, ForeignKey("posts.id"))  ← different DB!
```

### Adding a new service endpoint — checklist

- [ ] Router registered in `main.py`
- [ ] Pydantic schema validated with `from_attributes = True` only if no relationships
- [ ] Auth dependency added: `user_id: str = Depends(get_current_user_id)`
- [ ] 404 returned for not-found resources
- [ ] 403 returned for authorization failures
- [ ] No bare `Exception` raises — use `HTTPException`

### Adding tests

```python
# Integration tests use session-scoped fixtures from conftest.py
# All test emails MUST use @example.com (email-validator rejects .test TLD)
# Never import from other test files — define helpers inline

def random_suffix(n=6) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=n))
```

---

## How to Revive Context Fast

If you're picking up this project cold, do this in order:

```bash
# 1. See what branches/PRs are open
git branch -r
gh pr list

# 2. See recent commits
git log --oneline -15

# 3. Check CI status
gh run list --limit 5

# 4. Run tests to see current state
docker compose up -d && pytest tests/ -v --tb=short

# 5. Read task files
cat TASKS_SOCIAL.md
cat TASKS_AI.md
```

Then read `PROJECT_OVERVIEW.md` → `SOCIAL_FEATURES.md` or `AI_FEATURES.md` depending on your task.

---

## PR Review Checklist

Before approving a PR, verify:

- [ ] CI is green (lint + all tests pass)
- [ ] No direct SQLite cross-service ForeignKeys
- [ ] No `== True` / `== False` in SQLAlchemy filters
- [ ] No stack traces leaking in HTTP responses (middleware catches them)
- [ ] New inter-service calls have fallback/graceful degradation
- [ ] Commit messages follow conventional commits
- [ ] Test emails use `@example.com`

---

## Reviewer

Default PR reviewer: **yusufduman78**

Add with: `gh pr create --reviewer yusufduman78 ...`
