#!/usr/bin/env python3
"""
Unified ML Backend — runs on HOST with GPU/torch.
Combines Wardrobe Helper and Video Vibe Review Server.

Endpoints:
  POST /wardrobe/embed        — embed a single image (FashionSigLIP)
  POST /wardrobe/suggest      — score outfit combinations (StyleMatch + Integrity)
  POST /wardrobe/suggest_random — generate random outfit combos and evaluate styles
  POST /wardrobe/complete     — complete an outfit given a starting item
  GET  /wardrobe/styles       — list style groups
  POST /ai/video-vibe-check   — review video for vibe match
  GET  /health

Usage:
    python scripts/ml_backend.py --host 0.0.0.0 --port 8010
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import logging
import os
import sys
import time
from typing import Optional
from pathlib import Path

from fastapi import FastAPI, HTTPException, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn
import numpy as np
from PIL import Image, ImageOps

# Path setup
PROJECT_ROOT = Path(__file__).resolve().parents[1]
_path_candidates = [
    str(PROJECT_ROOT),
    str(PROJECT_ROOT / "services/ai-service"),
    str(PROJECT_ROOT / "fashn-vton/src"),
    str(PROJECT_ROOT / "outfit-transformer"),
]
if os.getenv("OUTFIT_TRANSFORMER_DIR"):
    _path_candidates.append(os.environ["OUTFIT_TRANSFORMER_DIR"])
for p in _path_candidates:
    if p not in sys.path:
        sys.path.insert(0, p)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("ml.backend")

app = FastAPI(title="WardrobeAware ML Backend", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def _default_polyvore_dir() -> Path:
    return Path(os.getenv("POLYVORE_DIR") or PROJECT_ROOT / "data" / "polyvore_outfits")


def _default_polyvore_index() -> Path:
    return Path(os.getenv("POLYVORE_OT_INDEX") or _default_polyvore_dir() / "precomputed_ot")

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


# Outfit Transformer (Polyvore-trained recommender) — lazy, GPU-heavy.
_ot_engine = None

def get_ot_engine():
    global _ot_engine
    if _ot_engine is None:
        from ai_svc.core.outfit_transformer_engine import OutfitTransformerEngine
        _ot_engine = OutfitTransformerEngine()
        logger.info("OutfitTransformerEngine ready (device=%s)", _ot_engine._device or "lazy")
    return _ot_engine


_clothes_seg = None
_category_classifier = None

def get_clothes_segmenter():
    global _clothes_seg
    if _clothes_seg is None:
        from ai_svc.core.clothes_segmenter import ClothesSegmenter
        _clothes_seg = ClothesSegmenter()
        logger.info("ClothesSegmenter ready")
    return _clothes_seg


def _decode_b64_image(b64: str):
    raw = base64.b64decode(b64)
    return ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")


WARDROBE_LABELS = [
    "top", "pants", "skirt", "dress", "coat", "jacket", "belt", "bag",
    "hat", "glasses", "scarf", "feet", "shorts", "jewelry",
]

CATEGORY_PROMPTS = {
    "top": [
        "a product photo of a shirt, t-shirt, blouse, sweater, hoodie, or top",
        "a fashion catalog image of an upper body clothing item",
    ],
    "pants": [
        "a product photo of pants, jeans, trousers, joggers, or leggings",
        "a fashion catalog image of long bottom clothing",
    ],
    "skirt": [
        "a product photo of a skirt",
        "a fashion catalog image of a skirt bottom",
    ],
    "dress": [
        "a product photo of a dress, gown, jumpsuit, or one piece outfit",
        "a fashion catalog image of an all body clothing item",
    ],
    "coat": [
        "a product photo of a coat, trench coat, overcoat, or long outerwear",
    ],
    "jacket": [
        "a product photo of a jacket, blazer, bomber jacket, or short outerwear",
    ],
    "belt": ["a product photo of a belt"],
    "bag": ["a product photo of a bag, handbag, tote, backpack, purse, or crossbody bag"],
    "hat": ["a product photo of a hat, cap, or beanie"],
    "glasses": ["a product photo of glasses, sunglasses, or eyewear"],
    "scarf": ["a product photo of a scarf or shawl"],
    "feet": [
        "a product photo of shoes, sneakers, boots, loafers, sandals, or footwear",
        "a fashion catalog image of footwear",
    ],
    "shorts": ["a product photo of shorts"],
    "jewelry": ["a product photo of jewelry, necklace, bracelet, ring, or earrings"],
}

WARDROBE_STYLE_GROUPS = [
    "streetwear",
    "gorpcore_and_techwear",
    "high_end_classy",
    "academia_and_preppy",
    "clean_minimalist",
    "grunge_and_biker",
    "coastal_and_resort",
    "soft_coquette",
    "retro_americana",
    "boho_artistic",
    "athleisure",
    "clubwear_maximalist",
    "modest_hijabi",
    "archive_fashion",
]

LABEL_TEXT_KEYWORDS = [
    ("feet", ("sneaker", "sneakers", "shoe", "shoes", "boot", "boots", "loafer", "loafers", "trainer", "trainers", "sandal", "sandals", "footwear")),
    ("jacket", ("jacket", "bomber", "blazer", "outerwear", "windbreaker", "parka")),
    ("coat", ("coat", "overcoat", "trench")),
    ("bag", ("bag", "backpack", "tote", "purse", "crossbody", "messenger")),
    ("pants", ("pants", "trousers", "jeans", "chinos")),
    ("shorts", ("shorts",)),
    ("skirt", ("skirt",)),
    ("dress", ("dress", "gown", "jumpsuit", "romper")),
    ("hat", ("hat", "cap", "beanie")),
    ("glasses", ("glasses", "sunglasses", "eyewear")),
    ("belt", ("belt",)),
    ("scarf", ("scarf",)),
    ("jewelry", ("jewelry", "necklace", "bracelet", "ring", "earrings")),
    ("top", ("shirt", "t-shirt", "tee", "sweater", "hoodie", "blouse", "polo", "crewneck", "top")),
]


def _l2_normalize(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


class FashionClipCategoryClassifier:
    """Zero-shot garment category classifier for photo-only wardrobe uploads."""

    def __init__(self):
        try:
            from fashion_clip.fashion_clip import FashionCLIP
        except Exception as exc:
            raise RuntimeError(f"fashion-clip is not installed in this Python environment: {exc}") from exc

        self.model = FashionCLIP(os.getenv("FASHION_CLIP_MODEL", "fashion-clip"))
        self.prompt_labels: list[str] = []
        prompts: list[str] = []
        for label, label_prompts in CATEGORY_PROMPTS.items():
            for prompt in label_prompts:
                self.prompt_labels.append(label)
                prompts.append(prompt)
        text_features = self.model.encode_text(prompts, batch_size=32)
        self.text_features = _l2_normalize(text_features.astype(np.float32))
        self.backend = f"fashion_clip_zero_shot:{getattr(self.model, 'model_name', 'fashion-clip')}"

    def classify(self, image: Image.Image, top_k: int = 5) -> list[dict]:
        image_features = self.model.encode_images([image], batch_size=1)
        image_features = _l2_normalize(image_features.astype(np.float32))
        prompt_scores = image_features[0] @ self.text_features.T
        label_scores: dict[str, float] = {}
        for label, score in zip(self.prompt_labels, prompt_scores):
            label_scores[label] = max(label_scores.get(label, -1.0), float(score))
        ranked = sorted(label_scores.items(), key=lambda item: item[1], reverse=True)
        return [
            {"label": label, "score": round(score, 4)}
            for label, score in ranked[:max(1, min(top_k, len(ranked)))]
        ]


def get_category_classifier():
    global _category_classifier
    if _category_classifier is None:
        _category_classifier = FashionClipCategoryClassifier()
        logger.info("FashionCLIP category classifier ready")
    return _category_classifier


STYLE_ALIASES = {
    "old money": "high_end_classy",
    "quiet luxury": "high_end_classy",
    "smart casual": "high_end_classy",
    "luxury": "high_end_classy",
    "classy": "high_end_classy",
    "preppy": "academia_and_preppy",
    "academia": "academia_and_preppy",
    "minimalist": "clean_minimalist",
    "minimalism": "clean_minimalist",
    "clean girl": "clean_minimalist",
    "resort": "coastal_and_resort",
    "resort wear": "coastal_and_resort",
    "coastal": "coastal_and_resort",
    "beach": "coastal_and_resort",
    "grunge": "grunge_and_biker",
    "biker": "grunge_and_biker",
    "techwear": "gorpcore_and_techwear",
    "gorpcore": "gorpcore_and_techwear",
    "outdoor": "gorpcore_and_techwear",
    "coquette": "soft_coquette",
    "soft": "soft_coquette",
    "bohemian": "boho_artistic",
    "boho": "boho_artistic",
    "retro": "retro_americana",
    "americana": "retro_americana",
    "athletic": "athleisure",
    "sporty": "athleisure",
    "clubwear": "clubwear_maximalist",
    "maximalist": "clubwear_maximalist",
    "modest": "modest_hijabi",
    "hijabi": "modest_hijabi",
    "archive": "archive_fashion",
    "vintage designer": "archive_fashion",
}


def _encode_image_for_vlm(image: Image.Image, max_size: int = 1024) -> str:
    img = image.copy()
    img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def _parse_json_object(raw: str) -> dict:
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        start = raw.find("{")
        end = raw.rfind("}")
        if start >= 0 and end > start:
            try:
                data = json.loads(raw[start:end + 1])
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}
    return {}


def _as_str_list(value, limit: int = 8) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        text = str(item).strip().lower()
        if text and text not in out:
            out.append(text[:64])
        if len(out) >= limit:
            break
    return out


def _normalize_style_tags(*values) -> list[str]:
    raw_terms: list[str] = []
    for value in values:
        raw_terms.extend(_as_str_list(value, limit=12))

    allowed = set(WARDROBE_STYLE_GROUPS)
    tags: list[str] = []
    for term in raw_terms:
        key = term.strip().lower().replace("-", "_").replace(" ", "_")
        mapped = key if key in allowed else STYLE_ALIASES.get(term.strip().lower())
        if mapped in allowed and mapped not in tags:
            tags.append(mapped)
    return tags[:4]


def _label_from_text(*values: object) -> Optional[str]:
    text = " ".join(str(value or "") for value in values).lower()
    if not text.strip():
        return None
    for label, keywords in LABEL_TEXT_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return label
    return None


def _items_with_images(items: list) -> list:
    """Turn [{id, category, image_b64, description?}] into engine item dicts with PIL images."""
    out = []
    for it in items:
        out.append({
            "id": it.id,
            "category": it.category,
            "description": getattr(it, "description", None),
            "image": _decode_b64_image(it.image_b64),
        })
    return out

# ── Schemas ──────────────────────────────────────────────────────────────────
class EmbedRequest(BaseModel):
    image_b64: str

class EmbedResponse(BaseModel):
    embedding: list[float]
    elapsed_ms: float

class ItemIn(BaseModel):
    id: str
    label: str
    embedding: list[float]

class SuggestRequest(BaseModel):
    items: list[ItemIn]
    target_style: str
    top_k: int = 5

class SuggestRandomRequest(BaseModel):
    items: list[ItemIn]
    top_k_per_style: int = 2

class SuggestCompleteRequest(BaseModel):
    items: list[ItemIn]
    fixed_item_id: str
    top_k_per_style: int = 2

class SuggestResponse(BaseModel):
    target_style: str
    suggestions: list[dict]
    elapsed_ms: float

class SuggestRandomResponse(BaseModel):
    suggestions: list[dict]
    elapsed_ms: float

class WardrobeAnnotateRequest(BaseModel):
    image_b64: str
    label: Optional[str] = None
    name: Optional[str] = None

class WardrobeAnnotateResponse(BaseModel):
    suggested_label: str
    suggested_name: str
    style_tags: list[str]
    colors: list[str]
    materials: list[str]
    pattern: str
    season: str
    formality: str
    confidence: float
    notes: str
    model: str
    elapsed_ms: float

# ── Outfit Transformer schemas ───────────────────────────────────────────────
class WardrobeCategoryRequest(BaseModel):
    image_b64: str
    top_k: int = 5


class WardrobeCategoryScore(BaseModel):
    label: str
    score: float


class WardrobeCategoryResponse(BaseModel):
    label: str
    score: float
    margin: float
    top_k: list[WardrobeCategoryScore]
    backend: str
    elapsed_ms: float


class OTItem(BaseModel):
    id: str
    category: str = ""
    image_b64: str
    description: Optional[str] = None

class OTScoreRequest(BaseModel):
    items: list[OTItem]

class OTScoreResponse(BaseModel):
    score: float
    backend: str
    elapsed_ms: float

class OTRecommendRequest(BaseModel):
    items: list[OTItem]
    top_k: int = 5
    fixed_item_id: Optional[str] = None
    fixed_item_ids: list[str] = []

class OTCompleteRequest(BaseModel):
    seed_items: list[OTItem]
    candidate_items: list[OTItem]
    target_category: str = ""
    top_k: int = 5

class OTPolyvoreRequest(BaseModel):
    seed_items: list[OTItem]
    gender: str = "female"
    target_category: str = ""
    top_k: int = 8
    # Taxonomy-aware mode: retrieve the top items for EVERY taxonomy slot except
    # the seed items' own slots (one ranked shelf per missing class).
    per_slot: bool = False
    top_k_per_slot: int = 3
    exclude_slots: list[str] = []

class OTListResponse(BaseModel):
    results: list[dict]
    backend: str
    elapsed_ms: float

# ── Endpoints ────────────────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {"status": "ok", "service": "ml-backend"}

@app.get("/wardrobe/styles")
def list_styles():
    engine = get_engine()
    groups = engine.get_style_groups()
    return {"styles": groups, "count": len(groups)}


@app.post("/wardrobe/classify-category", response_model=WardrobeCategoryResponse)
def classify_wardrobe_category(req: WardrobeCategoryRequest):
    """Classify the main garment category from the image without filename or user text."""
    t0 = time.perf_counter()
    try:
        pil = _decode_b64_image(req.image_b64)
    except Exception as exc:
        raise HTTPException(400, f"Cannot decode image: {exc}")

    try:
        classifier = get_category_classifier()
        top_k = max(1, min(req.top_k, len(WARDROBE_LABELS)))
        scores = classifier.classify(pil, top_k=top_k)
    except Exception as exc:
        raise HTTPException(503, f"FashionCLIP category classification failed: {exc}") from exc

    if not scores:
        raise HTTPException(500, "FashionCLIP category classification returned no scores")

    score = float(scores[0]["score"])
    second = float(scores[1]["score"]) if len(scores) > 1 else score
    return WardrobeCategoryResponse(
        label=str(scores[0]["label"]),
        score=score,
        margin=round(score - second, 4),
        top_k=[WardrobeCategoryScore(label=str(item["label"]), score=float(item["score"])) for item in scores],
        backend=classifier.backend,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    )


@app.post("/wardrobe/annotate", response_model=WardrobeAnnotateResponse)
def annotate_wardrobe_item(req: WardrobeAnnotateRequest):
    """Use the local VLM to turn an uploaded garment image into wardrobe metadata."""
    import httpx

    t0 = time.perf_counter()
    try:
        pil = _decode_b64_image(req.image_b64)
    except Exception as exc:
        raise HTTPException(400, f"Cannot decode image: {exc}")

    host = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
    model = os.getenv("VLM_MODEL", "qwen2.5vl:7b")
    user_label = (req.label or "").strip().lower()
    trusted_label = user_label if user_label in WARDROBE_LABELS else ""
    label_context = trusted_label or "unknown (no trusted user category)"
    prompt = f"""
