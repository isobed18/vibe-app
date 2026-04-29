"""
AI Service — Model management and inference for Vibe API.

Provides singleton access to the recommendation model with:
- Lazy loading (first request triggers model load)
- Hot-reload capability (new model deployed → auto-switch)
- Outfit scoring, item recommendation, and vibe matching
"""

import json
import logging
import os
from pathlib import Path
from typing import Optional

logger = logging.getLogger("vibe_api.ai_service")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# ── Singleton State ────────────────────────────────────────────────────
_recommender = None
_embedder = None
_active_model_id: Optional[str] = None


def _get_registry() -> dict:
    """Load the model registry."""
    registry_path = PROJECT_ROOT / "models" / "registry.json"
    if registry_path.exists():
        with open(registry_path, "r") as f:
            return json.load(f)
    return {"active_model": None, "models": {}}


def get_recommender():
    """Lazy-load the active recommendation model (singleton)."""
    global _recommender, _active_model_id

    registry = _get_registry()
    active = registry.get("active_model")

    if active and active != _active_model_id:
        logger.info(f"Loading model: {active}")
        model_info = registry["models"].get(active, {})
        model_path = model_info.get("path")

        if model_path:
            try:
                from recommender.inference import TypeAwareRecommender
                _recommender = TypeAwareRecommender(model_path=model_path)
                _active_model_id = active
                logger.info(f"Model loaded: {active}")
            except Exception as e:
                logger.error(f"Failed to load model {active}: {e}")
                _recommender = None

    return _recommender


def get_embedder():
    """Lazy-load the FashionCLIP embedder (singleton)."""
    global _embedder

    if _embedder is None:
        try:
            from pipeline.embedder import FashionEmbedder
            _embedder = FashionEmbedder()
            logger.info("FashionCLIP embedder loaded")
        except Exception as e:
            logger.error(f"Failed to load embedder: {e}")

    return _embedder


def score_outfit(item_id_1: str, item_id_2: str, **kwargs) -> float:
    """Score compatibility between two items (0-100)."""
    recommender = get_recommender()
    if recommender is None:
        logger.warning("No model loaded, returning default score")
        return 50.0

    try:
        return recommender.predict_similarity_score(item_id_1, item_id_2, **kwargs)
    except Exception as e:
        logger.error(f"Scoring error: {e}")
        return 50.0


def score_vibe(image_path_1: str, image_path_2: str) -> int:
    """Score outfit vibe compatibility using FashionCLIP embeddings."""
    try:
        from pipeline.vibe_score import evaluate_vibe
        return evaluate_vibe(image_path_1, image_path_2)
    except Exception as e:
        logger.error(f"Vibe score error: {e}")
        return 50


def get_model_info() -> dict:
    """Return info about the currently active model."""
    registry = _get_registry()
    active = registry.get("active_model")

    if not active:
        return {"status": "no_model", "active_model": None}

    model_info = registry["models"].get(active, {})
    return {
        "status": "loaded" if _recommender is not None else "available",
        "active_model": active,
        "architecture": model_info.get("architecture"),
        "training_data": model_info.get("training_data"),
        "metrics": model_info.get("metrics"),
        "created_at": model_info.get("created_at"),
        "total_models": len(registry.get("models", {})),
    }
