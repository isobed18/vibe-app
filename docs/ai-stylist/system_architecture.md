# Vibe AI — System Architecture

> *Last updated: 2026-04-29*

## Overview

Vibe's AI system consists of a **continuous learning pipeline** that scrapes fashion data from brand websites, labels it with a Vision-Language Model, mines compatibility pairs, and trains an outfit compatibility model. The trained model serves real-time inference through the Vibe API.

## Architecture Diagram

```
┌────────────────────────────────────────────────────────────────────┐
│                     VIBE AI SYSTEM ARCHITECTURE                     │
├────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌─────────────┐    ┌─────────────┐    ┌──────────────────┐        │
│  │   Scraper    │───▶│  VLM Labeler │───▶│  Compatibility   │        │
│  │ (Playwright) │    │  (Ollama)   │    │     Miner        │        │
│  └─────────────┘    └─────────────┘    └──────────────────┘        │
│        │                   │                     │                  │
│        ▼                   ▼                     ▼                  │
│  ┌─────────────────────────────────────────────────────┐           │
│  │              data/brand_scrapes/{brand}/{date}/      │           │
│  │  raw_products.json → labeled_products.json           │           │
│  │  compatibility_pairs.json → mined_pairs.json         │           │
│  └─────────────────────────────────────────────────────┘           │
│                              │                                      │
│                    ┌─────────▼──────────┐                          │
│                    │   Mixed Dataset     │                          │
│                    │ Polyvore + Brand    │                          │
│                    └─────────┬──────────┘                          │
│                              │                                      │
│                    ┌─────────▼──────────┐                          │
│                    │     Trainer         │                          │
│                    │  (TypeAwareNet)     │                          │
│                    └─────────┬──────────┘                          │
│                              │                                      │
│              ┌───────────────▼───────────────┐                     │
│              │      models/registry.json      │                     │
│              │    + checkpoint .pth files      │                     │
│              └───────────────┬───────────────┘                     │
│                              │                                      │
│              ┌───────────────▼───────────────┐                     │
│              │        AI Service              │                     │
│              │  (Lazy-load, Hot-reload)        │                     │
│              └───────────────┬───────────────┘                     │
│                              │                                      │
│              ┌───────────────▼───────────────┐                     │
│              │      Vibe API (/ai/*)          │                     │
│              │  outfit-score, vibe-match,      │                     │
│              │  model-info, recommend          │                     │
│              └───────────────────────────────┘                     │
│                                                                     │
│  ┌──────────────────────────────────────────────┐                  │
│  │          User Data Feedback Loop              │                  │
│  │  Swipe Actions → Compatibility Miner          │                  │
│  │  → Next Training Cycle                        │                  │
│  └──────────────────────────────────────────────┘                  │
│                                                                     │
└────────────────────────────────────────────────────────────────────┘
```

---

## Components

### 1. Web Scraper (`pipeline/scraper/`)

| File | Purpose |
|------|---------|
| `base_scraper.py` | Abstract base class — Playwright browser automation, image downloading, random delays |
| `zara_scraper.py` | Zara-specific selectors — product listing, detail pages, "Complete the Look" |
| `hm_scraper.py` | H&M-specific scraper |
| `configs/*.yaml` | Per-brand CSS selectors, URLs, scroll settings |

**Data flow:**
```
Brand Website → Playwright → raw_products.json + images/
```

**Output schema per item:**
```json
{
  "id": "zara_abc123",
  "name": "Oversized Blazer",
  "price": 129.90,
  "url": "https://...",
  "images": { "product": ["zara_abc.jpg"], "model": ["zara_def.jpg"] },
  "complete_the_look": ["item_id_1", "item_id_2"]
}
```

### 2. VLM Labeler (`pipeline/labeler/`)

Uses **Ollama** with vision-capable models (Qwen 2.5 VL / Qwen 3.5) to analyze product images and generate structured labels.

| File | Purpose |
|------|---------|
| `vlm_labeler.py` | Ollama chat API integration, JSON parsing, schema validation |
| `prompts/label_item.txt` | Structured prompt → category, subcategory, style_tags, colors, pattern, season, formality |
| `schemas/label_schema.json` | JSON Schema for label validation |