You are a fashion wardrobe metadata annotator for a style recommendation app.
Focus on the single main garment/product in the image. Be conservative.
Do not invent fit, material, cut, or product type details unless they are clearly visible.
Avoid stock phrases like fitted knit top, cropped knit sweater, leather biker jacket, or graphic tee unless the image clearly shows that exact item.
Do not include color in suggested_name unless the color is obvious and central; the app extracts colors separately.
If uncertain, use a simple category/subtype name, such as "Sneakers", "Jacket", "Trousers", or "Long sleeve top".

Allowed labels: {", ".join(WARDROBE_LABELS)}
Allowed app style groups: {", ".join(WARDROBE_STYLE_GROUPS)}
User-provided label: {label_context}
User-provided name: {req.name or "none"}

Return ONLY JSON with exactly these keys:
suggested_label: one allowed label. If the user label is unknown, infer from the visual item and item name; do not default to top.
suggested_name: short literal item name, max 4 words, only visible facts
style_tags: 1-4 values from allowed app style groups only
colors: 1-5 plain garment color names; ignore background, canvas, shadows, or cutout artifacts
materials: 0-4 likely fabric/material words
pattern: plain pattern word such as solid, striped, floral, logo, plaid, denim, leather, unknown
season: one of spring, summer, autumn, winter, all-season, unknown
formality: one of casual, smart-casual, formal, sporty, party, unknown
confidence: number from 0 to 1
notes: under 16 words, visual facts only
"""
    try:
        resp = httpx.post(
            f"{host}/api/generate",
            json={
                "model": model,
                "prompt": prompt,
                "images": [_encode_image_for_vlm(pil)],
                "stream": False,
                "format": "json",
                "options": {"temperature": 0.1},
            },
            timeout=120.0,
        )
        resp.raise_for_status()
    except Exception as exc:
        raise HTTPException(503, f"Ollama wardrobe annotation failed: {exc}")

    raw = resp.json().get("response", "")
    data = _parse_json_object(raw)
    style_tags = _normalize_style_tags(
        data.get("style_tags"),
        data.get("primary_style"),
        data.get("secondary_styles"),
        data.get("vibes"),
    )

    label = str(data.get("suggested_label") or trusted_label or "").strip().lower()
    if label not in WARDROBE_LABELS:
        label = trusted_label
    if label not in WARDROBE_LABELS:
        label = "top"
    text_label = _label_from_text(data.get("suggested_name"), data.get("notes"), req.name)
    if text_label and (not trusted_label or label == "top" or trusted_label == "top"):
        label = text_label

    try:
        confidence = float(data.get("confidence", 0.0))
    except Exception:
        confidence = 0.0

    return WardrobeAnnotateResponse(
        suggested_label=label,
        suggested_name=str(data.get("suggested_name") or req.name or f"{label.title()} item")[:80],
        style_tags=style_tags,
        colors=_as_str_list(data.get("colors"), limit=5),
        materials=_as_str_list(data.get("materials"), limit=4),
        pattern=str(data.get("pattern") or "unknown")[:40],
        season=str(data.get("season") or "unknown")[:40],
        formality=str(data.get("formality") or "unknown")[:40],
        confidence=max(0.0, min(confidence, 1.0)),
        notes=str(data.get("notes") or "")[:160],
        model=model,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    )

@app.post("/wardrobe/embed", response_model=EmbedResponse)
def embed_image(req: EmbedRequest):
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
    t0 = time.perf_counter()
    engine = get_engine()
    from ai_svc.core.wardrobe_engine import WardrobeItemInfo

    items = [
        WardrobeItemInfo(
            id=item.id, label=item.label, name=item.id,
            embedding=np.array(item.embedding, dtype=np.float32), image_url=""
        ) for item in req.items
    ]

    suggestions = engine.suggest_outfits(items, req.target_style, top_k=req.top_k)
    results = [
        {
            "item_ids": [i.id for i in s.items],
            "template": s.template,
            "style_match_score": s.style_match_score,
            "integrity_score": s.integrity_score,
            "combined_score": s.combined_score,
        } for s in suggestions
    ]

    return SuggestResponse(
        target_style=req.target_style,
        suggestions=results,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    )

@app.post("/wardrobe/suggest_random", response_model=SuggestRandomResponse)
def suggest_random(req: SuggestRandomRequest):
    t0 = time.perf_counter()
    engine = get_engine()
    from ai_svc.core.wardrobe_engine import WardrobeItemInfo

    items = [
        WardrobeItemInfo(
            id=item.id, label=item.label, name=item.id,
            embedding=np.array(item.embedding, dtype=np.float32), image_url=""
        ) for item in req.items
    ]

    suggestions = engine.suggest_random_outfits(items, top_k_per_style=req.top_k_per_style)
    results = [
        {
            "item_ids": [i.id for i in s.items],
            "template": s.template,
            "style": getattr(s, 'best_style', 'unknown'),
            "style_match_score": s.style_match_score,
            "integrity_score": s.integrity_score,
            "combined_score": s.combined_score,
        } for s in suggestions
    ]

    return SuggestRandomResponse(
        suggestions=results,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    )

@app.post("/wardrobe/complete", response_model=SuggestRandomResponse)
def complete_outfit(req: SuggestCompleteRequest):
    t0 = time.perf_counter()
    engine = get_engine()
    from ai_svc.core.wardrobe_engine import WardrobeItemInfo

    items = [
        WardrobeItemInfo(
            id=item.id, label=item.label, name=item.id,
            embedding=np.array(item.embedding, dtype=np.float32), image_url=""
        ) for item in req.items
    ]

    suggestions = engine.suggest_random_outfits(items, top_k_per_style=req.top_k_per_style, fixed_item_id=req.fixed_item_id)
    results = [
        {
            "item_ids": [i.id for i in s.items],
            "template": s.template,
            "style": getattr(s, 'best_style', 'unknown'),
            "style_match_score": s.style_match_score,
            "integrity_score": s.integrity_score,
            "combined_score": s.combined_score,
        } for s in suggestions
    ]

    return SuggestRandomResponse(
        suggestions=results,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    )

# ── Outfit Transformer endpoints (Polyvore-trained recommender) ──────────────
@app.post("/wardrobe/ot/score", response_model=OTScoreResponse)
def ot_score(req: OTScoreRequest):
    t0 = time.perf_counter()
    eng = get_ot_engine()
    try:
        items = _items_with_images(req.items)
        score = eng.score_outfit(items)
    except Exception as exc:
        logger.exception("ot_score failed")
        raise HTTPException(500, f"Outfit Transformer score failed: {exc}")
    return OTScoreResponse(
        score=score,
        backend=eng.last_operation_backend,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    )


@app.post("/wardrobe/ot/recommend", response_model=OTListResponse)
def ot_recommend(req: OTRecommendRequest):
    """Best whole outfits assembled from the user's OWN wardrobe items."""
    t0 = time.perf_counter()
    eng = get_ot_engine()
    try:
        items = _items_with_images(req.items)
        results = eng.recommend_combinations(
            items, top_k=req.top_k,
            fixed_item_id=req.fixed_item_id, fixed_item_ids=req.fixed_item_ids,
        )
    except Exception as exc:
        logger.exception("ot_recommend failed")
        raise HTTPException(500, f"Outfit Transformer recommend failed: {exc}")
    return OTListResponse(
        results=results,
        backend=eng.last_operation_backend,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    )


