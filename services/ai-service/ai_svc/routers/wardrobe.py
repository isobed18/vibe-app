"""Wardrobe API — add items, get suggestions, manage wardrobe.

POST /ai/wardrobe/items          — upload item image → FASHN parse + embed → store
GET  /ai/wardrobe/items          — list user's wardrobe items
DELETE /ai/wardrobe/items/{id}   — remove item
POST /ai/wardrobe/suggest        — get outfit suggestions for a style group
GET  /ai/wardrobe/styles         — list available style groups
"""
from __future__ import annotations

import io
import itertools
import json
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Optional

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore[assignment]
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, BackgroundTasks
from PIL import Image
from sqlalchemy.orm import Session

from ai_svc.core.auth import get_current_user_id
from ai_svc.core.wardrobe_engine import (
    WardrobeItemInfo,
    get_wardrobe_engine,
)
from ai_svc.core.wardrobe_ranking import catalog_ranking_v2, label_matches_slot, merge_ranking_v2, ranking_v2_breakdown
from ai_svc.database import get_db
from ai_svc.models.wardrobe import OutfitReaction, WardrobeItem, TryOnUsage, SavedOutfit
from pydantic import BaseModel as _BaseModel

logger = logging.getLogger("vibe.ai.wardrobe")

router = APIRouter(prefix="/ai/wardrobe", tags=["wardrobe"])

# ── Clothing label detection heuristic ────────────────────────────────────────
# Simple category mapping from user input; can be overridden by FASHN later
VALID_LABELS = {
    "top", "pants", "skirt", "dress", "coat", "jacket", "belt", "bag",
    "hat", "glasses", "scarf", "feet", "shorts", "jewelry",
}

CATEGORY_CLASSIFIER_MIN_SCORE = float(os.getenv("WARDROBE_CATEGORY_MIN_SCORE", "0.22"))
CATEGORY_CLASSIFIER_MIN_MARGIN = float(os.getenv("WARDROBE_CATEGORY_MIN_MARGIN", "0.01"))

FALLBACK_OUTFIT_TEMPLATES = [
    ["top", "pants", "feet"],
    ["top", "shorts", "feet"],
    ["top", "skirt", "feet"],
    ["dress", "feet"],
    ["top", "pants", "jacket", "feet"],
    ["top", "pants", "coat", "feet"],
    ["dress", "jacket", "feet"],
    ["top", "pants", "feet", "bag"],
    ["dress", "feet", "bag"],
]

FALLBACK_SLOT_ALIASES = {
    "top": {"top", "tops", "shirt", "t-shirt", "tee", "blouse", "sweater", "hoodie"},
    "pants": {"pants", "bottoms", "trousers", "jeans", "skirt", "shorts"},
    "skirt": {"skirt", "bottoms"},
    "shorts": {"shorts", "bottoms"},
    "dress": {"dress", "all-body", "jumpsuit", "one-piece"},
    "feet": {"feet", "shoes", "shoe", "sneakers", "boots", "heels"},
    "bag": {"bag", "bags", "handbag", "backpack"},
    "jacket": {"jacket", "coat"},
    "coat": {"coat", "jacket"},
}

# Users with unlimited virtual try-on (no daily cap). Comma-separated user ids in
# UNLIMITED_VTO_USER_IDS; defaults include ishak + deniz for testing.
_DEFAULT_UNLIMITED = "fd82631f-b9a8-4d8e-b87d-a0d713dd2c5a,25da805c-b05b-42bb-bbc0-8ed51a48675b"
UNLIMITED_VTO_USER_IDS = {
    u.strip() for u in os.getenv("UNLIMITED_VTO_USER_IDS", _DEFAULT_UNLIMITED).split(",") if u.strip()
}


def _pick_background_color(pil_image: Image.Image) -> tuple[int, int, int]:
    """Pick black or white background based on image brightness.

    Avoids black bg for dark clothes and white bg for light clothes.
    """
    small = pil_image.copy()
    small.thumbnail((64, 64))
    pixels = np.array(small).reshape(-1, 3)
    avg_brightness = pixels.mean()
    # Dark clothes (avg < 80) → white bg; otherwise → black bg
    return (255, 255, 255) if avg_brightness < 80 else (0, 0, 0)


