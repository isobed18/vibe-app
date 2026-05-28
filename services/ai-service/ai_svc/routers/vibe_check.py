"""Vibe Check API endpoints.

POST /ai/vibe-check  — upload an outfit image, get vibe prediction + similar images + optional VLM feedback
"""
from __future__ import annotations

import base64
import io
import json
import logging
import os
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
        import os

        from pipeline.inference.vlm_scorer import VLMScorer

        provider = os.environ.get("VLM_PROVIDER", "ollama").lower()
        model = os.environ.get("VLM_MODEL")
        host = os.environ.get("OLLAMA_HOST")
        _vlm_scorer = VLMScorer(provider=provider, model=model, host=host)
        logger.info(f"VLM Scorer initialized (provider={_vlm_scorer.provider}, model={_vlm_scorer.model})")
    return _vlm_scorer


def _fallback_response(requested_vibe: str | None, error: Exception | None = None) -> dict:
    label = requested_vibe.strip() if requested_vibe and requested_vibe.strip() else "unknown"
    response = {
        "top_vibes": [{"vibe": label, "confidence": 0.0}],
        "similar_images": [],
    }
    if error:
        response["model_error"] = str(error)
    return response


def _as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)]


def _score_with_ollama_http(image: Image.Image, vibe: str, confidence: float = 0.0) -> dict:
    """Small dependency-light VLM fallback for the Docker AI service."""
    import httpx

    img = image.copy()
    img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

    prompt = f"""You are a fashion vision-language judge. Look at this outfit image.

User requested vibe: {vibe}

Return ONLY valid JSON:
{{
  "detected_vibe_phrase": "short phrase for the image's natural vibe",
  "vibe_score": <0-100 how well the outfit matches the requested vibe>,
  "summary": "one sentence assessment",
  "strengths": ["what works well"],
  "weaknesses": ["what does not fit"],
  "suggestions": ["specific improvement"]
}}

The requested vibe can be a sentence, emoji sequence, style label, or mood.
Be specific about garments, colors, textures, silhouette, and styling."""

    host = os.environ.get("OLLAMA_HOST", "http://host.docker.internal:11434").rstrip("/")
    model = os.environ.get("VLM_MODEL", "qwen2.5vl:7b")
    resp = httpx.post(
        f"{host}/api/chat",
        json={
            "model": model,
            "messages": [{"role": "user", "content": prompt, "images": [b64]}],
            "stream": False,
            "options": {"temperature": 0.1, "num_predict": 768},
        },
        timeout=90.0,
    )
    resp.raise_for_status()
    raw = resp.json()["message"]["content"]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        import re

        match = re.search(r"\{.*\}", raw, re.DOTALL)
        data = json.loads(match.group()) if match else {}

    score = int(data.get("vibe_score", data.get("score", 0)) or 0)
    detected = str(data.get("detected_vibe_phrase", data.get("detected_vibe", "")) or "")
    return {
        "vibe": vibe,
        "vibe_score": score,
        "detected_vibe": detected,
        "summary": str(data.get("summary", "")),
        "strengths": _as_list(data.get("strengths")),
        "weaknesses": _as_list(data.get("weaknesses")),
        "suggestions": _as_list(data.get("suggestions")),
        "elapsed_ms": None,
        "_nearest_vibe": detected,
        "_nearest_confidence": score / 100,
    }


async def _proxy_video_review(
    video_bytes: bytes,
    filename: str,
    content_type: str,
    requested_vibe: str,
    include_vlm: bool,
    frame_count: int,
) -> dict:
    """Forward heavy video review to the local host GPU helper when needed."""
    import httpx

    helper_url = os.environ.get("VIDEO_REVIEW_HELPER_URL", "http://host.docker.internal:8010/ai/video-vibe-check")
    files = {"video": (filename, video_bytes, content_type)}
    data = {
        "requested_vibe": requested_vibe,
        "include_vlm": str(include_vlm).lower(),
        "frame_count": str(frame_count),
    }
    async with httpx.AsyncClient(timeout=600.0) as client:
        resp = await client.post(helper_url, data=data, files=files)
        resp.raise_for_status()
        return resp.json()


