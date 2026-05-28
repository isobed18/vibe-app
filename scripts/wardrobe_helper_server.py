#!/usr/bin/env python3
"""
Wardrobe ML Helper — runs on HOST with GPU/torch, called by ai-service container via HTTP.

Endpoints:
  POST /wardrobe/embed        — embed a single image (FashionSigLIP)
  POST /wardrobe/suggest      — score outfit combinations (StyleMatch + Integrity)
  GET  /wardrobe/styles       — list style groups from checkpoint
  GET  /health

Usage:
    python scripts/wardrobe_helper_server.py          # port 8011
    python scripts/wardrobe_helper_server.py --port 8011
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import logging
import sys
import time
from pathlib import Path
from typing import Optional

# ── Path setup ──────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parents[1]
for p in [str(PROJECT_ROOT), str(PROJECT_ROOT / "services/ai-service")]:
    if p not in sys.path:
        sys.path.insert(0, p)

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn
import numpy as np
from PIL import Image, ImageOps

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("wardrobe.helper")

app = FastAPI(title="Wardrobe ML Helper", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# ── Lazy engine ──────────────────────────────────────────────────────────────
_engine = None


def get_engine():
    global _engine
    if _engine is None:
        from ai_svc.core.wardrobe_engine import WardrobeEngine
        _engine = WardrobeEngine()
        _engine._ensure_groups_loaded()
        logger.info("WardrobeEngine ready")
    return _engine


# ── Schemas ──────────────────────────────────────────────────────────────────
class EmbedRequest(BaseModel):
    image_b64: str  # base64-encoded JPEG/PNG


class EmbedResponse(BaseModel):
    embedding: list[float]  # 768-dim
    elapsed_ms: float


class ItemIn(BaseModel):
    id: str
    label: str
    embedding: list[float]  # 768-dim pre-computed


class SuggestRequest(BaseModel):
    items: list[ItemIn]
    target_style: str
    top_k: int = 5


class SuggestResponse(BaseModel):
    target_style: str
    suggestions: list[dict]
    elapsed_ms: float


# ── Endpoints ────────────────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {"status": "ok", "service": "wardrobe-helper"}


@app.get("/wardrobe/styles")
def list_styles():
    engine = get_engine()
    groups = engine.get_style_groups()
    return {"styles": groups, "count": len(groups)}


@app.post("/wardrobe/embed", response_model=EmbedResponse)
def embed_image(req: EmbedRequest):
    """Embed a single image using FashionSigLIP (runs on host GPU)."""
    t0 = time.perf_counter()
    engine = get_engine()

    try:
        raw = base64.b64decode(req.image_b64)
        pil = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    except Exception as exc:
        raise HTTPException(400, f"Cannot decode image: {exc}")

    try:
        emb = engine.embed_image(pil)
    except Exception as exc:
        raise HTTPException(500, f"Embedding failed: {exc}")

    return EmbedResponse(
        embedding=emb.tolist(),
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    )


@app.post("/wardrobe/suggest", response_model=SuggestResponse)
def suggest(req: SuggestRequest):
    """Score outfit combinations from pre-computed embeddings (host GPU)."""
    t0 = time.perf_counter()
    engine = get_engine()

    from ai_svc.core.wardrobe_engine import WardrobeItemInfo
    items = [
        WardrobeItemInfo(
            id=item.id,
            label=item.label,
            name=item.id,
            embedding=np.array(item.embedding, dtype=np.float32),
            image_url="",
        )
        for item in req.items
    ]

    suggestions = engine.suggest_outfits(items, req.target_style, top_k=req.top_k)

    results = []
    for s in suggestions:
        results.append({
            "item_ids": [i.id for i in s.items],
            "template": s.template,
            "style_match_score": s.style_match_score,
            "integrity_score": s.integrity_score,
            "combined_score": s.combined_score,
        })

    return SuggestResponse(
        target_style=req.target_style,
        suggestions=results,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    )


# ── Main ─────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8011)
    parser.add_argument("--host", default="0.0.0.0")
    args = parser.parse_args()
    logger.info("Wardrobe Helper starting on %s:%d", args.host, args.port)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
