# 🤝 CROSS-AGENT HANDOFF TRACKER

> **Owner**: VIBE-ORCHESTRATOR  
> **Protocol**: Request → Spec → Deliver → Verify  
> **Statuses**: `📋 REQUESTED` → `📐 SPECIFIED` → `📦 DELIVERED` → `✅ VERIFIED` | `❌ REJECTED`

---

## Active Handoffs

### HO-001: AI Style Score API Endpoint

| Field | Value |
|---|---|
| **Requested By** | VIBE-SOCIAL |
| **Provided By** | VIBE-AI |
| **Status** | `📋 REQUESTED` |
| **Target Week** | Week 3 |
| **Priority** | 🟡 High |

**Description**: VIBE-SOCIAL needs an API endpoint that accepts a battle video (or extracted frames) and returns a numerical "AI Style Score" (0–100) based on TypeAwareNet compatibility analysis.

**Spec**:
```
POST /ai/style-score
Content-Type: multipart/form-data

Request:
  - video_url: str          # HLS manifest URL or direct video URL
  - OR frames: List[File]   # Pre-extracted outfit frames (JPEG)
  
Response:
  {
    "score": 87.3,
    "breakdown": {
      "top_bottom_compat": 92.1,
      "bottom_shoes_compat": 85.6,
      "top_shoes_compat": 84.2
    },
    "detected_items": [
      {"category": "tops", "confidence": 0.95},
      {"category": "bottoms", "confidence": 0.91},
      {"category": "shoes", "confidence": 0.88}
    ]
  }
```

**Notes**: VIBE-AI can use SegFormer to extract clothing items from video frames, then FashionCLIP for embeddings, then TypeAwareNet for compatibility scoring.

---

### HO-002: Battle Video Frame Extraction

| Field | Value |
|---|---|
| **Requested By** | VIBE-AI |
| **Provided By** | VIBE-SOCIAL |
| **Status** | `📋 REQUESTED` |
| **Target Week** | Week 3 |
| **Priority** | 🟢 Normal |

**Description**: VIBE-AI needs access to battle video frames for AI style analysis. Either VIBE-SOCIAL extracts key frames during FFmpeg transcoding, or VIBE-AI pulls the HLS stream directly.

**Preferred Option**: VIBE-SOCIAL adds a Celery task during transcoding that extracts 3 key frames (start, middle, end) and saves them alongside the HLS output. Paths stored in `video_submissions.frame_urls` (JSONB field).

---

## Completed Handoffs

*None yet.*

---

## Handoff Template

```
### HO-XXX: [Title]

| Field | Value |
|---|---|
| **Requested By** | VIBE-SOCIAL | VIBE-AI |
| **Provided By** | VIBE-AI | VIBE-SOCIAL |
| **Status** | `📋 REQUESTED` |
| **Target Week** | Week N |
| **Priority** | 🔴 Critical | 🟡 High | 🟢 Normal |

**Description**: 

**Spec**:

**Notes**:
```