**Label schema:**
```json
{
  "category": "tops|bottoms|shoes|...",
  "subcategory": "free text",
  "style_tags": ["casual", "streetwear", ...],
  "colors": ["black", "white"],
  "pattern": "solid|striped|...",
  "season": "fall",
  "formality": 3,
  "confidence": 0.92
}
```

### 3. Compatibility Miner (`pipeline/compatibility_miner.py`)

Generates training pairs (compatible/incompatible items) from multiple sources:

| Strategy | Confidence | Source |
|----------|-----------|--------|
| Complete the Look | 0.95 | Brand-curated "styled with" sections |
| Same Outfit | 0.85 | Items on the same lookbook page |
| Category Cross | 0.70+ | Style-tag matching across categories |
| User Swipe | 0.60 | Implicit signal from superlike patterns |

### 4. Training Pipeline (`pipeline/trainer/`)

| File | Purpose |
|------|---------|
| `trainer.py` | Training loop — triplet loss, checkpoint management, metrics |
| `dataset.py` | `MixedOutfitDataset` — Polyvore + brand data, configurable ratios |
| `configs/experiment_template.yaml` | Hyperparameters, data splits, output paths |

**Model: TypeAwareNet**
- Backbone: ResNet-18 (ImageNet pretrained)
- Embedding: 64-dim
- Conditional masks: `masks[category_a, category_b, embedding_dim]` — learns category-pair specific projections
- Loss: Triplet loss with margin 0.2

### 5. Inference Service (`vibe_api/services/ai_service.py`)

- **Lazy loading**: Model loaded on first API request
- **Hot-reload**: Checks `models/registry.json` — if `active_model` changes, reloads
- **FashionCLIP embedder**: Used for vibe scoring via cosine similarity

### 6. Pipeline Orchestrator (`pipeline/orchestrator.py`)

Single entry point for the entire pipeline:
```bash
python -m pipeline.orchestrator --config pipeline/configs/run_config.yaml
python -m pipeline.orchestrator --stage scrape --dry-run
```

Each run generates:
- Unique experiment UUID
- Full config snapshot in `training_logs.md`
- Model entry in `registry.json`

---

## Data Flow

```
Brand Websites
     │
     ▼ [Scrape]
data/brand_scrapes/zara/2026-04-29/
  ├── raw_products.json
  ├── images/
  └── compatibility_pairs.json
     │
     ▼ [Label]
  ├── labeled_products.json   ← VLM-generated labels
     │
     ▼ [Mine]
  └── mined_compatibility_pairs.json
     │
     ▼ [Train]
models/
  ├── vibe_20260429_best.pth
  └── registry.json           ← tracks all models
     │
     ▼ [Serve]
Vibe API /ai/* endpoints
     │
     ▼ [Feedback]
User swipe data → Next training cycle
```

---

## Configuration Files

| File | Purpose |
|------|---------|
| `pipeline/configs/run_config.yaml` | Pipeline run configuration (which stages, brands, models) |
| `pipeline/scraper/configs/*.yaml` | Per-brand CSS selectors and URLs |
| `pipeline/labeler/prompts/*.txt` | VLM prompt templates |
| `pipeline/labeler/schemas/*.json` | Label validation schemas |
| `pipeline/trainer/configs/experiment_template.yaml` | Training hyperparameters template |
| `models/registry.json` | Model registry — active model, metrics |

---

## Experiment Tracking

All training runs are logged to `docs/ai-stylist/training_logs.md` with:
- Full YAML config snapshot
- Training metrics (loss curves, accuracy)
- Model checkpoint paths
- Unique experiment UUID for reproducibility

---

## Design Decisions

### Why NOT CrewAI / LangGraph?
The pipeline is **deterministic**: Scrape → Label → Mine → Train → Evaluate. Each step depends on the previous step's output. There are no dynamic decisions or branching paths that would benefit from LLM agent orchestration.

Ollama is used **within** the pipeline (labeling step), but the pipeline flow itself is controlled by simple Python + YAML config. This keeps the system:
- **Debuggable**: No agent black-box behavior
- **Reproducible**: Same config → same pipeline execution
- **Maintainable**: No extra framework dependency

### When to reconsider?
If we need adaptive behavior (e.g., "should I scrape more data?", "is this label quality good enough?"), then a LangGraph orchestrator could wrap the existing pipeline stages.