@app.post("/wardrobe/ot/complete", response_model=OTListResponse)
def ot_complete(req: OTCompleteRequest):
    """Rank candidate items by how well they complete a partial outfit (CIR)."""
    t0 = time.perf_counter()
    eng = get_ot_engine()
    try:
        seed = _items_with_images(req.seed_items)
        cands = _items_with_images(req.candidate_items)
        results = eng.complete_outfit(seed, cands, target_category=req.target_category, top_k=req.top_k)
    except Exception as exc:
        logger.exception("ot_complete failed")
        raise HTTPException(500, f"Outfit Transformer complete failed: {exc}")
    return OTListResponse(
        results=results,
        backend=eng.last_operation_backend,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    )


class SegmentRequest(BaseModel):
    image_b64: str
    crop: bool = True

class SegmentResponse(BaseModel):
    image_b64: str
    changed: bool
    elapsed_ms: float


@app.post("/wardrobe/segment-clothes", response_model=SegmentResponse)
def segment_clothes(req: SegmentRequest):
    """Remove the background from a clothing photo (segformer_b2_clothes)."""
    t0 = time.perf_counter()
    try:
        img = _decode_b64_image(req.image_b64)
    except Exception as exc:
        raise HTTPException(400, f"Cannot decode image: {exc}")
    try:
        seg = get_clothes_segmenter()
        cleaned = seg.remove_background(img, crop=req.crop)
        changed = cleaned.size != img.size or True
    except Exception as exc:
        logger.exception("segment_clothes failed")
        raise HTTPException(500, f"Segmentation failed: {exc}")
    buf = io.BytesIO()
    cleaned.save(buf, "JPEG", quality=92)
    return SegmentResponse(
        image_b64=base64.b64encode(buf.getvalue()).decode("utf-8"),
        changed=changed,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    )


