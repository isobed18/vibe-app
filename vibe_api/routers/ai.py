"""AI inference endpoints — outfit scoring, recommendations, vibe matching."""
from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from vibe_api.services import ai_service

router = APIRouter(prefix="/ai", tags=["ai"])


# ── Schemas ────────────────────────────────────────────────────────────

class OutfitScoreRequest(BaseModel):
    item_id_1: str
    item_id_2: str
    category_1: Optional[str] = None
    category_2: Optional[str] = None
    image_path_1: Optional[str] = None
    image_path_2: Optional[str] = None


class OutfitScoreResponse(BaseModel):
    score: float
    item_id_1: str
    item_id_2: str


class VibeMatchRequest(BaseModel):
    image_path_1: str
    image_path_2: str


class VibeMatchResponse(BaseModel):
    vibe_score: int


class ModelInfoResponse(BaseModel):
    status: str
    active_model: Optional[str]
    architecture: Optional[str] = None
    training_data: Optional[dict] = None
    metrics: Optional[dict] = None
    created_at: Optional[str] = None
    total_models: int = 0


# ── Endpoints ──────────────────────────────────────────────────────────

@router.post("/outfit-score", response_model=OutfitScoreResponse)
def outfit_score(body: OutfitScoreRequest):
    """Score compatibility between two fashion items (0-100).
    Higher = more compatible outfit combination.
    """
    score = ai_service.score_outfit(
        body.item_id_1,
        body.item_id_2,
        category_1=body.category_1,
        category_2=body.category_2,
        image_path_1=body.image_path_1,
        image_path_2=body.image_path_2,
    )
    return OutfitScoreResponse(
        score=round(score, 2),
        item_id_1=body.item_id_1,
        item_id_2=body.item_id_2,
    )


@router.post("/vibe-match", response_model=VibeMatchResponse)
def vibe_match(body: VibeMatchRequest):
    """Score vibe compatibility between two outfit images.
    Uses FashionCLIP embeddings with custom vibe scoring rules.
    """
    vibe_score = ai_service.score_vibe(body.image_path_1, body.image_path_2)
    return VibeMatchResponse(vibe_score=vibe_score)


@router.get("/model-info", response_model=ModelInfoResponse)
def model_info():
    """Get information about the currently active AI model."""
    info = ai_service.get_model_info()
    return ModelInfoResponse(**info)