def _extract_dominant_colors(pil_image: Image.Image, n: int = 3) -> list[str]:
    """Extract top-N garment colors while ignoring the cutout canvas."""
    if np is None:
        return []

    small = pil_image.convert("RGB")
    small.thumbnail((160, 160), Image.Resampling.LANCZOS)
    arr = np.array(small)
    if arr.size == 0:
        return []

    flat = arr.reshape(-1, 3).astype(np.int16)
    h, w, _ = arr.shape
    corner_patch = max(2, min(h, w) // 10)
    corners = np.concatenate(
        [
            arr[:corner_patch, :corner_patch].reshape(-1, 3),
            arr[:corner_patch, -corner_patch:].reshape(-1, 3),
            arr[-corner_patch:, :corner_patch].reshape(-1, 3),
            arr[-corner_patch:, -corner_patch:].reshape(-1, 3),
        ],
        axis=0,
    ).astype(np.int16)
    bg = np.median(corners, axis=0)
    distance_from_bg = np.linalg.norm(flat - bg, axis=1)
    bg_mask = distance_from_bg < 30
    if bg_mask.mean() > 0.18 and (~bg_mask).sum() >= 80:
        flat = flat[~bg_mask]

    if len(flat) == 0:
        return []

    bucket_size = 24
    buckets = ((flat // bucket_size) * bucket_size + bucket_size // 2).clip(0, 255).astype(np.uint8)
    unique, counts = np.unique(buckets, axis=0, return_counts=True)
    sorted_idx = np.argsort(-counts)[:n]
    return [f"#{int(r):02x}{int(g):02x}{int(b):02x}" for r, g, b in unique[sorted_idx]]


def _create_display_image(
    pil_image: Image.Image, bg_color: tuple[int, int, int], target_size: int = 512
) -> Image.Image:
    """Place clothing item on a clean solid background, centered and padded."""
    # Fit image within target_size keeping aspect ratio
    img = pil_image.copy()
    img.thumbnail((target_size - 40, target_size - 40), Image.Resampling.LANCZOS)

    # Create background
    bg = Image.new("RGB", (target_size, target_size), bg_color)
    # Center paste
    x = (target_size - img.width) // 2
    y = (target_size - img.height) // 2
    bg.paste(img, (x, y))
    return bg


def _serialize_item(item: WardrobeItem) -> dict:
    return {
        "id": item.id,
        "label": item.label,
        "name": item.name,
        "image_url": item.image_url,
        "thumbnail_url": item.thumbnail_url,
        "dominant_colors": json.loads(item.dominant_colors) if item.dominant_colors else [],
        "style_tags": json.loads(item.style_tags) if item.style_tags else [],
        "source": item.source,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "has_embedding": item.embedding_blob is not None,
    }


def _segment_clothes_via_helper(raw: bytes) -> Optional[bytes]:
    """Background-remove a clothing photo via the GPU helper (segformer). None on failure."""
    import base64
    import httpx
    helper = os.environ.get("WARDROBE_HELPER_URL", "http://host.docker.internal:8010")
    try:
        resp = httpx.post(
            f"{helper}/wardrobe/segment-clothes",
            json={"image_b64": base64.b64encode(raw).decode("utf-8"), "crop": True},
            timeout=60.0,
        )
        if resp.status_code == 200:
            return base64.b64decode(resp.json()["image_b64"])
        logger.warning("segment-clothes non-200: %s", resp.status_code)
    except Exception as exc:
        logger.warning("segment-clothes failed: %s", exc)
    return None


@router.post("/segment-preview")
async def segment_preview(
    image: UploadFile = File(...),
    _user_id: str = Depends(get_current_user_id),
):
    """Return an AI-segmented preview before the wardrobe item is saved."""
    import base64

    raw = await image.read()
    processed = _segment_clothes_via_helper(raw)
    preview = processed or raw
    return {
        "image_b64": base64.b64encode(preview).decode("utf-8"),
        "mime_type": "image/jpeg" if processed else (image.content_type or "image/jpeg"),
        "changed": processed is not None,
        "fallback": processed is None,
        "warning": None if processed else "Segmentation helper is unavailable; original image is shown.",
    }


def _embed_via_helper(raw: bytes):
    """Embed an image via the GPU helper /wardrobe/embed (the container lacks the
    embedding deps). Returns a numpy array or None."""
    import base64
    import httpx
    helper = os.environ.get("WARDROBE_HELPER_URL", "http://host.docker.internal:8010")
    try:
        resp = httpx.post(
            f"{helper}/wardrobe/embed",
            json={"image_b64": base64.b64encode(raw).decode("utf-8")},
            timeout=30.0,
        )
        if resp.status_code == 200:
            return np.array(resp.json()["embedding"], dtype=np.float32)
    except Exception as exc:
        logger.warning("embed via helper failed: %s", exc)
    return None


def _classify_category_via_helper(raw: bytes) -> dict | None:
    """Classify the uploaded garment category via FashionCLIP. Best-effort only."""
    import base64
    import httpx

    helper = os.environ.get("WARDROBE_HELPER_URL", "http://host.docker.internal:8010")
    request_id = str(uuid.uuid4())
    try:
        resp = httpx.post(
            f"{helper}/wardrobe/classify-category",
            json={"image_b64": base64.b64encode(raw).decode("utf-8"), "top_k": 5},
            headers={"X-Request-ID": request_id},
            timeout=60.0,
        )
        if resp.status_code == 200:
            return resp.json()
        logger.warning("wardrobe category classify non-200: status=%s request_id=%s", resp.status_code, request_id)
    except Exception as exc:
        logger.warning("wardrobe category classify failed: request_id=%s error=%s", request_id, exc)
    return None


def _trusted_category_from_classifier(result: dict | None) -> Optional[str]:
    if not result:
        return None
    label = str(result.get("label") or "").strip().lower()
    if label not in VALID_LABELS:
        return None
    try:
        score = float(result.get("score") or 0.0)
        margin = float(result.get("margin") or 0.0)
    except Exception:
        return None
    if score >= CATEGORY_CLASSIFIER_MIN_SCORE and margin >= CATEGORY_CLASSIFIER_MIN_MARGIN:
        return label
    logger.info(
        "wardrobe category classifier low confidence: label=%s score=%.4f margin=%.4f",
        label,
        score,
        margin,
    )
    return None


def _clean_str_list(value, limit: int = 8) -> list[str]:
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


def _annotate_via_helper(raw: bytes, label: str, name: Optional[str]) -> dict | None:
    """Annotate a wardrobe item with the host VLM helper. Best-effort only."""
    import base64
    import httpx

    helper = os.environ.get("WARDROBE_HELPER_URL", "http://host.docker.internal:8010")
    request_id = str(uuid.uuid4())
    try:
        resp = httpx.post(
            f"{helper}/wardrobe/annotate",
            json={
                "image_b64": base64.b64encode(raw).decode("utf-8"),
                "label": label,
                "name": name,
            },
            headers={"X-Request-ID": request_id},
            timeout=120.0,
        )
        if resp.status_code == 200:
            return resp.json()
        logger.warning("wardrobe annotate non-200: status=%s request_id=%s", resp.status_code, request_id)
    except Exception as exc:
        logger.warning("wardrobe annotate failed: request_id=%s error=%s", request_id, exc)
    return None


def _item_style_tags(item: WardrobeItemInfo) -> list[str]:
    if not item.style_tags:
        return []
    return _clean_str_list(item.style_tags, limit=8)


def _label_matches_slot(label: str, slot: str) -> bool:
    return label_matches_slot(label, slot)


def _display_image_url(item: WardrobeItemInfo) -> str:
    return item.display_image_url or item.image_url


def _wardrobe_item_payload(item: WardrobeItemInfo, *, image_url: Optional[str] = None) -> dict:
    display_url = _display_image_url(item)
    return {
        "id": item.id,
        "label": item.label,
        "name": item.name,
        "image_url": image_url or display_url,
        "display_image_url": display_url,
        "model_image_url": item.image_url,
    }


def _fallback_style_name(combo: list[WardrobeItemInfo], target_style: Optional[str]) -> str:
    if target_style:
        return target_style
    for item in combo:
        for tag in _item_style_tags(item):
            if tag not in {"polyvore", "male", "female"}:
                return tag
    return "mixed"


def _fallback_combo_scores(combo: list[WardrobeItemInfo], target_style: Optional[str] = None) -> tuple[str, float, float, float]:
    labels = {str(item.label or "").lower() for item in combo}
    tag_lists = [_item_style_tags(item) for item in combo]
    tags = [tag for tag_list in tag_lists for tag in tag_list]
    style = _fallback_style_name(combo, target_style)

    if target_style:
        exact_hits = sum(1 for tag_list in tag_lists if target_style in tag_list)
        target_words = {part for part in target_style.split("_") if part}
        soft_hits = sum(
            1 for tag in tags
            if tag != target_style and target_words.intersection(tag.split("_"))
        )
        style_match = 0.38 + min(0.46, exact_hits * 0.18 + soft_hits * 0.04)
    else:
        style_match = 0.48 + (0.12 if tags else 0.0)

    has_core = "dress" in labels or ("top" in labels and bool(labels.intersection({"pants", "skirt", "shorts"})))
    has_feet = "feet" in labels
    has_layer = bool(labels.intersection({"jacket", "coat", "bag"}))
    integrity = 0.50
    integrity += 0.24 if has_core else 0.0
    integrity += 0.12 if has_feet else 0.0
    integrity += 0.06 if has_layer else 0.0
    integrity += min(0.06, max(0, len(combo) - 2) * 0.02)

    style_match = round(max(0.0, min(style_match, 0.96)), 3)
    integrity = round(max(0.0, min(integrity, 0.96)), 3)
    combined = round(max(0.0, min(style_match * 0.58 + integrity * 0.42, 0.98)), 3)
    return style, style_match, integrity, combined


def _serialize_fallback_outfit(combo: list[WardrobeItemInfo], template: list[str], target_style: Optional[str]) -> dict:
    style, style_match, integrity, combined = _fallback_combo_scores(combo, target_style)
    payload = {
        "outfit_hash": _outfit_hash([item.id for item in combo]),
        "style": style,
        "items": [
            _wardrobe_item_payload(item)
            for item in combo
        ],
        "template": template,
        "style_match_score": style_match,
        "integrity_score": integrity,
        "combined_score": combined,
        "backend": "tag_heuristic_fallback",
    }
    return merge_ranking_v2(
        payload,
        combo,
        ot_score=combined,
        target_style=target_style,
        backend="tag_heuristic_fallback",
    )


def _fallback_outfit_suggestions(
    items: list[WardrobeItemInfo],
    top_k: int,
    rejected: Optional[set[str]] = None,
    target_style: Optional[str] = None,
    fixed_item_id: Optional[str | list[str]] = None,
) -> list[dict]:
    """Build testable outfit suggestions from labels + VLM style tags."""
    if len(items) < 2:
        return []

    fixed_ids = set()
    if isinstance(fixed_item_id, str):
        fixed_ids = {fixed_item_id}
    elif fixed_item_id:
        fixed_ids = set(fixed_item_id)

    rejected = rejected or set()
    seen: set[str] = set()
    candidates: list[dict] = []
    max_candidates = max(top_k * 24, 24)
    usable_items = [item for item in items if item.image_url]

    for template in FALLBACK_OUTFIT_TEMPLATES:
        slot_items: list[list[WardrobeItemInfo]] = []
        for slot in template:
            matches = [item for item in usable_items if _label_matches_slot(item.label, slot)]
            if not matches:
                slot_items = []
                break
            slot_items.append(matches[:8])
        if not slot_items:
            continue

        for combo_tuple in itertools.product(*slot_items):
            combo = list(combo_tuple)
            ids = [item.id for item in combo]
            if len(set(ids)) != len(ids):
                continue
            if fixed_ids and not fixed_ids <= set(ids):
                continue
            outfit_hash = _outfit_hash(ids)
            if outfit_hash in seen or outfit_hash in rejected:
                continue
            seen.add(outfit_hash)
            candidates.append(_serialize_fallback_outfit(combo, template, target_style))
            if len(candidates) >= max_candidates:
                break
        if len(candidates) >= max_candidates:
            break

    candidates.sort(key=lambda item: item["combined_score"], reverse=True)
    return candidates[:top_k]


def _fallback_fill_slot_suggestions(
    seed_rows: list[WardrobeItemInfo],
    candidate_rows: list[WardrobeItemInfo],
    slot: str,
    top_k: int,
) -> list[dict]:
    out: list[dict] = []
    seed_ids = {item.id for item in seed_rows}
    for item in candidate_rows:
        if item.id in seed_ids or not _label_matches_slot(item.label, slot):
            continue
        combo = [*seed_rows, item]
        _, style_match, integrity, combined = _fallback_combo_scores(combo)
        payload = {
            "id": item.id,
            "label": item.label,
            "name": item.name,
            "image_url": _display_image_url(item),
            "display_image_url": _display_image_url(item),
            "model_image_url": item.image_url,
            "style_match_score": style_match,
            "integrity_score": integrity,
            "backend": "tag_heuristic_fallback",
        }
        out.append(merge_ranking_v2(
            payload,
            combo,
            ot_score=combined,
            target_slot=slot,
            backend="tag_heuristic_fallback",
        ))
    out.sort(key=lambda item: item["score"], reverse=True)
    return out[:top_k]


def _fetch_user_wardrobe(user_id: str) -> list[WardrobeItemInfo]:
    import base64
    import os
    import numpy as np

    from ai_svc.core.http_client import resilient_get

    user_svc_url = os.environ.get("USER_SERVICE_URL", "http://user-service:8001")
    request_id = str(uuid.uuid4())
    try:
        resp = resilient_get(
            f"{user_svc_url}/users/wardrobe/internal/items/{user_id}",
            headers={"X-Request-ID": request_id},
            timeout=10.0,
        )
        resp.raise_for_status()
        data = resp.json().get("items", [])

        infos = []
        for d in data:
            if d.get("embedding_blob"):
                emb_bytes = base64.b64decode(d["embedding_blob"])
                emb = np.frombuffer(emb_bytes, dtype=np.float32).copy()
            else:
                emb = np.zeros(768, dtype=np.float32)
            infos.append(
                WardrobeItemInfo(
                    id=d["id"],
                    label=d["label"],
                    name=d.get("name", "Item") or d["label"],
                    embedding=emb,
                    image_url=d.get("image_url", ""),
                    display_image_url=d.get("display_image_url") or d.get("thumbnail_url") or d.get("image_url", ""),
                    style_tags=d.get("style_tags", []),
                    dominant_colors=d.get("dominant_colors", []),
                )
            )
        return infos
    except Exception as exc:
        logger.error("Failed to fetch wardrobe for %s request_id=%s: %s", user_id, request_id, exc)
        return []


class ProcessItemRequest(_BaseModel):
    item_id: str
    image_url: str
    remove_bg: bool
    submitted_label: str
    name: str
    user_id: str

@router.post("/internal/process")
def process_wardrobe_item_internal(req: ProcessItemRequest, background_tasks: BackgroundTasks):
    """Internal webhook called by user-service to trigger AI processing."""
    background_tasks.add_task(_do_internal_process, req)
    return {"status": "accepted"}


def _s3_object_key_from_url(image_url: str) -> str:
    if "vibe-wardrobe/" in image_url:
        return image_url.split("vibe-wardrobe/", 1)[-1]
    if "/users/wardrobe/media/" in image_url:
        return image_url.split("/users/wardrobe/media/", 1)[-1]
    return image_url.rsplit("/", 1)[-1]


def _processed_object_key(object_key: str) -> str:
    path = Path(object_key)
    suffix = path.suffix or ".jpg"
    return str(path.with_name(f"{path.stem}_processed{suffix}")).replace("\\", "/")


def _do_internal_process(req: ProcessItemRequest):
    """Downloads from MinIO, processes image, re-uploads, and sends webhook callback."""
    from ai_svc.core.minio_client import download_from_s3, upload_to_s3
    import base64
    from PIL import Image
    import io

    user_svc_url = os.environ.get("USER_SERVICE_URL", "http://user-service:8001")
    callback_url = f"{user_svc_url}/users/wardrobe/items/{req.item_id}/callback"

    # 1. Download image from MinIO/S3 URL
    object_key = _s3_object_key_from_url(req.image_url)
    raw = download_from_s3(object_key)

    if not raw:
        logger.error(f"Failed to download image {req.image_url} from S3")
        _send_callback(callback_url, {"status": "failed", "label": "", "name": "", "dominant_colors": [], "style_tags": [], "embedding_blob": None, "processed_object_key": None})
        return

    try:
        # 2. Process image
        pil_img = Image.open(io.BytesIO(raw)).convert("RGB")
        processed_raw = raw
        color_img = pil_img
        processed_object_key = None
        seg_raw = None

        if req.remove_bg:
            seg_raw = _segment_clothes_via_helper(raw)
            if seg_raw:
                seg_img = Image.open(io.BytesIO(seg_raw)).convert("RGB")
                color_img = seg_img
                bg_color = _pick_background_color(seg_img)
                final_img = _create_display_image(seg_img, bg_color)
                buf = io.BytesIO()
                final_img.save(buf, format="JPEG", quality=85)
                processed_raw = buf.getvalue()
                pil_img = final_img
                processed_object_key = _processed_object_key(object_key)

        # Store AI-ready processed image separately so user-facing cards keep the original upload.
        if processed_object_key:
            uploaded = upload_to_s3(processed_raw, processed_object_key)
            if not uploaded:
                processed_object_key = None

        # 3. Extract features
        dom_colors = _extract_dominant_colors(color_img)
        embedding = _embed_via_helper(processed_raw)

        emb_b64 = None
        if embedding is not None:
            emb_bytes = embedding.tobytes()
            emb_b64 = base64.b64encode(emb_bytes).decode("utf-8")

        # 4. Metadata annotation
        # FashionCLIP decides the category from the photo; the VLM adds naming,
        # style tags, and color/material notes. This avoids trusting filenames or
        # defaulting photo-only uploads to "top".
        submitted_label = (req.submitted_label or "").strip().lower()
        classifier_result = None if submitted_label else _classify_category_via_helper(raw)
        classifier_label = _trusted_category_from_classifier(classifier_result)

        label = submitted_label or classifier_label or "top"
        name = req.name or "Unnamed Item"
        style_tags = []

        label_hint = submitted_label or classifier_label or "unknown"
        vlm_res = _annotate_via_helper(raw, label_hint, name)
        if vlm_res:
            label = vlm_res.get("suggested_label", label)
            name = vlm_res.get("suggested_name", name)
            style_tags = _clean_str_list(vlm_res.get("style_tags", []))

        if classifier_label and not submitted_label:
            if label != classifier_label:
                logger.info(
                    "wardrobe category classifier override: item_id=%s vlm_label=%s classifier_label=%s",
                    req.item_id,
                    label,
                    classifier_label,
                )
            label = classifier_label

        # 5. Send Callback
        helper_produced_any_ai = bool(seg_raw or embedding is not None or classifier_result or vlm_res)
        payload = {
            "status": "completed" if helper_produced_any_ai else "failed",
            "label": label,
            "name": name,
            "dominant_colors": dom_colors,
            "style_tags": style_tags,
            "embedding_blob": emb_b64,
            "processed_object_key": processed_object_key,
        }
        _send_callback(callback_url, payload)

    except Exception:
        logger.exception("AI Processing failed for item %s", req.item_id)
        _send_callback(callback_url, {"status": "failed", "label": "", "name": "", "dominant_colors": [], "style_tags": [], "embedding_blob": None, "processed_object_key": None})


def _send_callback(url: str, payload: dict):
    import httpx
    request_id = str(uuid.uuid4())
    try:
        resp = httpx.post(
            url,
            json=payload,
            headers={"X-Request-ID": request_id},
            timeout=10.0,
        )
        resp.raise_for_status()
    except Exception as e:
        logger.error("Webhook callback to %s failed request_id=%s: %s", url, request_id, e)



@router.get("/suggest")
def suggest_outfits(
    top_k_per_style: int = Query(2),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Return diverse outfit suggestions across random styles.

    - Generates random valid combinations of items.
    - Scores each combo against all styles to find its best fit.
    - Groups by best fit style and returns the top K per style.
    """
    engine = get_wardrobe_engine()

    items = _fetch_user_wardrobe(user_id)
    if not items:
        raise HTTPException(404, "No wardrobe items found. Add items first.")
    item_by_id = {i.id: i for i in items}

    # Already rejected outfits — skip them
    rejected = {
        r.outfit_hash
        for r in db.query(OutfitReaction).filter(
            OutfitReaction.user_id == user_id,
            OutfitReaction.reaction == "rejected",
        ).all()
    }

    t0 = time.perf_counter()
    if not items:
        final_results = []
        styles = engine.get_style_groups()
        for style in styles:
            final_results.extend(
                _fallback_outfit_suggestions(
                    items,
                    top_k=top_k_per_style,
                    rejected=rejected,
                    target_style=style,
                )
            )
        final = _interleave_by_style(final_results, top_k_per_style * max(1, len(styles)))
        return {
            "suggestions": final,
            "total": len(final),
            "wardrobe_items": len(items),
            "embedding_items": 0,
            "backend": "tag_heuristic_fallback",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000),
        }

    try:
        import torch  # noqa: F401
        suggestions_raw = None
    except ImportError:
        suggestions_raw = _proxy_suggest_random(items, top_k_per_style, fixed_item_id=None)

    final_results = []

    if suggestions_raw is None:
        raw_suggestions = engine.suggest_random_outfits(items=items, top_k_per_style=top_k_per_style)
        for sug in raw_suggestions:
            outfit_hash = _outfit_hash([i.id for i in sug.items])
            if outfit_hash in rejected:
                continue
            final_results.append({
                "outfit_hash": outfit_hash,
                "style": getattr(sug, 'best_style', 'unknown'),
                "items": [
                    _wardrobe_item_payload(i)
                    for i in sug.items
                ],
                "template": sug.template,
                "style_match_score": sug.style_match_score,
                "integrity_score": sug.integrity_score,
                "combined_score": sug.combined_score,
            })
    else:
        for sug in suggestions_raw.get("suggestions", []):
            outfit_hash = _outfit_hash(sug["item_ids"])
            if outfit_hash in rejected:
                continue
            enriched = [
                _wardrobe_item_payload(item_by_id[iid])
                for iid in sug["item_ids"] if iid in item_by_id
            ]
            final_results.append({
                "outfit_hash": outfit_hash,
                "style": sug["style"],
                "items": enriched,
                "template": sug["template"],
                "style_match_score": sug["style_match_score"],
                "integrity_score": sug["integrity_score"],
                "combined_score": sug["combined_score"],
            })

    final = _interleave_by_style(final_results, len(final_results))
    if not final:
        final = _fallback_outfit_suggestions(items, top_k=max(top_k_per_style, 1), rejected=rejected)

    return {
        "suggestions": final,
        "total": len(final),
        "wardrobe_items": len(items),
        "embedding_items": len(items),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000),
    }

@router.get("/complete")
def complete_outfit(
    item_id: str = Query(...),
    top_k_per_style: int = Query(2),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Complete an outfit given a starting item."""
    engine = get_wardrobe_engine()

    items = _fetch_user_wardrobe(user_id)
    if not items:
        raise HTTPException(404, "No wardrobe items found.")

    if not any(i.id == item_id for i in items):
        raise HTTPException(404, "Item not found in your wardrobe.")

    item_by_id = {i.id: i for i in items}

    rejected = {
        r.outfit_hash
        for r in db.query(OutfitReaction).filter(
            OutfitReaction.user_id == user_id,
            OutfitReaction.reaction == "rejected",
        ).all()
    }

    t0 = time.perf_counter()
    if not items or not any(i.id == item_id for i in items):
        final = _fallback_outfit_suggestions(
            items,
            top_k=max(top_k_per_style, 1),
            rejected=rejected,
            fixed_item_id=item_id,
        )
        return {
            "suggestions": final,
            "total": len(final),
            "wardrobe_items": len(items),
            "embedding_items": len(items),
            "backend": "tag_heuristic_fallback",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000),
        }

    try:
        import torch  # noqa: F401
        suggestions_raw = None
    except ImportError:
        suggestions_raw = _proxy_suggest_random(items, top_k_per_style, fixed_item_id=item_id)

    final_results = []

    if suggestions_raw is None:
        raw_suggestions = engine.suggest_random_outfits(items=items, top_k_per_style=top_k_per_style, fixed_item_id=item_id)
        for sug in raw_suggestions:
            outfit_hash = _outfit_hash([i.id for i in sug.items])
            if outfit_hash in rejected:
                continue
            final_results.append({
                "outfit_hash": outfit_hash,
                "style": getattr(sug, 'best_style', 'unknown'),
                "items": [
                    _wardrobe_item_payload(i)
                    for i in sug.items
                ],
                "template": sug.template,
                "style_match_score": sug.style_match_score,
                "integrity_score": sug.integrity_score,
                "combined_score": sug.combined_score,
            })
    else:
        for sug in suggestions_raw.get("suggestions", []):
            outfit_hash = _outfit_hash(sug["item_ids"])
            if outfit_hash in rejected:
                continue
            enriched = [
                _wardrobe_item_payload(item_by_id[iid])
                for iid in sug["item_ids"] if iid in item_by_id
            ]
            final_results.append({
                "outfit_hash": outfit_hash,
                "style": sug["style"],
                "items": enriched,
                "template": sug["template"],
                "style_match_score": sug["style_match_score"],
                "integrity_score": sug["integrity_score"],
                "combined_score": sug["combined_score"],
            })

    final = _interleave_by_style(final_results, len(final_results))
    if not final:
        final = _fallback_outfit_suggestions(items, top_k=max(top_k_per_style, 1), rejected=rejected, fixed_item_id=item_id)

    return {
        "suggestions": final,
        "total": len(final),
        "wardrobe_items": len(items),
        "embedding_items": len(items),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000),
    }


@router.get("/suggest/style")
def suggest_outfits_for_style(
    target_style: str = Query(..., description="target style group, e.g. high_end_classy"),
    top_k: int = Query(5, ge=1, le=20),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Return outfits from the user's wardrobe ranked for one requested style."""
    engine = get_wardrobe_engine()
    target_style = target_style.strip().lower()
    allowed_styles = set(engine.get_style_groups())
    if target_style not in allowed_styles:
        raise HTTPException(400, f"Unknown target_style '{target_style}'. Valid: {sorted(allowed_styles)}")

    items = _fetch_user_wardrobe(user_id)
    if not items:
        raise HTTPException(404, "No wardrobe items found. Add items first.")

    item_by_id = {i.id: i for i in items}

    rejected = {
        r.outfit_hash
        for r in db.query(OutfitReaction).filter(
            OutfitReaction.user_id == user_id,
            OutfitReaction.reaction == "rejected",
        ).all()
    }

    t0 = time.perf_counter()
    if not items:
        final_results = _fallback_outfit_suggestions(
            items,
            top_k=top_k,
            rejected=rejected,
            target_style=target_style,
        )
        return {
            "target_style": target_style,
            "suggestions": final_results,
            "total": len(final_results),
            "wardrobe_items": len(items),
            "embedding_items": 0,
            "backend": "tag_heuristic_fallback",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000),
        }

    suggestions_raw = _proxy_suggest_style(items, target_style, top_k)
    final_results = []

    if suggestions_raw is None:
        raw_suggestions = engine.suggest_outfits(items=items, target_group=target_style, top_k=top_k)
        for sug in raw_suggestions:
            outfit_hash = _outfit_hash([i.id for i in sug.items])
            if outfit_hash in rejected:
                continue
            final_results.append({
                "outfit_hash": outfit_hash,
                "style": target_style,
                "items": [
                    _wardrobe_item_payload(i)
                    for i in sug.items
                ],
                "template": sug.template,
                "style_match_score": sug.style_match_score,
                "integrity_score": sug.integrity_score,
                "combined_score": sug.combined_score,
            })
    else:
        for sug in suggestions_raw.get("suggestions", []):
            outfit_hash = _outfit_hash(sug["item_ids"])
            if outfit_hash in rejected:
                continue
            enriched = [
                _wardrobe_item_payload(item_by_id[iid])
                for iid in sug["item_ids"] if iid in item_by_id
            ]
            final_results.append({
                "outfit_hash": outfit_hash,
                "style": target_style,
                "items": enriched,
                "template": sug["template"],
                "style_match_score": sug["style_match_score"],
                "integrity_score": sug["integrity_score"],
                "combined_score": sug["combined_score"],
            })

    if not final_results:
        final_results = _fallback_outfit_suggestions(
            items,
            top_k=top_k,
            rejected=rejected,
            target_style=target_style,
        )

    return {
        "target_style": target_style,
        "suggestions": final_results,
        "total": len(final_results),
        "wardrobe_items": len(items),
        "embedding_items": len(items),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000),
    }


def _outfit_hash(item_ids: list[str]) -> str:
    import hashlib
    key = ",".join(sorted(item_ids))
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def _interleave_by_style(results: list[dict], top_k: int) -> list[dict]:
    """Round-robin interleave by style so the feed shows variety."""
    by_style: dict[str, list[dict]] = {}
    for r in results:
        by_style.setdefault(r["style"], []).append(r)
    styles = list(by_style.keys())
    out = []
    idx = 0
    while len(out) < top_k and any(by_style[s] for s in styles):
        s = styles[idx % len(styles)]
        if by_style[s]:
            out.append(by_style[s].pop(0))
        idx += 1
    return out


@router.post("/react")
def react_outfit(
    outfit_hash: str = Query(...),
    reaction: str = Query(..., pattern="^(saved|rejected)$"),
    item_ids: str = Query(...),   # comma-separated
    style: Optional[str] = Query(None),
    combined_score: Optional[float] = Query(None),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Save or reject an outfit suggestion. Rejected outfits are excluded from future suggests."""
    # Upsert — one reaction per outfit per user
    existing = db.query(OutfitReaction).filter(
        OutfitReaction.user_id == user_id,
        OutfitReaction.outfit_hash == outfit_hash,
    ).first()
    if existing:
        existing.reaction = reaction
    else:
        db.add(OutfitReaction(
            user_id=user_id,
            outfit_hash=outfit_hash,
            item_ids=item_ids,
            reaction=reaction,
            style=style,
            combined_score=combined_score,
        ))
    db.commit()
    return {"ok": True, "reaction": reaction}


@router.get("/saved")
def saved_outfits(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Return outfits the user has saved."""
    rows = (
        db.query(OutfitReaction)
        .filter(OutfitReaction.user_id == user_id, OutfitReaction.reaction == "saved")
        .order_by(OutfitReaction.created_at.desc())
        .all()
    )
    results = []
    user_items_by_id = {item.id: item for item in _fetch_user_wardrobe(user_id)}
    for r in rows:
        item_ids_list = r.item_ids.split(",") if r.item_ids else []
        results.append({
            "outfit_hash": r.outfit_hash,
            "style": r.style,
            "combined_score": r.combined_score,
            "saved_at": r.created_at.isoformat() if r.created_at else None,
            "items": [
                _wardrobe_item_payload(user_items_by_id[iid])
                for iid in item_ids_list if iid in user_items_by_id
            ],
        })
    return {"saved": results, "total": len(results)}


def _proxy_suggest_random(items: list, top_k_per_style: int, fixed_item_id: Optional[str] = None) -> dict | None:
    """Proxy suggest_random to unified ML backend (GPU inference)."""
    import httpx
    # Now defaults to unified ML backend port 8010
    helper = os.environ.get("WARDROBE_HELPER_URL", "http://host.docker.internal:8010")
    request_id = str(uuid.uuid4())
    try:
        payload = {
            "items": [
                {"id": i.id, "label": i.label, "embedding": i.embedding.tolist()}
                for i in items
            ],
            "top_k_per_style": top_k_per_style,
        }
        if fixed_item_id:
            payload["fixed_item_id"] = fixed_item_id
            endpoint = "/wardrobe/complete"
        else:
            endpoint = "/wardrobe/suggest_random"

        resp = httpx.post(
            f"{helper}{endpoint}",
            json=payload,
            headers={"X-Request-ID": request_id},
            timeout=30.0,
        )
        resp.raise_for_status()
        return resp.json()
    except Exception as exc:
        logger.warning("ML backend unavailable for %s, request_id=%s, using local fallback: %s", endpoint, request_id, exc)
        return None


# ── Outfit Transformer (Polyvore-trained recommender) ──────────────────────────
def _proxy_suggest_style(items: list, target_style: str, top_k: int) -> dict | None:
    """Proxy target-style outfit suggestions to the unified ML backend."""
    import httpx

    helper = os.environ.get("WARDROBE_HELPER_URL", "http://host.docker.internal:8010")
    request_id = str(uuid.uuid4())
    try:
        payload = {
            "items": [
                {"id": i.id, "label": i.label, "embedding": i.embedding.tolist()}
                for i in items
            ],
            "target_style": target_style,
            "top_k": top_k,
        }
        resp = httpx.post(
            f"{helper}/wardrobe/suggest",
            json=payload,
            headers={"X-Request-ID": request_id},
            timeout=60.0,
        )
        resp.raise_for_status()
        return resp.json()
    except Exception as exc:
        logger.warning("ML backend unavailable for style suggest: request_id=%s error=%s", request_id, exc)
        return None


def _item_image_b64(user_id: str, item) -> Optional[str]:
    """Read a wardrobe item's image from HTTP media routes or legacy disk paths."""
    import base64
    import httpx
    if not item.image_url:
        return None

    image_url = item.image_url
    if image_url.startswith("/"):
        user_svc_url = os.environ.get("USER_SERVICE_URL", "http://user-service:8001")
        image_url = f"{user_svc_url}{image_url}"

    if image_url.startswith(("http://", "https://")):
        request_id = str(uuid.uuid4())
        try:
            resp = httpx.get(image_url, headers={"X-Request-ID": request_id}, timeout=20.0)
            if resp.status_code == 200:
                return base64.b64encode(resp.content).decode("utf-8")
            logger.warning("Could not read wardrobe image: status=%s request_id=%s url=%s", resp.status_code, request_id, image_url)
        except Exception as exc:
            logger.warning("Could not fetch wardrobe image: request_id=%s url=%s error=%s", request_id, image_url, exc)
        return None

    name = item.image_url.split("/")[-1]
    path = Path("/app/data/wardrobe_uploads") / user_id / name
    if not path.exists():
        path = Path("data/wardrobe_uploads") / user_id / name
    if not path.exists():
        return None
    try:
        return base64.b64encode(path.read_bytes()).decode("utf-8")
    except Exception:
        return None


def _ot_items_payload(user_id: str, items: list) -> list[dict]:
    out = []
    for it in items:
        b64 = _item_image_b64(user_id, it)
        if not b64:
            continue
        out.append({"id": it.id, "category": it.label or "", "image_b64": b64,
                    "description": it.name or it.label or ""})
    return out


def _ot_helper_post(endpoint: str, payload: dict) -> dict:
    from ai_svc.core.http_client import resilient_post

    helper = os.environ.get("WARDROBE_HELPER_URL", "http://host.docker.internal:8010")
    request_id = str(uuid.uuid4())
    try:
        resp = resilient_post(
            f"{helper}{endpoint}",
            json=payload,
            headers={"X-Request-ID": request_id},
            timeout=120.0,
        )
    except Exception as exc:
        raise HTTPException(503, f"Öneri modeli servisine ulaşılamadı: {exc}")
    if resp.status_code != 200:
        logger.warning("ML backend returned %s for %s request_id=%s", resp.status_code, endpoint, request_id)
        raise HTTPException(resp.status_code, f"Öneri modeli hatası: {resp.text[:300]}")
    return resp.json()


@router.get("/recommend")
def recommend_outfits_ot(
    top_k: int = Query(5, ge=1, le=20),
    item_id: Optional[str] = Query(None, description="if set, only outfits that INCLUDE this item"),
    item_ids: Optional[str] = Query(None, description="comma-separated; outfits must include ALL of these"),
    target_style: Optional[str] = Query(None, description="optional style tag to bias ranking"),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Recommend the best whole outfits assembled from the user's OWN wardrobe,
    ranked by the Outfit Transformer's compatibility score. If `item_id` /
    `item_ids` are set, every returned outfit is guaranteed to include them.
    """
    pinned = [s.strip() for s in (item_ids or item_id or "").split(",") if s.strip()]
    items = _fetch_user_wardrobe(user_id)
    user_gender = _fetch_user_gender(user_id)
    result_limit = min(top_k, 3)
    if len(items) < 2:
        raise HTTPException(400, "Öneri için dolabınızda en az 2 ürün olmalı.")
    wardrobe_ids = {i.id for i in items}
    if pinned and not set(pinned) <= wardrobe_ids:
        raise HTTPException(404, "Ürün dolabınızda bulunamadı.")
    t0 = time.perf_counter()
    payload = {"items": _ot_items_payload(user_id, items), "top_k": max(result_limit, 3)}
    if pinned:
        payload["fixed_item_id"] = pinned[0]
        payload["fixed_item_ids"] = pinned
    if len(payload["items"]) < 2:
        fallback = _fallback_outfit_suggestions(items, top_k=result_limit, fixed_item_id=pinned or None, target_style=target_style)
        if fallback:
            return {
                "recommendations": fallback,
                "wardrobe_items": len(items),
                "backend": "tag_heuristic_fallback",
                "model_backend": "tag_heuristic_fallback",
                "warning": "Item images could not be read; using label/style-tag heuristic fallback.",
                "elapsed_ms": round((time.perf_counter() - t0) * 1000),
            }
        raise HTTPException(400, "Ürün görselleri okunamadı.")
    try:
        data = _ot_helper_post("/wardrobe/ot/recommend", payload)
    except HTTPException as exc:
        fallback = _fallback_outfit_suggestions(items, top_k=result_limit, fixed_item_id=pinned or None, target_style=target_style)
        if fallback:
            return {
                "recommendations": fallback,
                "wardrobe_items": len(items),
                "backend": "tag_heuristic_fallback",
                "model_backend": "tag_heuristic_fallback",
                "warning": str(exc.detail),
                "elapsed_ms": round((time.perf_counter() - t0) * 1000),
            }
        raise

    by_id = {i.id: i for i in items}
    model_backend = data.get("backend") or "unknown"
    results = []
    for r in data.get("results", []):
        combo = [by_id[iid] for iid in r.get("item_ids", []) if iid in by_id]
        if pinned and not set(pinned) <= {item.id for item in combo}:
            continue
        if len(combo) < 2:
            continue
        results.append(merge_ranking_v2({
            "items": [
                _wardrobe_item_payload(item)
                for item in combo
            ],
            "backend": "ranking_v2",
            "model_backend": r.get("backend") or model_backend,
        }, combo, ot_score=r.get("score"), target_style=target_style, user_gender=user_gender,
            backend=r.get("backend") or model_backend))
    results.sort(key=lambda item: item["score"], reverse=True)
    results = results[:result_limit]
    if not results and pinned:
        fallback = _fallback_outfit_suggestions(items, top_k=result_limit, fixed_item_id=pinned, target_style=target_style)
        if fallback:
            return {
                "recommendations": fallback,
                "wardrobe_items": len(items),
                "backend": "tag_heuristic_fallback",
                "model_backend": "tag_heuristic_fallback",
                "warning": "Bu parça ile model yeterli kombin döndürmedi; yerel fallback kullanıldı.",
                "elapsed_ms": round((time.perf_counter() - t0) * 1000),
            }
    return {"recommendations": results, "wardrobe_items": len(items),
            "backend": "ranking_v2", "model_backend": model_backend,
            "elapsed_ms": data.get("elapsed_ms")}


def _covered_slots(seed_slots: set[str]) -> set[str]:
    """Slots already covered by the seed outfit (an all-body item covers top+bottom)."""
    covered = set(seed_slots)
    if "all-body" in covered:
        covered |= {"tops", "bottoms"}
    if covered & {"tops", "bottoms"}:
        covered.add("all-body")
    return covered


def _completion_target_slots(seed_slots: set[str]) -> list[str]:
    has_top = "tops" in seed_slots
    has_bottom = "bottoms" in seed_slots
    has_all_body = "all-body" in seed_slots
    slots: list[str] = []

    if not has_all_body:
        if not has_top:
            slots.append("tops")
        if not has_bottom:
            slots.append("bottoms")
        if not has_top and not has_bottom:
            slots.append("all-body")

    for optional_slot in ("shoes", "outerwear", "bags", "accessories"):
        if optional_slot not in seed_slots:
            slots.append(optional_slot)

    covered = _covered_slots(seed_slots)
    return [slot for slot in slots if slot not in covered]


@router.get("/recommend/complete")
def complete_outfit_ot(
    item_id: Optional[str] = Query(None, description="single seed item (legacy)"),
    item_ids: Optional[str] = Query(None, description="comma-separated seed item ids"),
    top_k: int = Query(5, ge=1, le=20),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Given one or more seed items, rank the user's other wardrobe items by how
    well they complement the partial outfit (Outfit Transformer CIR). Candidates
    from classes the seed already covers are excluded — the goal is to find the
    MISSING pieces, not an alternative to a selected one.
    """
    from ai_svc.core.outfit_transformer_engine import normalize_category

    seed_ids = [s.strip() for s in (item_ids or item_id or "").split(",") if s.strip()]
    if not seed_ids:
        raise HTTPException(400, "En az bir ürün seçmelisin.")
    items = _fetch_user_wardrobe(user_id)
    by_id = {i.id: i for i in items}
    missing = [sid for sid in seed_ids if sid not in by_id]
    if missing:
        raise HTTPException(404, "Ürün dolabınızda bulunamadı.")
    seed = [by_id[sid] for sid in seed_ids]
    t0 = time.perf_counter()

    seed_slots = {normalize_category(s.label) for s in seed}
    target_slots = _completion_target_slots(seed_slots)
    if not target_slots:
        raise HTTPException(400, "Seçili parçalar için tamamlayıcı sınıf kalmadı.")

    seed_payload = _ot_items_payload(user_id, seed)
    if not seed_payload:
        raise HTTPException(400, "Ürün görselleri okunamadı.")

    results = []
    complements_by_category: dict[str, list[dict]] = {}
    model_backend = "unknown"
    for slot in target_slots:
        cands = [
            i for i in items
            if i.id not in seed_ids and normalize_category(i.label) == slot
        ]
        cand_payload = _ot_items_payload(user_id, cands)
        if not cand_payload:
            continue
        data = _ot_helper_post("/wardrobe/ot/complete", {
            "seed_items": seed_payload,
            "candidate_items": cand_payload,
            "target_category": slot,
            "top_k": min(top_k, 3),
        })
        model_backend = data.get("backend") or model_backend
        for r in data.get("results", []):
            if r.get("item_id") not in by_id:
                continue
            item = by_id[r["item_id"]]
            combo = [*seed, item]
            entry = merge_ranking_v2({
                "slot": slot,
                "model_backend": r.get("backend") or data.get("backend"),
                "item": _wardrobe_item_payload(item),
            }, combo, ot_score=r.get("score"), target_slot=slot,
                backend=r.get("backend") or data.get("backend") or "unknown")
            results.append(entry)
            complements_by_category.setdefault(slot, []).append(entry)

    for entries in complements_by_category.values():
        entries.sort(key=lambda item: item["score"], reverse=True)
    results.sort(key=lambda item: item["score"], reverse=True)
    if not results:
        raise HTTPException(400, "Seçili parçalar için tamamlayıcı ürün bulunamadı.")

    return {
        "seed_item_id": seed_ids[0],
        "seed_item_ids": seed_ids,
        "seed_categories": sorted(seed_slots),
        "target_categories": target_slots,
        "complements": results,
        "complements_by_category": complements_by_category,
        "backend": "ranking_v2",
        "model_backend": model_backend,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000),
    }

    seed_slots = {normalize_category(s.label) for s in seed}
    covered = _covered_slots(seed_slots)
    cands = [
        i for i in items
        if i.id not in seed_ids and normalize_category(i.label) not in covered
    ]
    if not cands:
        raise HTTPException(400, "Seçili parçaların dışındaki sınıflarda tamamlayıcı ürün yok.")

    payload = {
        "seed_items": _ot_items_payload(user_id, seed),
        "candidate_items": _ot_items_payload(user_id, cands),
        "target_category": "",
        "top_k": top_k,
    }
    if not payload["seed_items"] or not payload["candidate_items"]:
        raise HTTPException(400, "Ürün görselleri okunamadı.")
    data = _ot_helper_post("/wardrobe/ot/complete", payload)

    results = []
    complements_by_category: dict[str, list[dict]] = {}
    for r in data.get("results", []):
        if r.get("item_id") not in by_id:
            continue
        item = by_id[r["item_id"]]
        slot = normalize_category(item.label)
        entry = {
            "score": r.get("score"),
            "slot": slot,
            "model_backend": r.get("backend") or data.get("backend"),
            "item": _wardrobe_item_payload(item),
        }
        results.append(entry)
        complements_by_category.setdefault(slot, []).append(entry)

    return {
        "seed_item_id": seed_ids[0],
        "seed_item_ids": seed_ids,
        "seed_categories": sorted(seed_slots),
        "complements": results,
        "complements_by_category": complements_by_category,
        "backend": "ranking_v2",
        "model_backend": data.get("backend") or "unknown",
        "elapsed_ms": data.get("elapsed_ms"),
    }


def _fetch_user_gender(user_id: str) -> Optional[str]:
    from ai_svc.config import USER_SERVICE_URL
    from ai_svc.core.http_client import resilient_get
    request_id = str(uuid.uuid4())
    try:
        r = resilient_get(
            f"{USER_SERVICE_URL}/internal/users",
            params={"ids": user_id},
            headers={"X-Request-ID": request_id},
            timeout=3.0,
        )
        if r.status_code == 200:
            return (r.json().get(user_id) or {}).get("gender")
    except Exception:
        pass
    return None


@router.get("/recommend/polyvore")
def recommend_from_polyvore(
    item_ids: str = Query(..., description="comma-separated wardrobe item ids to seed the outfit"),
    target_category: str = Query("", description="desired slot for the suggestion (optional)"),
    top_k: int = Query(8, ge=1, le=24),
    top_k_per_category: int = Query(3, ge=1, le=8),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Complete the user's partial outfit using the FULL Polyvore catalog (Outfit
    Transformer CIR), gender-filtered. The seed is one or more of the user's own
    wardrobe items.

    Without `target_category`, retrieval is taxonomy-aware: the catalog is queried
    once per taxonomy slot (tops/bottoms/outerwear/shoes/bags/accessories/all-body),
    skipping the classes the seed items already cover, so every missing class gets
    its own ranked shelf instead of one class dominating the global top-K.
    With `target_category`, only that slot is searched (legacy single-slot mode).
    """
    from ai_svc.core.cache import get_json, make_key, set_json
    from ai_svc.core.outfit_transformer_engine import normalize_category

    seed_ids = [s.strip() for s in item_ids.split(",") if s.strip()]
    if not seed_ids:
        raise HTTPException(400, "En az bir ürün seçmelisin.")

    # The Polyvore catalog index is static, so identical queries are perfect
    # cache hits — shared across replicas when Redis is configured.
    cache_key = make_key(
        "polyvore-rec", user_id=user_id, seeds=sorted(seed_ids),
        target=target_category, top_k=top_k, per_cat=top_k_per_category,
    )
    cached = get_json(cache_key)
    if cached is not None:
        return {**cached, "cached": True}

    wardrobe_items = _fetch_user_wardrobe(user_id)
    by_id = {i.id: i for i in wardrobe_items}
    seeds = [by_id[item_id] for item_id in seed_ids if item_id in by_id]
    if not seeds:
        raise HTTPException(404, "Seçilen ürünler bulunamadı.")

    gender = _fetch_user_gender(user_id) or "female"
    per_slot = not target_category
    payload = {
        "seed_items": _ot_items_payload(user_id, seeds),
        "gender": gender,
        "target_category": target_category,
        "top_k": top_k,
        "per_slot": per_slot,
        "top_k_per_slot": top_k_per_category,
    }
    if not payload["seed_items"]:
        raise HTTPException(400, "Ürün görselleri okunamadı.")
    data = _ot_helper_post("/wardrobe/ot/complete-polyvore", payload)

    seed_categories = sorted({normalize_category(s.label) for s in seeds})
    suggestions = []
    for r in data.get("results", []):
        category = r.get("category") or r.get("slot") or target_category
        ranking_slot = r.get("slot") or target_category or None
        suggestions.append({
            **r,
            **catalog_ranking_v2(r.get("score"), category, ranking_slot),
        })

    if per_slot:
        # Group into one ranked shelf per taxonomy class (seed classes excluded
        # by the engine); keep a flat list too for backwards compatibility.
        by_category: dict[str, list[dict]] = {}
        for s in suggestions:
            slot = s.get("slot") or normalize_category(s.get("category"))
            by_category.setdefault(slot, []).append(s)
        for slot_items in by_category.values():
            slot_items.sort(key=lambda item: item["score"], reverse=True)
        flat = [s for slot_items in by_category.values() for s in slot_items[:top_k_per_category]]
        flat.sort(key=lambda item: item["score"], reverse=True)
        response = {
            "gender": gender,
            "seed_item_ids": seed_ids,
            "seed_categories": seed_categories,
            "suggestions": flat,
            "suggestions_by_category": by_category,
            "backend": "ranking_v2",
            "model_backend": data.get("backend") or "unknown",
            "elapsed_ms": data.get("elapsed_ms"),
        }
        set_json(cache_key, response)
        return response

    suggestions.sort(key=lambda item: item["score"], reverse=True)
    response = {
        "gender": gender,
        "seed_item_ids": seed_ids,
        "seed_categories": seed_categories,
        "suggestions": suggestions[:min(top_k, 3)],
        "backend": "ranking_v2",
        "model_backend": data.get("backend") or "unknown",
        "elapsed_ms": data.get("elapsed_ms"),
    }
    set_json(cache_key, response)
    return response


# ── Create / score / save user-composed outfits ───────────────────────────────
class CatalogItemRef(_BaseModel):
    """A Polyvore catalog piece included in an outfit without importing it."""
    item_id: str
    image_url: Optional[str] = None
    category: Optional[str] = None
    name: Optional[str] = None


class OutfitItemsBody(_BaseModel):
    item_ids: list[str] = []
    catalog_items: list[CatalogItemRef] = []
    name: Optional[str] = None


def _catalog_image_b64(image_url: Optional[str]) -> Optional[str]:
    """Read a served catalog image (/ai/polyvore-images/...) from local data dir."""
    import base64
    if not image_url or "/ai/polyvore-images/" not in image_url:
        return None
    rel = image_url.split("/ai/polyvore-images/", 1)[-1]
    for root in (Path("data/polyvore_swipe"), Path("/app/data/polyvore_swipe")):
        path = root / rel
        if path.exists():
            try:
                return base64.b64encode(path.read_bytes()).decode("utf-8")
            except Exception:
                return None
    return None


def _catalog_ot_payload(catalog_items: list[CatalogItemRef]) -> list[dict]:
    out = []
    for c in catalog_items:
        b64 = _catalog_image_b64(c.image_url)
        if not b64:
            continue
        out.append({"id": f"catalog:{c.item_id}", "category": c.category or "",
                    "image_b64": b64, "description": c.name or c.category or ""})
    return out


def _catalog_item_payload(c: dict) -> dict:
    return {
        "id": f"catalog:{c.get('item_id')}",
        "label": c.get("category") or "catalog",
        "name": c.get("name") or c.get("category") or "Katalog parçası",
        "image_url": c.get("image_url"),
        "display_image_url": c.get("image_url"),
        "model_image_url": c.get("image_url"),
        "source": "catalog",
    }


def _gather_ot_items(user_id: str, item_ids: list[str], db: Session) -> list[dict]:
    all_items = _fetch_user_wardrobe(user_id)
    by_id = {item.id: item for item in all_items}
    rows = [by_id[item_id] for item_id in item_ids if item_id in by_id]
    return _ot_items_payload(user_id, rows)


@router.get("/fill-slot")
def fill_slot(
    slot: str = Query(..., description="target slot: top/pants/shoes/jacket/bag/..."),
    seed: str = Query("", description="comma-separated seed wardrobe item ids"),
    source: str = Query("wardrobe", regex="^(wardrobe|polyvore)$"),
    top_k: int = Query(8, ge=1, le=24),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Suggest the best item to fill a given slot, completing the seed outfit.
    source=wardrobe → from the user's own closet (FITB). source=polyvore → from
    the full catalog (CIR/KNN). Both ranked by the Outfit Transformer.
    """
    result_limit = min(top_k, 3)
    seed_ids = [s.strip() for s in seed.split(",") if s.strip()]
    all_rows = _fetch_user_wardrobe(user_id)
    by_id = {i.id: i for i in all_rows}
    seed_rows = [by_id[item_id] for item_id in seed_ids if item_id in by_id] if seed_ids else []
    seed_payload = _ot_items_payload(user_id, seed_rows)
    if not seed_payload:
        raise HTTPException(400, "Önce kombine en az bir parça ekle.")

    if source == "polyvore":
        gender = _fetch_user_gender(user_id) or "female"
        data = _ot_helper_post("/wardrobe/ot/complete-polyvore", {
            "seed_items": seed_payload, "gender": gender,
            "target_category": slot, "top_k": max(result_limit, 3),
        })
        suggestions = []
        for r in data.get("results", []):
            category = r.get("category") or slot
            suggestions.append({
                **r,
                **catalog_ranking_v2(r.get("score"), category, slot),
            })
        suggestions.sort(key=lambda item: item["score"], reverse=True)
        return {"source": "polyvore", "slot": slot, "suggestions": suggestions[:result_limit],
                "backend": "ranking_v2", "model_backend": data.get("backend") or "unknown"}

    # wardrobe FITB: candidates are filtered by target slot before calling the helper.
    cand_rows = [
        i for i in all_rows
        if i.id not in seed_ids and _label_matches_slot(i.label, slot)
    ]
    cand_payload = _ot_items_payload(user_id, cand_rows)
    if not cand_payload:
        fallback = _fallback_fill_slot_suggestions(seed_rows, cand_rows, slot, result_limit)
        if fallback:
            return {"source": "wardrobe", "slot": slot, "suggestions": fallback,
                    "backend": "tag_heuristic_fallback", "model_backend": "tag_heuristic_fallback"}
        raise HTTPException(400, "Dolabında bu slot için uygun tamamlayıcı parça yok.")
    try:
        data = _ot_helper_post("/wardrobe/ot/complete", {
            "seed_items": seed_payload, "candidate_items": cand_payload,
            "target_category": slot, "top_k": max(result_limit, 3),
        })
    except HTTPException:
        fallback = _fallback_fill_slot_suggestions(seed_rows, cand_rows, slot, result_limit)
        return {"source": "wardrobe", "slot": slot, "suggestions": fallback,
                "backend": "tag_heuristic_fallback", "model_backend": "tag_heuristic_fallback"}
    # Keep only results whose label matches the requested slot, enriched.
    out = []
    for r in data.get("results", []):
        it = by_id.get(r.get("item_id"))
        if it and _label_matches_slot(it.label, slot):
            combo = [*seed_rows, it]
            out.append(merge_ranking_v2({
                "id": it.id,
                "label": it.label,
                "name": it.name,
                "image_url": _display_image_url(it),
                "display_image_url": _display_image_url(it),
                "model_image_url": it.image_url,
                "backend": "ranking_v2",
                "model_backend": r.get("backend") or data.get("backend") or "unknown",
            }, combo, ot_score=r.get("score"), target_slot=slot,
                backend=r.get("backend") or data.get("backend") or "unknown"))
    out.sort(key=lambda item: item["score"], reverse=True)
    if not out:
        fallback = _fallback_fill_slot_suggestions(seed_rows, cand_rows, slot, result_limit)
        if fallback:
            return {"source": "wardrobe", "slot": slot, "suggestions": fallback,
                    "backend": "tag_heuristic_fallback", "model_backend": "tag_heuristic_fallback"}
    return {"source": "wardrobe", "slot": slot, "suggestions": out[:result_limit],
            "backend": "ranking_v2", "model_backend": data.get("backend") or "unknown"}


@router.post("/score")
def score_outfit_endpoint(
    body: OutfitItemsBody,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Compatibility score [0,1] for a user-composed outfit (Outfit Transformer CP).

    Catalog pieces count too — the OT model only needs images, so a mixed
    wardrobe+catalog outfit is scored exactly the same way.
    """
    if len(body.item_ids) + len(body.catalog_items) < 2:
        raise HTTPException(400, "Skor için en az 2 parça gerekli.")
    all_rows = _fetch_user_wardrobe(user_id)
    by_id = {item.id: item for item in all_rows}
    rows = [by_id[item_id] for item_id in body.item_ids if item_id in by_id]
    if len(rows) < len(body.item_ids):
        raise HTTPException(404, "Selected wardrobe items were not found.")
    user_gender = _fetch_user_gender(user_id)
    payload_items = _gather_ot_items(user_id, body.item_ids, db) + _catalog_ot_payload(body.catalog_items)
    if len(payload_items) < 2:
        _, _, _, combined = _fallback_combo_scores(rows)
        return merge_ranking_v2({
            "backend": "tag_heuristic_fallback",
            "model_backend": "tag_heuristic_fallback",
            "warning": "Item images could not be read; using label/style-tag heuristic fallback.",
        }, rows, ot_score=combined, user_gender=user_gender, backend="tag_heuristic_fallback")
    try:
        data = _ot_helper_post("/wardrobe/ot/score", {"items": payload_items})
    except HTTPException as exc:
        _, _, _, combined = _fallback_combo_scores(rows)
        return merge_ranking_v2({
            "backend": "tag_heuristic_fallback",
            "model_backend": "tag_heuristic_fallback",
            "warning": str(exc.detail),
        }, rows, ot_score=combined, user_gender=user_gender, backend="tag_heuristic_fallback")
    return merge_ranking_v2({
        "elapsed_ms": data.get("elapsed_ms"),
        "backend": "ranking_v2",
        "model_backend": data.get("backend") or "unknown",
    }, rows, ot_score=data.get("score"), user_gender=user_gender,
        backend=data.get("backend") or "unknown")


@router.post("/outfits", status_code=201)
def save_outfit(
    body: OutfitItemsBody,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Save a user-composed outfit (wardrobe and/or catalog pieces) with its score."""
    if len(body.item_ids) + len(body.catalog_items) < 2:
        raise HTTPException(400, "Kombin için en az 2 parça gerekli.")
    score = None
    try:
        all_rows = _fetch_user_wardrobe(user_id)
        by_id = {item.id: item for item in all_rows}
        rows = [by_id[item_id] for item_id in body.item_ids if item_id in by_id]
        payload_items = _gather_ot_items(user_id, body.item_ids, db) + _catalog_ot_payload(body.catalog_items)
        if len(payload_items) >= 2:
            raw_score = _ot_helper_post("/wardrobe/ot/score", {"items": payload_items}).get("score")
            if rows:
                score = ranking_v2_breakdown(
                    rows,
                    ot_score=raw_score,
                    user_gender=_fetch_user_gender(user_id),
                )["score"]
            else:
                score = raw_score
    except Exception:
        pass  # save even if scoring fails
    outfit = SavedOutfit(
        user_id=user_id, name=body.name, item_ids=json.dumps(body.item_ids),
        catalog_items=json.dumps([c.model_dump() for c in body.catalog_items]) if body.catalog_items else None,
        score=score,
    )
    db.add(outfit)
    db.commit()
    db.refresh(outfit)
    return {"id": outfit.id, "score": outfit.score, "name": outfit.name,
            "item_ids": body.item_ids,
            "catalog_items": [c.model_dump() for c in body.catalog_items]}


@router.get("/outfits")
def list_saved_outfits(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """List the user's saved outfits with item thumbnails."""
    outfits = db.query(SavedOutfit).filter(SavedOutfit.user_id == user_id) \
        .order_by(SavedOutfit.created_at.desc()).all()
    all_items = {i.id: i for i in _fetch_user_wardrobe(user_id)}
    results = []
    for o in outfits:
        ids = json.loads(o.item_ids) if o.item_ids else []
        catalog = json.loads(o.catalog_items) if o.catalog_items else []
        items = [
            {**_wardrobe_item_payload(all_items[iid]), "source": "wardrobe"}
            for iid in ids if iid in all_items
        ] + [_catalog_item_payload(c) for c in catalog]
        results.append({
            "id": o.id, "name": o.name, "score": o.score,
            "created_at": o.created_at.isoformat() if o.created_at else None,
            "items": items,
        })
    return {"outfits": results, "total": len(results)}


@router.delete("/outfits/{outfit_id}", status_code=204)
def delete_saved_outfit(
    outfit_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    o = db.query(SavedOutfit).filter(SavedOutfit.id == outfit_id, SavedOutfit.user_id == user_id).first()
    if not o:
        raise HTTPException(404, "Kombin bulunamadı.")
    db.delete(o)
    db.commit()


@router.get("/styles")
def list_styles():
    """Return available style groups for outfit suggestions."""
    engine = get_wardrobe_engine()
    styles = engine.get_style_groups()
    return {"styles": styles, "count": len(styles)}


# ── Dev / Seed endpoint ────────────────────────────────────────────────────────

from pydantic import BaseModel  # noqa: E402 — intentional late import


class WardrobeSeedItem(BaseModel):
    label: str
    name: str
    image_b64: str          # base64-encoded JPEG display image
    embedding_b64: str      # base64-encoded float32 embedding bytes (hex)
    dominant_colors: list[str] = []
    style_tags: list[str] = []
    pixel_ratio: float = 0.0
    source: str = "segmented"


class WardrobeSeedRequest(BaseModel):
    items: list[WardrobeSeedItem]
    clear_existing: bool = True


@router.get("/items", tags=["dev"])
def list_ai_wardrobe_items(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """List AI-service wardrobe rows.

    The mobile app reads canonical wardrobe rows from user-service, but this
    dev/test endpoint pairs with /items/seed and is used by try-on tests.
    """
    rows = (
        db.query(WardrobeItem)
        .filter(WardrobeItem.user_id == user_id)
        .order_by(WardrobeItem.created_at.desc())
        .all()
    )
    return {
        "items": [
            {
                "id": item.id,
                "label": item.label,
                "name": item.name,
                "image_url": item.image_url,
                "thumbnail_url": item.thumbnail_url,
                "dominant_colors": json.loads(item.dominant_colors or "[]"),
                "style_tags": json.loads(item.style_tags or "[]"),
                "source": item.source,
            }
            for item in rows
        ],
        "count": len(rows),
    }


@router.post("/items/seed", tags=["dev"])
def seed_wardrobe_items(
    body: WardrobeSeedRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Bulk insert pre-computed wardrobe items (dev/seed use only).

    Accepts pre-computed embeddings as hex strings — no FashionSigLIP needed.
    Images are provided as base64 JPEG. Useful for seeding demo data.
    """
    import base64

    if body.clear_existing:
        db.query(WardrobeItem).filter(WardrobeItem.user_id == user_id).delete()
        db.commit()

    upload_root = Path("/app/data/wardrobe_uploads") / user_id
    upload_root.mkdir(parents=True, exist_ok=True)

    inserted = 0
    for seed_item in body.items:
        if seed_item.label not in VALID_LABELS:
            continue

        item_id = str(uuid.uuid4())
        # Decode and save display image
        try:
            img_bytes = base64.b64decode(seed_item.image_b64)
            img_path = upload_root / f"{item_id}.jpg"
            thumb_path = upload_root / f"{item_id}_thumb.jpg"
            img_path.write_bytes(img_bytes)
            # Generate thumbnail
            pil = Image.open(io.BytesIO(img_bytes)).convert("RGB")
            thumb = pil.copy()
            thumb.thumbnail((256, 256), Image.Resampling.LANCZOS)
            thumb_buf = io.BytesIO()
            thumb.save(thumb_buf, "JPEG", quality=85)
            thumb_path.write_bytes(thumb_buf.getvalue())
        except Exception as exc:
            logger.warning("Could not process image for seed item %s: %s", seed_item.name, exc)
            continue

        # Decode embedding
        try:
            emb_bytes = bytes.fromhex(seed_item.embedding_b64)
        except Exception:
            emb_bytes = None

        item = WardrobeItem(
            id=item_id,
            user_id=user_id,
            label=seed_item.label,
            name=seed_item.name,
            image_url=f"/ai/wardrobe-uploads/{user_id}/{item_id}.jpg",
            thumbnail_url=f"/ai/wardrobe-uploads/{user_id}/{item_id}_thumb.jpg",
            embedding_blob=emb_bytes,
            embedding_dim=768 if emb_bytes else None,
            dominant_colors=json.dumps(seed_item.dominant_colors),
            style_tags=json.dumps(seed_item.style_tags),
            pixel_ratio=seed_item.pixel_ratio,
            source=seed_item.source,
        )
        db.add(item)
        inserted += 1

    db.commit()
    return {"inserted": inserted, "user_id": user_id}


@router.post("/try-on")
async def try_on_item(
    garment_id: Optional[str] = Form(None),
    garment_image: Optional[UploadFile] = File(None),
    person_image: UploadFile = File(...),
    category: str = Form("tops"),
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
):
    import base64
    import httpx
    from datetime import datetime, timezone

    # 1. Enforce daily try-on limit (unless the user has unlimited access).
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    usage = (
        db.query(TryOnUsage)
        .filter(TryOnUsage.user_id == user_id, TryOnUsage.usage_date == today_str)
        .first()
    )
    unlimited = user_id in UNLIMITED_VTO_USER_IDS
    if not unlimited and usage and usage.count >= 3:
        raise HTTPException(
            status_code=429,
            detail="Günlük sanal deneme sınırına ulaştınız (Günde en fazla 3 defa). / Daily limit reached (max 3 tries per day).",
        )

    # Validate category input
    category = category.strip().lower()
    if category not in ["tops", "bottoms", "one-pieces"]:
        raise HTTPException(status_code=400, detail="Geçersiz kategori. Geçerli kategoriler: tops, bottoms, one-pieces")

    # Read garment bytes
    garment_bytes = None
    if garment_image is not None:
        try:
            garment_bytes = await garment_image.read()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Yüklenen kıyafet resmi okunamadı: {exc}")
    elif garment_id is not None:
        item = (
            db.query(WardrobeItem)
            .filter(WardrobeItem.id == garment_id, WardrobeItem.user_id == user_id)
            .first()
        )
        if not item:
            raise HTTPException(status_code=404, detail="Seçilen kıyafet dolabınızda bulunamadı.")

        # Read garment image bytes from local disk
        img_name = item.image_url.split("/")[-1]
        local_path = Path("/app/data/wardrobe_uploads") / user_id / img_name
        if not local_path.exists():
            raise HTTPException(status_code=404, detail="Kıyafet resmi sunucuda bulunamadı.")

        try:
            garment_bytes = local_path.read_bytes()
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Kıyafet resmi okunamadı: {exc}")
    else:
        raise HTTPException(status_code=400, detail="garment_id veya garment_image parametrelerinden en az biri gönderilmelidir.")

    garment_b64 = base64.b64encode(garment_bytes).decode("utf-8")

    # Read person image bytes
    try:
        person_bytes = await person_image.read()
        person_b64 = base64.b64encode(person_bytes).decode("utf-8")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Kendi fotoğrafınız okunamadı: {exc}")

    # Call ML helper
    helper_url = os.environ.get("WARDROBE_HELPER_URL", "http://host.docker.internal:8010")
    tryon_url = f"{helper_url}/ai/try-on"

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                tryon_url,
                json={
                    "person_image_b64": person_b64,
                    "garment_image_b64": garment_b64,
                    "category": category,
                },
            )
            if resp.status_code != 200:
                raise HTTPException(
                    status_code=resp.status_code,
                    detail=f"ML backend try-on failed: {resp.text}",
                )
            result = resp.json()
    except HTTPException:
        raise
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        # The GPU model helper (ml_backend.py on :8010) isn't reachable.
        logger.error("Try-on helper unreachable: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="Sanal deneme modeli şu anda çalışmıyor. Lütfen birazdan tekrar deneyin.",
        )
    except Exception as exc:
        logger.error("Try-on service exception: %s", exc)
        raise HTTPException(
            status_code=502,
            detail=f"Sanal deneme servisinde hata: {exc}",
        )

    # 3. Update usage limit (skip counting for unlimited users).
    if not unlimited:
        if not usage:
            usage = TryOnUsage(user_id=user_id, usage_date=today_str, count=1)
            db.add(usage)
        else:
            usage.count += 1
        db.commit()
        tries_left = max(0, 3 - usage.count)
    else:
        tries_left = 9999  # unlimited

    return {
        "image_b64": result.get("image_b64"),
        "tries_left": tries_left,
    }


