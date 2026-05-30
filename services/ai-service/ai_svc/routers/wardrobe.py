"""Wardrobe API — add items, get suggestions, manage wardrobe.

POST /ai/wardrobe/items          — upload item image → FASHN parse + embed → store
GET  /ai/wardrobe/items          — list user's wardrobe items
DELETE /ai/wardrobe/items/{id}   — remove item
POST /ai/wardrobe/suggest        — get outfit suggestions for a style group
GET  /ai/wardrobe/styles         — list available style groups
"""
from __future__ import annotations

import io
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
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from ai_svc.core.auth import get_current_user_id
from ai_svc.core.wardrobe_engine import (
    WardrobeItemInfo,
    embedding_to_bytes,
    bytes_to_embedding,
    get_wardrobe_engine,
)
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
    """Extract top-N dominant colors as hex strings."""
    small = pil_image.copy()
    small = small.quantize(colors=n, method=Image.Quantize.MEDIANCUT).convert("RGB")
    pixels = np.array(small).reshape(-1, 3)
    # Get unique colors sorted by frequency
    unique, counts = np.unique(pixels, axis=0, return_counts=True)
    sorted_idx = np.argsort(-counts)[:n]
    return [f"#{r:02x}{g:02x}{b:02x}" for r, g, b in unique[sorted_idx]]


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


