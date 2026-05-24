# Project Vibe - Master Roadmap

> Owner: VIBE-ORCHESTRATOR
> Last updated: 2026-05-19

## Current AI Direction

VIBE-AI now targets vibe-conditioned style understanding:

```text
image or outfit + vibe -> compatible | non-compatible | uncertain
```

Prior TypeAwareNet, FashionCLIP, and Polyvore work remains useful as baseline/reference material, but the AI roadmap should no longer optimize only for generic outfit compatibility.

---

## VIBE-AI Roadmap

### Phase 1 - Data Foundation

| # | Task | Status | Est |
|---|---|---|---|
| A1.1 | Define `pipeline/taxonomy/vibes.yaml` | `[ ]` | 0.5 days |
| A1.2 | Evaluate existing datasets for attributes/style usefulness | `[ ]` | 0.5 days |
| A1.3 | Build scraper DB + pHash dedup layer | `[ ]` | 1 day |
| A1.4 | Build first candidate scraper from approved sources | `[ ]` | 2 days |
| A1.5 | Build Telegram human review flow | `[ ]` | 1 day |

Gate: candidates can be scraped, deduped, sent to Telegram, and approved/relabelled/rejected.

### Phase 2 - Reviewed Dataset

| # | Task | Status | Est |
|---|---|---|---|
| A2.1 | Expand candidate collection across Pinterest-style, Google Images provider, fashion/editorial, and lookbook sources | `[ ]` | 3 days |
| A2.2 | Optional local VLM prelabel + description generation | `[ ]` | 2 days |
| A2.3 | Export first reviewed vibe dataset | `[ ]` | 1 day |
| A2.4 | Mine and review hard negatives | `[ ]` | 1.5 days |
| A2.5 | Update dataset manifest and training logs | `[ ]` | 0.5 days |

Gate: enough human-approved examples exist for the first 3-5 vibes.

### Phase 3 - Model and API

| # | Task | Status | Est |
|---|---|---|---|
| A3.1 | Train first vibe-conditioned classifier | `[ ]` | 2 days |
| A3.2 | Evaluate hard-negative performance | `[ ]` | 1 day |
| A3.3 | Validate per-vibe F1/AUC and retrieval quality | `[ ]` | 0.5 days |
| A3.4 | Expose `/ai/vibe-score` endpoint | `[ ]` | 1 day |
| A3.5 | Keep tag/Jaccard fallback in production | `[ ]` | 0.5 days |

Gate: endpoint returns model version, confidence, and compatible/non-compatible/uncertain decision.

---

## Cross-Team Dependencies

| From | To | What | Status |
|---|---|---|---|
| VIBE-AI | VIBE-SOCIAL | `/ai/vibe-score` API spec | `[ ]` Pending |
| VIBE-SOCIAL | VIBE-AI | Battle video frame extraction or image URL handoff | `[ ]` Pending |

---

## Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Scraped images are noisy | Bad training labels | Telegram review is mandatory |
| VLM prelabels are wrong | Label drift | VLM is helper only; humans are source of truth |
| Dataset is too small per vibe | Weak model | Start with 3-5 core vibes, then expand |
| Generic compatibility metric improves but vibe fit does not | Wrong optimization | Promote only on vibe-specific metrics |