@app.post("/wardrobe/ot/complete-polyvore", response_model=OTListResponse)
def ot_complete_polyvore(req: OTPolyvoreRequest):
    """CIR over the full gender-filtered Polyvore catalog (KNN), images served."""
    import shutil
    t0 = time.perf_counter()
    eng = get_ot_engine()
    index_dir = str(_default_polyvore_index())
    # Served dir is shared into the ai-service container as /ai/polyvore-images.
    rec_dir = PROJECT_ROOT / "services" / "ai-service" / "data" / "polyvore_swipe" / "_rec"
    rec_dir.mkdir(parents=True, exist_ok=True)
    try:
        seed = _items_with_images(req.seed_items)
        if req.per_slot:
            by_slot = eng.complete_from_polyvore_per_slot(
                seed, gender=req.gender, index_dir=index_dir,
                exclude_slots=req.exclude_slots, top_k_per_slot=req.top_k_per_slot,
            )
            results = []
            for slot, slot_results in by_slot.items():
                for r in slot_results:
                    r["slot"] = slot
                    results.append(r)
        else:
            results = eng.complete_from_polyvore(
                seed, gender=req.gender, index_dir=index_dir,
                target_category=req.target_category, top_k=req.top_k,
            )
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))
    except Exception as exc:
        logger.exception("ot_complete_polyvore failed")
        raise HTTPException(500, f"Outfit Transformer Polyvore CIR failed: {exc}")

    # Copy each recommended image into the served dir and rewrite to a URL.
    for r in results:
        src = r.pop("image", None)
        iid = r.get("item_id")
        if src and iid:
            try:
                dst = rec_dir / f"{iid}.jpg"
                if not dst.exists():
                    shutil.copy(src, dst)
                r["image_url"] = f"/ai/polyvore-images/_rec/{iid}.jpg"
            except Exception:
                r["image_url"] = None
    return OTListResponse(
        results=results,
        backend=eng.last_operation_backend,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    )


