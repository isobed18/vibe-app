# 🗺️ PROJECT VIBE — MASTER ROADMAP

> **Owner**: VIBE-ORCHESTRATOR  
> **Last Updated**: 2026-04-08  
> **Status**: 🟢 Active  

---

## Timeline Overview

```
Week 1 (Apr 9–15)  ║ DESIGN & FOUNDATION
Week 2 (Apr 16–22) ║ CORE BUILD
Week 3 (Apr 23–29) ║ INTEGRATION & POLISH  
Week 4 (Apr 30–May 6) ║ TEST & DEPLOY
```

---

## Week 1 — DESIGN & FOUNDATION

### VIBE-SOCIAL (Agent 1)

| # | Task | Status | Est |
|---|---|---|---|
| S1.1 | Set up PostgreSQL + Alembic migrations | `[ ]` | 1.5 days |
| S1.2 | Implement full DB schema (users, leagues, battles, votes, video_submissions) | `[ ]` | 1.5 days |
| S1.3 | Set up Redis instance + sorted set key design | `[ ]` | 0.5 days |
| S1.4 | Define OpenAPI spec for ALL new endpoints | `[ ]` | 1 day |
| S1.5 | Set up Celery + Redis broker skeleton | `[ ]` | 0.5 days |

**Gate**: Schema review by Orchestrator before proceeding to Week 2.

### VIBE-AI (Agent 2)

| # | Task | Status | Est |
|---|---|---|---|
| A1.1 | Set up Ollama + pull Qwen 2.5-VL model | `[ ]` | 0.5 days |
| A1.2 | Write brand target YAML configs (Zara, H&M, Uniqlo) | `[ ]` | 0.5 days |
| A1.3 | Build Playwright scraper scaffold for 1 brand (Zara) | `[ ]` | 2 days |
| A1.4 | Design VLM labeling prompt + output JSON schema | `[ ]` | 1 day |
| A1.5 | Set up experiment tracking folder structure | `[ ]` | 0.5 days |

**Gate**: Scraper produces valid product data for at least 50 items from 1 brand.

### Cross-Team Dependencies (Week 1)

| From | To | What | Status |
|---|---|---|---|
| — | — | No cross-deps in Week 1 | ✅ |

---

## Week 2 — CORE BUILD

### VIBE-SOCIAL (Agent 1)

| # | Task | Status | Est |
|---|---|---|---|
| S2.1 | League CRUD endpoints + invite system | `[ ]` | 2 days |
| S2.2 | Matchmaking engine (Swiss-style pairing) | `[ ]` | 1.5 days |
| S2.3 | Battle lifecycle (create → submit → vote → resolve) | `[ ]` | 2.5 days |
| S2.4 | Video upload endpoint + FFmpeg HLS transcoding | `[ ]` | 2 days |
| S2.5 | Point calculation engine (VibeScoring) | `[ ]` | 1 day |
| S2.6 | Redis standings sync (ZADD on battle resolve) | `[ ]` | 0.5 days |

**Gate**: Complete battle lifecycle works end-to-end via API (no frontend yet).

### VIBE-AI (Agent 2)

| # | Task | Status | Est |
|---|---|---|---|
| A2.1 | Complete scraper for all 3 target brands | `[ ]` | 3 days |
| A2.2 | VLM labeling pipeline (batch image → structured JSON) | `[ ]` | 2 days |
| A2.3 | Compatibility pair extraction from "Complete the Look" data | `[ ]` | 1.5 days |
| A2.4 | Generate FashionCLIP embeddings for scraped items | `[ ]` | 1 day |
| A2.5 | Document first scraping run in training_logs.md | `[ ]` | 0.5 days |

**Gate**: ≥500 labeled compatibility pairs ready for training.

### Cross-Team Dependencies (Week 2)

| From | To | What | Status |
|---|---|---|---|
| VIBE-AI | VIBE-SOCIAL | AI Style Score API endpoint spec (TypeAwareNet scores for battle videos) | `[ ]` Pending |

---

