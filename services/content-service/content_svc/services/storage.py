import shutil
import uuid
from pathlib import Path
from fastapi import UploadFile, HTTPException
from content_svc.config import UPLOAD_DIR, MAX_VIDEO_SIZE_MB

ALLOWED_VIDEO_TYPES = {"video/mp4", "video/quicktime", "video/x-msvideo", "video/webm"}
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


async def save_video(file: UploadFile, subfolder: str = "videos") -> str:
    if file.content_type not in ALLOWED_VIDEO_TYPES:
        raise HTTPException(status_code=400, detail=f"Unsupported video format: {file.content_type}")

    dest_dir = UPLOAD_DIR / subfolder
    dest_dir.mkdir(parents=True, exist_ok=True)

    ext = Path(file.filename).suffix or ".mp4"
    filename = f"{uuid.uuid4()}{ext}"
    dest = dest_dir / filename

    size = 0
    max_bytes = MAX_VIDEO_SIZE_MB * 1024 * 1024
    with open(dest, "wb") as f:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > max_bytes:
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail=f"Video exceeds {MAX_VIDEO_SIZE_MB}MB limit")
            f.write(chunk)

    # Enforce maximum 30.0 seconds duration
    import cv2
    cap = cv2.VideoCapture(str(dest))
    if not cap.isOpened():
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Invalid video file format or corrupted video.")

    fps = cap.get(cv2.CAP_PROP_FPS)
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    cap.release()

    if fps > 0:
        duration = frame_count / fps
        if duration > 30.0:
            dest.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail=f"Video duration cannot exceed 30 seconds. Uploaded duration: {duration:.1f}s")
    else:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Could not read video metadata (FPS).")

    return f"/uploads/{subfolder}/{filename}"


async def save_image(file: UploadFile, subfolder: str = "thumbnails") -> str:
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=400, detail=f"Unsupported image format: {file.content_type}")

    dest_dir = UPLOAD_DIR / subfolder
    dest_dir.mkdir(parents=True, exist_ok=True)

    ext = Path(file.filename).suffix or ".jpg"
    filename = f"{uuid.uuid4()}{ext}"
    dest = dest_dir / filename

    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)

    return f"/uploads/{subfolder}/{filename}"


def delete_file(url_path: str):
    if not url_path.startswith("/uploads/"):
        return
    rel = url_path.removeprefix("/uploads/")
    path = UPLOAD_DIR / rel
    path.unlink(missing_ok=True)
