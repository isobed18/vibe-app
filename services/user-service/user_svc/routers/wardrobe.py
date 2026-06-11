from typing import Optional
import uuid
import logging
import json
import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Response, UploadFile
from sqlalchemy.orm import Session

from user_svc.core.auth import get_current_user
from user_svc.database import get_db
from user_svc.models.wardrobe import WardrobeItem
from user_svc.core.minio_client import upload_to_s3
from pydantic import BaseModel
import os

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/users/wardrobe", tags=["wardrobe"])

VALID_LABELS = {
    "top", "pants", "skirt", "dress", "coat", "jacket", "belt", "bag",
    "hat", "glasses", "scarf", "feet", "shorts", "jewelry",
}

def get_current_user_id(current_user=Depends(get_current_user)) -> str:
    return current_user.id

class AIResultPayload(BaseModel):
    label: str
    name: str
    dominant_colors: list[str]
    style_tags: list[str]
    embedding_blob: Optional[str] = None  # Base64 string for the embedding
    status: str
    processed_object_key: Optional[str] = None


class UpdateWardrobeItemPayload(BaseModel):
    name: Optional[str] = None
    label: Optional[str] = None

def _trigger_ai_processing(item_id: str, s3_url: str, remove_bg: bool, submitted_label: str, name: str, user_id: str):
    """Background task to trigger ai-service processing."""
    ai_service_url = os.getenv("AI_SERVICE_URL", "http://ai-service:8004")
    request_id = str(uuid.uuid4())
    try:
        resp = httpx.post(
            f"{ai_service_url}/ai/wardrobe/internal/process",
            json={
                "item_id": item_id,
                "image_url": s3_url,
                "remove_bg": remove_bg,
                "submitted_label": submitted_label,
                "name": name,
                "user_id": user_id,
            },
            headers={"X-Request-ID": request_id},
            timeout=10.0,
        )
        resp.raise_for_status()
    except Exception as e:
        logger.error("Failed to trigger AI processing for %s request_id=%s: %s", item_id, request_id, e)
        # If the trigger failed entirely, mark as failed immediately
        from user_svc.database import SessionLocal
        db = SessionLocal()
        try:
            item = db.query(WardrobeItem).filter(WardrobeItem.id == item_id).first()
            if item:
                item.ai_status = "failed"
                db.commit()
        finally:
            db.close()

def _media_url_for_key(object_key: Optional[str]) -> Optional[str]:
    if object_key:
        return f"/users/wardrobe/media/{object_key}"
    return None


def _public_media_url(item: WardrobeItem) -> str:
    if item.s3_object_key:
        return _media_url_for_key(item.s3_object_key) or item.image_url
    return item.image_url


def _model_media_url(item: WardrobeItem) -> str:
    return (
        _media_url_for_key(item.processed_s3_object_key)
        or _media_url_for_key(item.s3_object_key)
        or item.image_url
    )

def _serialize_item(item: WardrobeItem) -> dict:
    image_url = _public_media_url(item)
    return {
        "id": item.id,
        "label": item.label,
        "name": item.name,
        "image_url": image_url,
        "thumbnail_url": image_url if item.s3_object_key else item.thumbnail_url,
        "processed_image_url": _media_url_for_key(item.processed_s3_object_key),
        "dominant_colors": json.loads(item.dominant_colors) if item.dominant_colors else [],
        "style_tags": json.loads(item.style_tags) if item.style_tags else [],
        "source": item.source,
        "ai_status": item.ai_status,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "has_embedding": item.embedding_blob is not None,
    }

