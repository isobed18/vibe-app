# Cross-Team Sync Log

> Owner: VIBE-ORCHESTRATOR

## 2026-05-19 - AI Direction Reset

### Decision

VIBE-AI is now focused on vibe-conditioned style understanding:

```text
image or outfit + vibe -> compatible | non-compatible | uncertain
```

### Rationale

Prior FashionCLIP + Polyvore work was useful but did not fully satisfy the product goal. Polyvore teaches generic outfit compatibility more than app-specific style/vibe fit. The new plan centers human-reviewed vibe labels, semantic descriptions, and hard negatives.

### Directives

- Start with vibe taxonomy.
- Build candidate scraping from approved sources.
- Add Telegram human review before training.
- Use local VLMs as optional helpers for descriptions/prelabels.
- Promote models only on vibe-specific metrics.
