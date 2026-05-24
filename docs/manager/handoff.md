# Cross-Agent Handoff Tracker

> Owner: VIBE-ORCHESTRATOR

## Active Handoffs

### HO-001: Vibe Score API Endpoint

| Field | Value |
|---|---|
| Requested By | VIBE-SOCIAL |
| Provided By | VIBE-AI |
| Status | REQUESTED |
| Priority | High |

**Description**: VIBE-SOCIAL needs an endpoint that accepts a battle image/video frame set plus the active vibe label, then returns whether the submission fits that vibe.

**Spec**:

```text
POST /ai/vibe-score
Content-Type: multipart/form-data

Request:
  - vibe: str
  - video_url: str optional
  - frames: List[File] optional

Response:
  {
    "score": 87.3,
    "decision": "compatible",
    "confidence": 0.82,
    "model_version": "vibe_v1",
    "breakdown": {
      "visual_fit": 0.79,
      "semantic_fit": 0.86,
      "hard_negative_margin": 0.21
    }
  }
```

**Notes**: Low-confidence predictions should return `uncertain`. The current tag/Jaccard recommender remains the fallback until the model is validated.

### HO-002: Battle Video Frame Extraction

| Field | Value |
|---|---|
| Requested By | VIBE-AI |
| Provided By | VIBE-SOCIAL |
| Status | REQUESTED |
| Priority | Normal |

**Description**: VIBE-AI needs access to representative frames from battle videos for vibe-fit analysis.

Preferred option: VIBE-SOCIAL extracts 3 key frames during transcoding and stores the frame URLs with the submission.