@router.post("/items", status_code=201)
async def add_wardrobe_item(
    background_tasks: BackgroundTasks,
    image: UploadFile = File(...),
    label: Optional[str] = Form(None),
    name: Optional[str] = Form(None),
    remove_bg: bool = Form(True),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    submitted_label = (label or "").strip().lower()
    if submitted_label and submitted_label not in VALID_LABELS:
        raise HTTPException(400, f"Invalid label '{submitted_label}'. Valid: {sorted(VALID_LABELS)}")

    if not image.content_type or not image.content_type.startswith("image/"):
        raise HTTPException(400, "File must be an image")

    pending_count = db.query(WardrobeItem).filter(
        WardrobeItem.user_id == user_id,
        WardrobeItem.ai_status == "pending"
    ).count()
    if pending_count >= 3:
        raise HTTPException(429, "Too many items are currently processing. Please wait.")

    raw = await image.read()
    item_id = str(uuid.uuid4())
    object_name = f"{user_id}/{item_id}.jpg"

    # Upload to MinIO (S3)
    s3_url = upload_to_s3(raw, object_name, image.content_type)
    if not s3_url:
        raise HTTPException(500, "Failed to upload image to storage")

    final_label = submitted_label or "top"

    item = WardrobeItem(
        id=item_id,
        user_id=user_id,
        label=final_label,
        name="Analiz ediliyor...",
        image_url=s3_url,
        thumbnail_url=s3_url,  # We can update this later if AI service generates thumbnails
        embedding_blob=None,
        dominant_colors="[]",
        style_tags="[]",
        source="upload",
        ai_status="pending",
        s3_object_key=object_name,
    )
    db.add(item)
    db.commit()
    db.refresh(item)

    name_hint = (name or "").strip()

    # Trigger AI in background
    background_tasks.add_task(
        _trigger_ai_processing,
        item_id=item_id,
        s3_url=s3_url,
        remove_bg=remove_bg,
        submitted_label=submitted_label,
        name=name_hint,
        user_id=user_id,
    )

    return _serialize_item(item)

@router.get("/media/{object_key:path}")
def get_wardrobe_media(object_key: str):
    """Serve private MinIO object keys through the gateway for mobile clients."""
    if not object_key or object_key.startswith("/") or ".." in object_key:
        raise HTTPException(400, "Invalid object key")

    from user_svc.core.minio_client import S3_BUCKET_NAME, get_s3_client

    try:
        obj = get_s3_client().get_object(Bucket=S3_BUCKET_NAME, Key=object_key)
        body = obj["Body"].read()
        content_type = obj.get("ContentType") or "image/jpeg"
    except Exception as exc:
        logger.warning("Wardrobe media not found key=%s error=%s", object_key, exc)
        raise HTTPException(404, "Media not found") from exc

    return Response(
        content=body,
        media_type=content_type,
        headers={"Cache-Control": "public, max-age=3600"},
    )

@router.post("/items/{item_id}/callback")
def update_ai_result(
    item_id: str,
    payload: AIResultPayload,
    db: Session = Depends(get_db)
):
    """Internal webhook called by ai-service when processing is complete."""
    item = db.query(WardrobeItem).filter(WardrobeItem.id == item_id).first()
    if not item:
        raise HTTPException(404, "Item not found")

    item.ai_status = payload.status
    if payload.status == "completed":
        item.label = payload.label
        if not item.name or item.name == "Analiz ediliyor...":
            item.name = payload.name
        item.processed_s3_object_key = payload.processed_object_key
        item.dominant_colors = json.dumps(payload.dominant_colors)
        item.style_tags = json.dumps(payload.style_tags)
        import base64
        if payload.embedding_blob:
            item.embedding_blob = base64.b64decode(payload.embedding_blob)
    elif payload.status == "failed" and item.name == "Analiz ediliyor...":
        item.name = "AI analysis failed"

    db.commit()
    return {"status": "ok"}

@router.get("/items")
def list_wardrobe_items(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    items = (
        db.query(WardrobeItem)
        .filter(WardrobeItem.user_id == user_id)
        .order_by(WardrobeItem.created_at.desc())
        .all()
    )
    by_label: dict[str, int] = {}
    for item in items:
        by_label[item.label] = by_label.get(item.label, 0) + 1
    return {"items": [_serialize_item(i) for i in items], "by_label": by_label}


@router.patch("/items/{item_id}")
def update_wardrobe_item(
    item_id: str,
    payload: UpdateWardrobeItemPayload,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    item = db.query(WardrobeItem).filter(WardrobeItem.id == item_id, WardrobeItem.user_id == user_id).first()
    if not item:
        raise HTTPException(404, "Item not found")

    has_update = False
    if payload.name is not None:
        name = payload.name.strip()
        if not name:
            raise HTTPException(400, "Name cannot be empty")
        if len(name) > 200:
            raise HTTPException(400, "Name must be 200 characters or less")
        item.name = name
        has_update = True

    if payload.label is not None:
        label = payload.label.strip().lower()
        if label not in VALID_LABELS:
            raise HTTPException(400, f"Invalid label '{label}'. Valid: {sorted(VALID_LABELS)}")
        item.label = label
        has_update = True

    if not has_update:
        raise HTTPException(400, "No supported fields to update")

    db.commit()
    db.refresh(item)
    return _serialize_item(item)

@router.delete("/items/{item_id}")
def delete_wardrobe_item(
    item_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    item = db.query(WardrobeItem).filter(WardrobeItem.id == item_id, WardrobeItem.user_id == user_id).first()
    if not item:
        raise HTTPException(404, "Item not found")

    # Optional: Delete from MinIO
    from user_svc.core.minio_client import get_s3_client, S3_BUCKET_NAME
    for object_key in {item.s3_object_key, item.processed_s3_object_key}:
        if not object_key:
            continue
        try:
            get_s3_client().delete_object(Bucket=S3_BUCKET_NAME, Key=object_key)
        except Exception:
            pass

    db.delete(item)
    db.commit()
    return {"status": "deleted"}

@router.get("/internal/items/{user_id}")
def get_user_wardrobe_internal(
    user_id: str,
    db: Session = Depends(get_db)
):
    """Internal endpoint for ai-service to fetch wardrobe items with embeddings."""
    items = db.query(WardrobeItem).filter(
        WardrobeItem.user_id == user_id,
        WardrobeItem.ai_status == "completed",
    ).all()
    import base64

    return {
        "items": [
            {
                "id": i.id,
                "label": i.label,
                "image_url": _model_media_url(i),
                "display_image_url": _public_media_url(i),
                "name": i.name,
                "embedding_blob": base64.b64encode(i.embedding_blob).decode('utf-8') if i.embedding_blob else None,
                "dominant_colors": json.loads(i.dominant_colors) if i.dominant_colors else [],
                "style_tags": json.loads(i.style_tags) if i.style_tags else []
            }
            for i in items
        ]
    }