@app.post("/ai/video-vibe-check")
async def video_vibe_check(
    video: UploadFile = File(...),
    requested_vibe: str = Form(...),
    include_vlm: bool = Form(True),
    frame_count: int = Form(3),
):
    if not video.content_type or not video.content_type.startswith("video/"):
        raise HTTPException(400, "File must be a video")
    raw = await video.read()
    if not raw:
        raise HTTPException(400, "Video file is empty")

    from pipeline.inference.video_vibe_review import review_video_file
    return review_video_file(
        raw,
        filename=video.filename or "outfit.mp4",
        requested_vibe=requested_vibe,
        include_vlm=include_vlm,
        frame_count=max(1, min(frame_count, 5)),
    )


class TryOnRequest(BaseModel):
    person_image_b64: str
    garment_image_b64: str
    category: str


_tryon_pipeline = None


def get_tryon_pipeline():
    """
    Return the active VTON backend (selected by the VTON_MODEL env: fashn |
    fitdit | leffa). Returns None to signal "use the mock" when the backend's
    weights/repo aren't available.
    """
    global _tryon_pipeline
    if _tryon_pipeline is not None:
        return _tryon_pipeline
    try:
        import os as _os
        from vton_backends import get_backend
        backend = get_backend(_os.getenv("VTON_MODEL", "fashn"))
        if not backend.available():
            logger.warning("VTON backend '%s' not available (weights missing); using mock.", backend.name)
            return None
        _tryon_pipeline = backend
        logger.info("VTON backend '%s' selected", backend.name)
        return _tryon_pipeline
    except Exception as exc:
        logger.warning("Could not initialize VTON backend: %s. Using fallback mock try-on.", exc)
        return None


