"""Run the local GPU video vibe-review helper.

This keeps the Docker ai-service light: the container can proxy video review
requests to this host process, where the full PyTorch/FASHN stack is available.

Usage:
    python scripts/run_video_vibe_review_server.py --host 0.0.0.0 --port 8010
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.inference.video_vibe_review import review_video_file  # noqa: E402


app = FastAPI(title="WardrobeAware local video vibe review")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/ai/video-vibe-check")
async def video_vibe_check(
    video: UploadFile = File(...),
    requested_vibe: str = Form(...),
    include_vlm: bool = Form(True),
    frame_count: int = Form(3),
) -> dict:
    if not video.content_type or not video.content_type.startswith("video/"):
        raise HTTPException(400, "File must be a video")
    raw = await video.read()
    if not raw:
        raise HTTPException(400, "Video file is empty")
    return review_video_file(
        raw,
        filename=video.filename or "outfit.mp4",
        requested_vibe=requested_vibe,
        include_vlm=include_vlm,
        frame_count=max(1, min(frame_count, 5)),
    )


def main() -> int:
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8010)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