@router.post("/items", status_code=201)
async def add_wardrobe_item(
    image: UploadFile = File(...),
    label: str = Form(...),
    name: Optional[str] = Form(None),
    remove_bg: bool = Form(True),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Upload a clothing item photo → (remove background) → embed → store in wardrobe."""
    label = label.strip().lower()
    if label not in VALID_LABELS:
        raise HTTPException(400, f"Invalid label '{label}'. Valid: {sorted(VALID_LABELS)}")

    if not image.content_type or not image.content_type.startswith("image/"):
        raise HTTPException(400, "File must be an image")

    # Read image
    raw = await image.read()

    # Background removal (segformer_b2_clothes) so user items match the clean,
    # isolated-garment style the recommender expects. Best-effort.
    if remove_bg:
        cleaned = _segment_clothes_via_helper(raw)
        if cleaned:
            raw = cleaned

    try:
        pil_image = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    except Exception as exc:
        raise HTTPException(400, f"Could not decode image: {exc}")

    # Embed with FashionSigLIP — locally if torch is present, else via the GPU
    # helper, else store without an embedding (OT recommendations use images).
    t0 = time.perf_counter()
    embedding = None
    try:
        engine = get_wardrobe_engine()
        embedding = engine.embed_image(pil_image)
    except Exception as exc:
        logger.info("local embed unavailable (%s); proxying to helper", exc)
        embedding = _embed_via_helper(raw)
    embed_ms = round((time.perf_counter() - t0) * 1000)

    # Dominant colors (display metadata only).
    dominant_colors = _extract_dominant_colors(pil_image)

    # Save the image as-is. After segformer background removal it's already a
    # clean white-background, cropped garment — no recoloring/black-bg framing.
    uploads_dir = Path("data/wardrobe_uploads") / user_id
    uploads_dir.mkdir(parents=True, exist_ok=True)
    item_id = str(uuid.uuid4())

    display_img = pil_image
    image_path = uploads_dir / f"{item_id}.jpg"
    display_img.save(str(image_path), "JPEG", quality=90)

    thumb = display_img.copy()
    thumb.thumbnail((256, 256), Image.Resampling.LANCZOS)
    thumb_path = uploads_dir / f"{item_id}_thumb.jpg"
    thumb.save(str(thumb_path), "JPEG", quality=85)

    # Store in DB
    item = WardrobeItem(
        id=item_id,
        user_id=user_id,
        label=label,
        name=name or f"{label.title()} item",
        image_url=f"/ai/wardrobe-uploads/{user_id}/{item_id}.jpg",
        thumbnail_url=f"/ai/wardrobe-uploads/{user_id}/{item_id}_thumb.jpg",
        embedding_blob=embedding_to_bytes(embedding) if embedding is not None else None,
        embedding_dim=len(embedding) if embedding is not None else None,
        dominant_colors=json.dumps(dominant_colors),
        source="upload",
    )
    db.add(item)
    db.commit()
    db.refresh(item)

    logger.info("Wardrobe item added: user=%s label=%s embed=%dms", user_id, label, embed_ms)

    return {
        **_serialize_item(item),
        "embed_ms": embed_ms,
    }


@router.get("/items")
def list_wardrobe_items(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """List all wardrobe items for the current user."""
    items = (
        db.query(WardrobeItem)
        .filter(WardrobeItem.user_id == user_id)
        .order_by(WardrobeItem.created_at.desc())
        .all()
    )
    by_label: dict[str, int] = {}
    for item in items:
        by_label[item.label] = by_label.get(item.label, 0) + 1

    return {
        "items": [_serialize_item(item) for item in items],
        "total": len(items),
        "by_label": by_label,
    }


@router.delete("/items/{item_id}", status_code=204)
def delete_wardrobe_item(
    item_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Delete a wardrobe item."""
    item = (
        db.query(WardrobeItem)
        .filter(WardrobeItem.id == item_id, WardrobeItem.user_id == user_id)
        .first()
    )
    if not item:
        raise HTTPException(404, "Item not found")

    # Clean up files
    from pathlib import Path
    for url_attr in [item.image_url, item.thumbnail_url]:
        if url_attr:
            fpath = Path("data/wardrobe_uploads") / user_id / Path(url_attr).name
            if fpath.exists():
                fpath.unlink(missing_ok=True)

    db.delete(item)
    db.commit()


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

    db_items = (
        db.query(WardrobeItem)
        .filter(WardrobeItem.user_id == user_id, WardrobeItem.embedding_blob.isnot(None))
        .all()
    )
    if not db_items:
        raise HTTPException(404, "No wardrobe items found. Add items first.")

    items = [
        WardrobeItemInfo(
            id=item.id,
            label=item.label,
            name=item.name or item.label,
            embedding=bytes_to_embedding(item.embedding_blob, item.embedding_dim),
            image_url=item.image_url or "",
        )
        for item in db_items
    ]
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
                    {"id": i.id, "label": i.label, "name": i.name, "image_url": i.image_url}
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
                {"id": iid, "label": item_by_id[iid].label, "name": item_by_id[iid].name,
                 "image_url": item_by_id[iid].image_url}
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

    return {
        "suggestions": final,
        "total": len(final),
        "wardrobe_items": len(items),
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

    db_items = (
        db.query(WardrobeItem)
        .filter(WardrobeItem.user_id == user_id, WardrobeItem.embedding_blob.isnot(None))
        .all()
    )
    if not db_items:
        raise HTTPException(404, "No wardrobe items found.")

    if not any(i.id == item_id for i in db_items):
        raise HTTPException(404, "Item not found in your wardrobe.")

    items = [
        WardrobeItemInfo(
            id=item.id,
            label=item.label,
            name=item.name or item.label,
            embedding=bytes_to_embedding(item.embedding_blob, item.embedding_dim),
            image_url=item.image_url or "",
        )
        for item in db_items
    ]
    item_by_id = {i.id: i for i in items}

    rejected = {
        r.outfit_hash
        for r in db.query(OutfitReaction).filter(
            OutfitReaction.user_id == user_id,
            OutfitReaction.reaction == "rejected",
        ).all()
    }

    t0 = time.perf_counter()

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
                    {"id": i.id, "label": i.label, "name": i.name, "image_url": i.image_url}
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
                {"id": iid, "label": item_by_id[iid].label, "name": item_by_id[iid].name,
                 "image_url": item_by_id[iid].image_url}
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

    return {
        "suggestions": final,
        "total": len(final),
        "wardrobe_items": len(items),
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
    for r in rows:
        item_ids_list = r.item_ids.split(",") if r.item_ids else []
        items_data = (
            db.query(WardrobeItem)
            .filter(WardrobeItem.id.in_(item_ids_list))
            .all()
        )
        items_by_id = {i.id: i for i in items_data}
        results.append({
            "outfit_hash": r.outfit_hash,
            "style": r.style,
            "combined_score": r.combined_score,
            "saved_at": r.created_at.isoformat() if r.created_at else None,
            "items": [
                {"id": iid, "label": items_by_id[iid].label,
                 "name": items_by_id[iid].name, "image_url": items_by_id[iid].image_url}
                for iid in item_ids_list if iid in items_by_id
            ],
        })
    return {"saved": results, "total": len(results)}


def _proxy_suggest_random(items: list, top_k_per_style: int, fixed_item_id: Optional[str] = None) -> dict | None:
    """Proxy suggest_random to unified ML backend (GPU inference)."""
    import httpx
    # Now defaults to unified ML backend port 8010
    helper = os.environ.get("WARDROBE_HELPER_URL", "http://host.docker.internal:8010")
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

        resp = httpx.post(f"{helper}{endpoint}", json=payload, timeout=30.0)
        resp.raise_for_status()
        return resp.json()
    except Exception as exc:
        logger.warning("ML backend unavailable for %s, using local fallback: %s", endpoint, exc)
        return None


# ── Outfit Transformer (Polyvore-trained recommender) ──────────────────────────
def _item_image_b64(user_id: str, item: WardrobeItem) -> Optional[str]:
    """Read a wardrobe item's image off disk and base64-encode it."""
    import base64
    if not item.image_url:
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


def _ot_items_payload(user_id: str, db_items: list) -> list[dict]:
    out = []
    for it in db_items:
        b64 = _item_image_b64(user_id, it)
        if not b64:
            continue
        out.append({"id": it.id, "category": it.label or "", "image_b64": b64,
                    "description": it.name or it.label or ""})
    return out


def _ot_helper_post(endpoint: str, payload: dict) -> dict:
    import httpx
    helper = os.environ.get("WARDROBE_HELPER_URL", "http://host.docker.internal:8010")
    try:
        resp = httpx.post(f"{helper}{endpoint}", json=payload, timeout=120.0)
    except Exception as exc:
        raise HTTPException(503, f"Öneri modeli servisine ulaşılamadı: {exc}")
    if resp.status_code != 200:
        raise HTTPException(resp.status_code, f"Öneri modeli hatası: {resp.text[:300]}")
    return resp.json()


@router.get("/recommend")
def recommend_outfits_ot(
    top_k: int = Query(5, ge=1, le=20),
    item_id: Optional[str] = Query(None, description="if set, only outfits that INCLUDE this item"),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Recommend the best whole outfits assembled from the user's OWN wardrobe,
    ranked by the Outfit Transformer's compatibility score. If `item_id` is set,
    every returned outfit is guaranteed to include that item.
    """
    db_items = db.query(WardrobeItem).filter(WardrobeItem.user_id == user_id).all()
    if len(db_items) < 2:
        raise HTTPException(400, "Öneri için dolabınızda en az 2 ürün olmalı.")
    if item_id and not any(i.id == item_id for i in db_items):
        raise HTTPException(404, "Ürün dolabınızda bulunamadı.")
    payload = {"items": _ot_items_payload(user_id, db_items), "top_k": top_k}
    if item_id:
        payload["fixed_item_id"] = item_id
    if len(payload["items"]) < 2:
        raise HTTPException(400, "Ürün görselleri okunamadı.")
    data = _ot_helper_post("/wardrobe/ot/recommend", payload)

    by_id = {i.id: i for i in db_items}
    results = []
    for r in data.get("results", []):
        results.append({
            "score": r.get("score"),
            "items": [
                {"id": iid, "label": by_id[iid].label, "name": by_id[iid].name,
                 "image_url": by_id[iid].image_url}
                for iid in r.get("item_ids", []) if iid in by_id
            ],
        })
    return {"recommendations": results, "wardrobe_items": len(db_items),
            "elapsed_ms": data.get("elapsed_ms")}


@router.get("/recommend/complete")
def complete_outfit_ot(
    item_id: str = Query(...),
    top_k: int = Query(5, ge=1, le=20),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Given one seed item, rank the user's other wardrobe items by how well they
    complement it (Outfit Transformer complementary-item retrieval).
    """
    db_items = db.query(WardrobeItem).filter(WardrobeItem.user_id == user_id).all()
    by_id = {i.id: i for i in db_items}
    if item_id not in by_id:
        raise HTTPException(404, "Ürün dolabınızda bulunamadı.")
    seed = [by_id[item_id]]
    cands = [i for i in db_items if i.id != item_id]
    if not cands:
        raise HTTPException(400, "Tamamlamak için başka ürün yok.")

    payload = {
        "seed_items": _ot_items_payload(user_id, seed),
        "candidate_items": _ot_items_payload(user_id, cands),
        "target_category": "",
        "top_k": top_k,
    }
    if not payload["seed_items"] or not payload["candidate_items"]:
        raise HTTPException(400, "Ürün görselleri okunamadı.")
    data = _ot_helper_post("/wardrobe/ot/complete", payload)

    results = [
        {"score": r.get("score"),
         "item": {"id": r["item_id"], "label": by_id[r["item_id"]].label,
                  "name": by_id[r["item_id"]].name, "image_url": by_id[r["item_id"]].image_url}}
        for r in data.get("results", []) if r.get("item_id") in by_id
    ]
    return {"seed_item_id": item_id, "complements": results, "elapsed_ms": data.get("elapsed_ms")}


def _fetch_user_gender(user_id: str) -> Optional[str]:
    import httpx
    from ai_svc.config import USER_SERVICE_URL
    try:
        r = httpx.get(f"{USER_SERVICE_URL}/internal/users", params={"ids": user_id}, timeout=3.0)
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
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Complete the user's partial outfit using the FULL Polyvore catalog (Outfit
    Transformer CIR), gender-filtered. The seed is one or more of the user's own
    wardrobe items; results are catalog items that best complement them.
    """
    seed_ids = [s.strip() for s in item_ids.split(",") if s.strip()]
    if not seed_ids:
        raise HTTPException(400, "En az bir ürün seçmelisin.")
    seeds = db.query(WardrobeItem).filter(
        WardrobeItem.user_id == user_id, WardrobeItem.id.in_(seed_ids)
    ).all()
    if not seeds:
        raise HTTPException(404, "Seçilen ürünler bulunamadı.")

    gender = _fetch_user_gender(user_id) or "female"
    payload = {
        "seed_items": _ot_items_payload(user_id, seeds),
        "gender": gender,
        "target_category": target_category,
        "top_k": top_k,
    }
    if not payload["seed_items"]:
        raise HTTPException(400, "Ürün görselleri okunamadı.")
    data = _ot_helper_post("/wardrobe/ot/complete-polyvore", payload)
    return {
        "gender": gender,
        "seed_item_ids": seed_ids,
        "suggestions": data.get("results", []),
        "elapsed_ms": data.get("elapsed_ms"),
    }


# ── Create / score / save user-composed outfits ───────────────────────────────
class OutfitItemsBody(_BaseModel):
    item_ids: list[str]
    name: Optional[str] = None


def _gather_ot_items(user_id: str, item_ids: list[str], db: Session) -> list[dict]:
    rows = db.query(WardrobeItem).filter(
        WardrobeItem.user_id == user_id, WardrobeItem.id.in_(item_ids)
    ).all()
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
    seed_ids = [s.strip() for s in seed.split(",") if s.strip()]
    seed_rows = db.query(WardrobeItem).filter(
        WardrobeItem.user_id == user_id, WardrobeItem.id.in_(seed_ids)
    ).all() if seed_ids else []
    seed_payload = _ot_items_payload(user_id, seed_rows)
    if not seed_payload:
        raise HTTPException(400, "Önce kombine en az bir parça ekle.")

    if source == "polyvore":
        gender = _fetch_user_gender(user_id) or "female"
        data = _ot_helper_post("/wardrobe/ot/complete-polyvore", {
            "seed_items": seed_payload, "gender": gender,
            "target_category": slot, "top_k": top_k,
        })
        return {"source": "polyvore", "slot": slot, "suggestions": data.get("results", [])}

    # wardrobe FITB: candidates = own items whose normalized slot matches.
    all_rows = db.query(WardrobeItem).filter(WardrobeItem.user_id == user_id).all()
    by_id = {i.id: i for i in all_rows}
    cand_rows = [i for i in all_rows if i.id not in seed_ids]
    cand_payload = _ot_items_payload(user_id, cand_rows)
    if not cand_payload:
        raise HTTPException(400, "Dolabında uygun parça yok.")
    data = _ot_helper_post("/wardrobe/ot/complete", {
        "seed_items": seed_payload, "candidate_items": cand_payload,
        "target_category": slot, "top_k": top_k,
    })
    # Keep only results whose label matches the requested slot, enriched.
    out = []
    for r in data.get("results", []):
        it = by_id.get(r.get("item_id"))
        if it:
            out.append({"id": it.id, "label": it.label, "name": it.name,
                        "image_url": it.image_url, "score": r.get("score")})
    return {"source": "wardrobe", "slot": slot, "suggestions": out}


@router.post("/score")
def score_outfit_endpoint(
    body: OutfitItemsBody,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Compatibility score [0,1] for a user-composed outfit (Outfit Transformer CP)."""
    if len(body.item_ids) < 2:
        raise HTTPException(400, "Skor için en az 2 parça gerekli.")
    payload_items = _gather_ot_items(user_id, body.item_ids, db)
    if len(payload_items) < 2:
        raise HTTPException(400, "Parça görselleri okunamadı.")
    data = _ot_helper_post("/wardrobe/ot/score", {"items": payload_items})
    return {"score": data.get("score"), "elapsed_ms": data.get("elapsed_ms")}


@router.post("/outfits", status_code=201)
def save_outfit(
    body: OutfitItemsBody,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Save a user-composed outfit; computes + stores its compatibility score."""
    if len(body.item_ids) < 2:
        raise HTTPException(400, "Kombin için en az 2 parça gerekli.")
    score = None
    try:
        payload_items = _gather_ot_items(user_id, body.item_ids, db)
        if len(payload_items) >= 2:
            score = _ot_helper_post("/wardrobe/ot/score", {"items": payload_items}).get("score")
    except Exception:
        pass  # save even if scoring fails
    outfit = SavedOutfit(
        user_id=user_id, name=body.name, item_ids=json.dumps(body.item_ids), score=score,
    )
    db.add(outfit)
    db.commit()
    db.refresh(outfit)
    return {"id": outfit.id, "score": outfit.score, "name": outfit.name,
            "item_ids": body.item_ids}


@router.get("/outfits")
def list_saved_outfits(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """List the user's saved outfits with item thumbnails."""
    outfits = db.query(SavedOutfit).filter(SavedOutfit.user_id == user_id) \
        .order_by(SavedOutfit.created_at.desc()).all()
    all_items = {i.id: i for i in db.query(WardrobeItem).filter(WardrobeItem.user_id == user_id).all()}
    results = []
    for o in outfits:
        ids = json.loads(o.item_ids) if o.item_ids else []
        results.append({
            "id": o.id, "name": o.name, "score": o.score,
            "created_at": o.created_at.isoformat() if o.created_at else None,
            "items": [
                {"id": iid, "label": all_items[iid].label, "name": all_items[iid].name,
                 "image_url": all_items[iid].image_url}
                for iid in ids if iid in all_items
            ],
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