@router.post("/vibe-check")
async def vibe_check(
    image: UploadFile = File(...),
    top_k: int = Form(5),
    similar_count: int = Form(3),
    include_vlm: bool = Form(False),
    requested_vibe: Optional[str] = Form(None),
):
    """
    Upload an outfit image and get:
    - Vibe/style prediction with confidence scores
    - Most similar outfits from the reference dataset
    - (Optional) VLM-based scoring against a user requested vibe. The requested
      vibe can be a style label, sentence, mood, or emoji sequence.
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

    target_vibe = requested_vibe.strip() if requested_vibe and requested_vibe.strip() else None

    try:
        checker = _get_checker()
        result = checker.check(
            pil_image,
            top_k_vibes=min(top_k, 14),
            top_k_similar=min(similar_count, 10),
        )
        response = result.to_dict()
    except Exception as exc:
        logger.warning("VibeChecker unavailable, using VLM-only fallback: %s", exc)
        response = _fallback_response(target_vibe, exc)
        result = None

    # Optional VLM scoring
    if include_vlm:
        primary_confidence = 0.0
        if result and result.top_vibes:
            primary = result.top_vibes[0]
            target_vibe = target_vibe or primary.vibe
            primary_confidence = primary.confidence
            top_vibes_dicts = [{"vibe": v.vibe, "confidence": v.confidence} for v in result.top_vibes]
        else:
            target_vibe = target_vibe or "this week's vibe"
            top_vibes_dicts = response.get("top_vibes", [])

        try:
            try:
                vlm = _get_vlm_scorer()
                feedback = vlm.score(
                    pil_image,
                    vibe=target_vibe,
                    confidence=primary_confidence,
                    top_vibes=top_vibes_dicts,
                )
                response["vlm_feedback"] = feedback.to_dict()
            except Exception as exc:
                logger.warning("Pipeline VLM scorer unavailable, trying Ollama HTTP fallback: %s", exc)
                response["vlm_feedback"] = _score_with_ollama_http(pil_image, target_vibe, primary_confidence)
            detected = response["vlm_feedback"].get("_nearest_vibe")
            if detected and (not result):
                response["top_vibes"] = [
                    {
                        "vibe": detected,
                        "confidence": response["vlm_feedback"].get("_nearest_confidence", 0),
                    }
                ]
        except Exception as exc:
            logger.error(f"VLM scoring failed: {exc}")
            response["vlm_feedback"] = {"error": str(exc)}

    return response


@router.post("/video-vibe-check")
async def video_vibe_check(
    video: UploadFile = File(...),
    requested_vibe: str = Form(...),
    include_vlm: bool = Form(True),
    frame_count: int = Form(3),
):
    """
    Review an outfit video:
    - sample a few middle frames
    - run FASHN human-parser foreground masking + Gaussian noise background
    - average FashionSigLIP style predictions across the processed frames
    - optionally ask the VLM for one overall score against the requested vibe
    """
    if not video.content_type or not video.content_type.startswith("video/"):
        raise HTTPException(400, "File must be a video")

    raw = await video.read()
    if not raw:
        raise HTTPException(400, "Video file is empty")

    target_vibe = requested_vibe.strip()
    if not target_vibe:
        raise HTTPException(400, "requested_vibe is required")

    frame_count = max(1, min(int(frame_count), 5))
    try:
        from pipeline.inference.video_vibe_review import review_video_file

        return review_video_file(
            raw,
            filename=video.filename or "outfit.mp4",
            requested_vibe=target_vibe,
            include_vlm=include_vlm,
            frame_count=frame_count,
        )
    except Exception as exc:
        logger.warning("In-container video review unavailable, trying local helper: %s", exc)
        try:
            return await _proxy_video_review(
                raw,
                filename=video.filename or "outfit.mp4",
                content_type=video.content_type,
                requested_vibe=target_vibe,
                include_vlm=include_vlm,
                frame_count=frame_count,
            )
        except Exception as proxy_exc:
            logger.error("Video vibe review failed: %s", proxy_exc)
            raise HTTPException(
                503,
                {
                    "message": "Video vibe review is unavailable",
                    "container_error": str(exc),
                    "helper_error": str(proxy_exc),
                    "expected_helper": os.environ.get(
                        "VIDEO_REVIEW_HELPER_URL",
                        "http://host.docker.internal:8010/ai/video-vibe-check",
                    ),
                },
            ) from proxy_exc


@router.get("/vibe-labels")
async def vibe_labels():
    """Return all available vibe group labels and their descriptions."""
    try:
        from pipeline.inference.vlm_scorer import VIBE_DESCRIPTIONS

        checker = _get_checker()
        labels = list(checker.idx_to_vibe.values())
        descriptions = VIBE_DESCRIPTIONS
    except Exception as exc:
        logger.warning("Vibe labels fallback because checker is unavailable: %s", exc)
        labels = [
            "streetwear",
            "high_end_classy",
            "academia_and_preppy",
            "clean_minimalist",
            "grunge_and_biker",
            "soft_coquette",
            "athleisure",
        ]
        descriptions = {}
    return {"labels": labels, "descriptions": descriptions, "count": len(labels)}
