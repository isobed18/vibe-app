"""Vibe Check API endpoints.

POST /ai/vibe-check  — upload an outfit image, get vibe prediction + similar images + optional VLM feedback
"""
from __future__ import annotations

import io
import logging
import time
from typing import Optional

from fastapi import APIRouter, File, Form, UploadFile, HTTPException
from PIL import Image, ImageOps

logger = logging.getLogger("vibe.ai.vibe_check")

router = APIRouter(prefix="/ai", tags=["ai", "vibe-check"])

# Lazy-loaded singleton — model loaded once on first request
_checker = None
_vlm_scorer = None


def _get_checker():
    global _checker
    if _checker is None:
        logger.info("Loading VibeChecker (first request)...")
        t0 = time.perf_counter()
        from pipeline.inference.vibe_check import VibeChecker
        _checker = VibeChecker.from_pretrained(
            model_dir="models/vibe_classifier_grouped_fashionsiglip_v1",
            embedding_dir="data/embeddings/fashionsiglip_v1",
            load_gallery=True,
        )
        logger.info(f"VibeChecker loaded in {time.perf_counter()-t0:.1f}s, gallery={len(_checker.ref_paths)}")
    return _checker


def _get_vlm_scorer():
    global _vlm_scorer
    if _vlm_scorer is None:
        from pipeline.inference.vlm_scorer import VLMScorer
        _vlm_scorer = VLMScorer()  # defaults to local Ollama (qwen2.5vl:7b)
        logger.info(f"VLM Scorer initialized (provider={_vlm_scorer.provider}, model={_vlm_scorer.model})")
    return _vlm_scorer


@router.post("/vibe-check")
async def vibe_check(
    image: UploadFile = File(...),
    top_k: int = Form(5),
    similar_count: int = Form(3),
    include_vlm: bool = Form(False),
):
    """
    Upload an outfit image and get:
    - Vibe/style prediction with confidence scores
    - Most similar outfits from the reference dataset
    - (Optional) VLM-based scoring and improvement suggestions
    """
    # Validate file
    if not image.content_type or not image.content_type.startswith("image/"):
        raise HTTPException(400, "File must be an image (JPEG, PNG, etc.)")

    # Read and decode image
    try:
        raw = await image.read()
        pil_image = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    except Exception as exc:
        raise HTTPException(400, f"Could not decode image: {exc}")

    # Run vibe check
    checker = _get_checker()
    result = checker.check(
        pil_image,
        top_k_vibes=min(top_k, 14),
        top_k_similar=min(similar_count, 10),
    )

    response = result.to_dict()

    # Optional VLM scoring
    if include_vlm:
        vlm = _get_vlm_scorer()
        if vlm and result.top_vibes:
            primary = result.top_vibes[0]
            top_vibes_dicts = [
                {"vibe": v.vibe, "confidence": v.confidence}
                for v in result.top_vibes
            ]
            try:
                feedback = vlm.score(
                    pil_image,
                    vibe=primary.vibe,
                    confidence=primary.confidence,
                    top_vibes=top_vibes_dicts,
                )
                response["vlm_feedback"] = feedback.to_dict()
            except Exception as exc:
                logger.error(f"VLM scoring failed: {exc}")
                response["vlm_feedback"] = {"error": str(exc)}

    return response


@router.get("/vibe-labels")
async def vibe_labels():
    """Return all available vibe group labels and their descriptions."""
    from pipeline.inference.vlm_scorer import VIBE_DESCRIPTIONS
    checker = _get_checker()
    return {
        "labels": list(checker.idx_to_vibe.values()),
        "descriptions": VIBE_DESCRIPTIONS,
        "count": len(checker.idx_to_vibe),
    }