def run_mock_tryon(person_img: Image.Image, garment_img: Image.Image, category: str) -> Image.Image:
    person_w, person_h = person_img.size

    if category == "tops":
        gw = max(1, int(person_w * 0.5))
        gh = max(1, int(person_h * 0.45))
        pos_x = int((person_w - gw) / 2)
        pos_y = int(person_h * 0.2)
    elif category == "bottoms":
        gw = max(1, int(person_w * 0.5))
        gh = max(1, int(person_h * 0.45))
        pos_x = int((person_w - gw) / 2)
        pos_y = int(person_h * 0.5)
    else:  # one-pieces / dress
        gw = max(1, int(person_w * 0.55))
        gh = max(1, int(person_h * 0.65))
        pos_x = int((person_w - gw) / 2)
        pos_y = int(person_h * 0.2)

    g_resized = garment_img.resize((gw, gh), Image.Resampling.LANCZOS)

    # Simple blend: paste a semi-transparent version
    result = person_img.copy()

    # Create canvas for transparency paste
    g_canvas = Image.new("RGBA", person_img.size, (0, 0, 0, 0))
    g_canvas.paste(g_resized.convert("RGBA"), (pos_x, pos_y))

    # Blend overlay
    result = Image.alpha_composite(result.convert("RGBA"), g_canvas)

    # Add text banner
    from PIL import ImageDraw
    draw = ImageDraw.Draw(result)
    draw.rectangle([10, 10, 200, 32], fill=(168, 85, 247, 200))  # purple
    draw.text((15, 13), "TRY-ON PREVIEW (MOCK)", fill=(255, 255, 255, 255))

    return result.convert("RGB")