## Week 3 — INTEGRATION & POLISH

### VIBE-SOCIAL (Agent 1)

| # | Task | Status | Est |
|---|---|---|---|
| S3.1 | WebSocket server for live league events | `[ ]` | 1.5 days |
| S3.2 | Feed endpoints (home, explore, trending) | `[ ]` | 1.5 days |
| S3.3 | Mobile: Battle viewer screen (side-by-side video) | `[ ]` | 2 days |
| S3.4 | Mobile: League standings + join flow | `[ ]` | 1.5 days |
| S3.5 | Mobile: Video recording + upload | `[ ]` | 2 days |
| S3.6 | Integrate AI Style Score into battle resolution | `[ ]` | 0.5 days |

**Gate**: Full user flow works on mobile (create league → battle → vote → see standings).

### VIBE-AI (Agent 2)

| # | Task | Status | Est |
|---|---|---|---|
| A3.1 | Incremental fine-tuning script (extend existing train.py) | `[ ]` | 2 days |
| A3.2 | Run first training experiment with brand data | `[ ]` | 1 day |
| A3.3 | Validation: compare AUC before/after brand data | `[ ]` | 0.5 days |
| A3.4 | Expose `/ai/style-score` endpoint for battle integration | `[ ]` | 1 day |
| A3.5 | Document training results in training_logs.md | `[ ]` | 0.5 days |

**Gate**: AI Style Score endpoint returns valid scores. Model AUC ≥ baseline.

### Cross-Team Dependencies (Week 3)

| From | To | What | Status |
|---|---|---|---|
| VIBE-AI | VIBE-SOCIAL | `/ai/style-score` API live and tested | `[ ]` Pending |
| VIBE-SOCIAL | VIBE-AI | Battle video frame extraction pipeline (for AI analysis) | `[ ]` Pending |

---

## Week 4 — TEST & DEPLOY

### VIBE-SOCIAL (Agent 1)

| # | Task | Status | Est |
|---|---|---|---|
| S4.1 | Integration tests (pytest) for all endpoints | `[ ]` | 2 days |
| S4.2 | Load testing with Locust (100 concurrent users) | `[ ]` | 1 day |
| S4.3 | Docker Compose: postgres, redis, fastapi, celery, minio | `[ ]` | 1.5 days |
| S4.4 | Mobile polish: animations, error handling, offline states | `[ ]` | 2 days |
| S4.5 | Closed beta deployment (10 real users) | `[ ]` | 1 day |

### VIBE-AI (Agent 2)

| # | Task | Status | Est |
|---|---|---|---|
| A4.1 | Automated weekly cron script for scraper + labeler | `[ ]` | 1 day |
| A4.2 | Model A/B testing framework | `[ ]` | 1 day |
| A4.3 | Full pipeline documentation in dataset_manifest.md | `[ ]` | 0.5 days |
| A4.4 | Second training run with expanded data | `[ ]` | 1 day |

### Final Gate: MVP Launch Checklist

- [ ] All critical endpoints pass integration tests
- [ ] Video pipeline: upload → transcode → play works end-to-end
- [ ] Battle lifecycle: create → submit → vote → resolve → points update
- [ ] AI Style Score integrated into battle resolution
- [ ] Docker Compose runs the full stack
- [ ] 10 beta users have completed at least 1 battle cycle
- [ ] No P0 blockers in either agent's blockers file

---

## Risk Register

| Risk | Impact | Mitigation |
|---|---|---|
| FFmpeg transcoding too slow on server | Battle flow delayed | Pre-transcode on client (lower quality) as fallback |
| Qwen VLM accuracy too low for labeling | Bad training data | Manual review of first 100 labels; fallback to CLIP-only labeling |
| Brand sites block scraper | No new data | Use cached/manual datasets; pivot to user-uploaded data |
| PostgreSQL migration breaks existing features | Regression | Keep SQLite as read-only fallback during transition |
| Redis downtime | Standings unavailable | PostgreSQL as fallback source of truth; Redis is cache-only |