@app.post("/ai/try-on")
def try_on(req: TryOnRequest):
    t0 = time.perf_counter()
    try:
        person_bytes = base64.b64decode(req.person_image_b64)
        person_img = Image.open(io.BytesIO(person_bytes)).convert("RGB")

        garment_bytes = base64.b64decode(req.garment_image_b64)
        garment_img = Image.open(io.BytesIO(garment_bytes)).convert("RGB")
    except Exception as exc:
        raise HTTPException(400, f"Cannot decode images: {exc}")

    backend = get_tryon_pipeline()
    if backend is not None:
        try:
            out_img = backend.run(person_img, garment_img, req.category)
            logger.info("VTON inference succeeded (%s)", getattr(backend, "name", "?"))
        except Exception as exc:
            logger.warning("VTON inference failed: %s. Falling back to mock.", exc)
            out_img = run_mock_tryon(person_img, garment_img, req.category)
    else:
        out_img = run_mock_tryon(person_img, garment_img, req.category)

    # Encode output to base64
    out_buf = io.BytesIO()
    out_img.save(out_buf, "JPEG", quality=90)
    out_b64 = base64.b64encode(out_buf.getvalue()).decode("utf-8")

    return {
        "image_b64": out_b64,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
    }

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8010)
    args = parser.parse_args()
    logger.info("ML Backend starting on %s:%d", args.host, args.port)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
