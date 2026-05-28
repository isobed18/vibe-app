"""Video-based vibe review pipeline.

Flow:
video -> 3 middle frames -> FASHN human parser -> Gaussian noise background
-> FashionSigLIP classifier aggregation + optional VLM single review.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import random
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from pipeline.inference.vibe_check import VibeChecker
from pipeline.segmentation.prepare_fashn_noise_dataset import (
    DirectFashnParser,
    composite_fashn_noise,
    stable_seed,
)


DEFAULT_MODEL_DIR = Path("models/vibe_classifier_grouped_fashn_noise_fashionsiglip_v1")
DEFAULT_EMBEDDING_DIR = Path("data/embeddings/fashionsiglip_fashn_noise_v1")


@dataclass
class FrameReview:
    index: int
    frame_number: int
    timestamp_sec: float
    raw_image: Image.Image
    processed_image: Image.Image
    metadata: dict


def _image_to_base64(image: Image.Image, max_size: int = 768) -> str:
    preview = image.copy()
    preview.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    preview.save(buf, format="JPEG", quality=86)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _parse_json_object(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```json"):
        raw = raw[7:]
    if raw.endswith("```"):
        raw = raw[:-3]
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except Exception:
                pass
        
        # Try to extract score from raw text
        score_match = re.search(r"(?:score|rating)[\s:]*(\d+)(?:\s*/\s*100)?", raw, re.IGNORECASE)
        if not score_match:
            score_match = re.search(r"(\d+)/100", raw)
        
        extracted_score = int(score_match.group(1)) if score_match else 50
        if extracted_score > 100:
            extracted_score = 100
            
        # Fallback if no valid JSON found
        return {
            "detected_vibe_phrase": "Unknown",
            "vibe_score": extracted_score,
            "summary": raw[:500] if raw else "No output from model",
            "strengths": ["None (Parsing failed)"],
            "weaknesses": ["None"],
            "suggestions": []
        }


def _as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    text = str(value)
    return [text] if text else []


def center_crop_for_outfit_frame(image: Image.Image) -> Image.Image:
    """Crop only clearly wide frames toward portrait, keeping vertical videos intact."""
    image = ImageOps.exif_transpose(image).convert("RGB")
    width, height = image.size
    if width <= height:
        return image

    target_ratio = 4 / 5
    crop_width = min(width, int(height * target_ratio))
    left = max(0, (width - crop_width) // 2)
    return image.crop((left, 0, left + crop_width, height))


def extract_middle_video_frames(
    video_path: str | Path,
    frame_count: int = 3,
    seed: int | None = 7,
    start_pct: float = 0.25,
    end_pct: float = 0.75,
) -> list[tuple[int, float, Image.Image]]:
    """Extract a few representative frames from the middle of the video."""
    import cv2

    cap = cv2.VideoCapture(str(video_path))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    if total_frames <= 0:
        cap.release()
        raise ValueError(f"Could not read video: {video_path}")

    start = max(0, int(total_frames * start_pct))
    end = min(total_frames - 1, int(total_frames * end_pct))
    if end <= start:
        start, end = 0, total_frames - 1

    if frame_count <= 1:
        indices = [(start + end) // 2]
    else:
        base = np.linspace(start, end, frame_count, dtype=int).tolist()
        rng = random.Random(seed)
        window = max(1, int((end - start) / max(frame_count * 8, 1)))
        indices = [max(start, min(end, idx + rng.randint(-window, window))) for idx in base]

    frames: list[tuple[int, float, Image.Image]] = []
    for idx in sorted(set(indices)):
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok:
            continue
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        frames.append((idx, idx / fps, center_crop_for_outfit_frame(Image.fromarray(rgb))))
    cap.release()

    if not frames:
        raise ValueError(f"No frames extracted from {video_path}")
    return frames


def _build_video_vlm_prompt(requested_vibe: str, top_vibes: list[dict]) -> str:
    context = "\n".join(
        f"- {item['vibe']}: {float(item['confidence']):.0%}"
        for item in top_vibes[:5]
    )
    return f"""You are a helpful fashion vision-language judge.

You will receive 3 sampled frames from the same outfit video. Treat them as one outfit.

User requested vibe: {requested_vibe}

Return ONLY valid JSON. Do not use Markdown code blocks. Just start with {{ and end with }}:
{{
  "detected_vibe_phrase": "short phrase for the outfit's natural vibe",
  "vibe_score": <0-100 how well the outfit matches the user's requested vibe>,
  "summary": "one overall sentence about the outfit",
  "strengths": ["specific visible garment/styling detail"],
  "weaknesses": ["specific mismatch or missing cue"],
  "suggestions": ["specific improvement"]
}}

CRITICAL INSTRUCTIONS FOR GRADING:
- Evaluate the outfit fairly and constructively.
- A decent match should score between 60-80.
- An excellent or perfect match should score 90+.
- Poor matches should score below 50.
- Point out what works well and what could be improved.
- Do not write one result per frame. Treat it as a single outfit.
- Be concise and specific about garments, colors, textures, and accessories."""


def score_video_frames_with_ollama(
    frames: list[Image.Image],
    requested_vibe: str,
    top_vibes: list[dict],
    host: str | None = None,
    model: str | None = None,
) -> dict:
    import httpx

    images_b64 = [_image_to_base64(frame, max_size=1024) for frame in frames]
    prompt = _build_video_vlm_prompt(requested_vibe, top_vibes)
    host = (host or os.environ.get("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
    model = model or os.environ.get("VLM_MODEL", "gemma4:26b")
    t0 = time.perf_counter()
    resp = httpx.post(
        f"{host}/api/chat",
        json={
            "model": model,
            "messages": [{"role": "user", "content": prompt, "images": images_b64}],
            "stream": False,
            "options": {"temperature": 0.1},
        },
        timeout=120.0,
    )
    resp.raise_for_status()
    raw = resp.json().get("message", {}).get("content", "")
    
    import logging
    logger = logging.getLogger("ml.backend")
    logger.info(f"Ollama VLM Raw Output [{model}]: {repr(raw)}")
    
    data = _parse_json_object(raw)
    return {
        "vibe": requested_vibe,
        "vlm_model_used": model,
        "vibe_score": int(data.get("vibe_score", data.get("score", 0)) or 0),
        "detected_vibe": str(data.get("detected_vibe_phrase", data.get("detected_vibe", "")) or ""),
        "summary": f"[{model}] " + str(data.get("summary", "") or ""),
        "strengths": _as_list(data.get("strengths")),
        "weaknesses": _as_list(data.get("weaknesses")),
        "suggestions": _as_list(data.get("suggestions")),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        "raw_response": raw,
    }


class VideoVibeReviewer:
    def __init__(
        self,
        checker: VibeChecker,
        parser: DirectFashnParser,
        noise_mean: int = 127,
        noise_std: int = 35,
    ) -> None:
        self.checker = checker
        self.parser = parser
        self.noise_mean = noise_mean
        self.noise_std = noise_std

    @classmethod
    def from_pretrained(
        cls,
        model_dir: str | Path = DEFAULT_MODEL_DIR,
        embedding_dir: str | Path = DEFAULT_EMBEDDING_DIR,
        device: str | None = None,
        load_gallery: bool = True,
    ) -> "VideoVibeReviewer":
        import torch

        device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        checker = VibeChecker.from_pretrained(
            model_dir=model_dir,
            embedding_dir=embedding_dir,
            device=device,
            load_gallery=load_gallery,
        )
        parser = DirectFashnParser("fashn-ai/fashn-human-parser", device)
        return cls(checker=checker, parser=parser)

    def prepare_frames(
        self,
        video_path: str | Path,
        frame_count: int = 3,
        seed: int | None = 7,
    ) -> list[FrameReview]:
        extracted = extract_middle_video_frames(video_path, frame_count=frame_count, seed=seed)
        raw_frames = [frame for _, _, frame in extracted]
        segments_per_frame = self.parser(raw_frames, batch_size=max(1, min(3, len(raw_frames))))
        prepared: list[FrameReview] = []
        for index, ((frame_number, timestamp_sec, raw), segments) in enumerate(
            zip(extracted, segments_per_frame),
            start=1,
        ):
            noise_seed = stable_seed(f"video-vibe-review:{frame_number}:{index}")
            processed, metadata = composite_fashn_noise(
                raw,
                segments,
                seed=noise_seed,
                noise_mean=self.noise_mean,
                noise_std=self.noise_std,
            )
            prepared.append(
                FrameReview(
                    index=index,
                    frame_number=frame_number,
                    timestamp_sec=timestamp_sec,
                    raw_image=raw,
                    processed_image=processed,
                    metadata=metadata,
                )
            )
        return prepared

    def review_video(
        self,
        video_path: str | Path,
        requested_vibe: str,
        frame_count: int = 3,
        top_k: int = 5,
        similar_count: int = 3,
        include_vlm: bool = True,
        seed: int | None = 7,
        ollama_host: str | None = None,
        vlm_model: str | None = None,
    ) -> dict:
        t0 = time.perf_counter()
        frames = self.prepare_frames(video_path, frame_count=frame_count, seed=seed)
        processed_images = [frame.processed_image for frame in frames]

        model_result = self.checker.check_and_aggregate(
            processed_images,
            top_k_vibes=top_k,
            top_k_similar=similar_count,
        )
        response = {
            "requested_vibe": requested_vibe,
            "frame_count": len(frames),
            "preprocessing": "fashn-human-parser foreground + gaussian-noise background",
            "model_review": model_result.to_dict(),
            "frames": [
                {
                    "index": frame.index,
                    "frame_number": frame.frame_number,
                    "timestamp_sec": round(frame.timestamp_sec, 3),
                    "foreground_pixel_ratio": frame.metadata.get("foreground_pixel_ratio"),
                    "labels": frame.metadata.get("labels", []),
                    "raw_preview_b64": _image_to_base64(frame.raw_image),
                    "processed_preview_b64": _image_to_base64(frame.processed_image),
                }
                for frame in frames
            ],
        }

        if include_vlm:
            try:
                response["vlm_review"] = score_video_frames_with_ollama(
                    [frame.raw_image for frame in frames],
                    requested_vibe=requested_vibe,
                    top_vibes=response["model_review"]["top_vibes"],
                    host=ollama_host,
                    model=vlm_model,
                )
            except Exception as exc:
                response["vlm_review"] = {"error": str(exc)}

        response["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return response


def review_video_file(
    video_bytes: bytes,
    filename: str,
    requested_vibe: str,
    include_vlm: bool = True,
    frame_count: int = 3,
) -> dict:
    import time
    suffix = Path(filename).suffix or ".mp4"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(video_bytes)
        tmp_path = Path(tmp.name)
    try:
        t0 = time.perf_counter()
        extracted = extract_middle_video_frames(tmp_path, frame_count=frame_count, seed=7)
        raw_frames = [frame for _, _, frame in extracted]
        
        response = {
            "requested_vibe": requested_vibe,
            "frame_count": len(raw_frames),
            "preprocessing": "bypassed for VLM testing",
            "model_review": {
                "top_vibes": [{"vibe": requested_vibe, "confidence": 1.0}],
                "similar_images": []
            },
            "frames": [
                {
                    "index": index,
                    "frame_number": frame_number,
                    "timestamp_sec": round(timestamp_sec, 3),
                    "foreground_pixel_ratio": 1.0,
                    "labels": [],
                    "raw_preview_b64": _image_to_base64(raw),
                    "processed_preview_b64": _image_to_base64(raw),
                }
                for index, (frame_number, timestamp_sec, raw) in enumerate(extracted, start=1)
            ],
        }

        if include_vlm:
            try:
                response["vlm_review"] = score_video_frames_with_ollama(
                    raw_frames,
                    requested_vibe=requested_vibe,
                    top_vibes=response["model_review"]["top_vibes"],
                    host=None,
                    model=None,
                )
            except Exception as exc:
                response["vlm_review"] = {"error": str(exc)}

        response["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return response
    finally:
        tmp_path.unlink(missing_ok=True)


_default_reviewer: VideoVibeReviewer | None = None


def get_default_reviewer() -> VideoVibeReviewer:
    global _default_reviewer
    if _default_reviewer is None:
        _default_reviewer = VideoVibeReviewer.from_pretrained(
            model_dir=Path(os.environ.get("VIBE_VIDEO_MODEL_DIR", str(DEFAULT_MODEL_DIR))),
            embedding_dir=Path(os.environ.get("VIBE_VIDEO_EMBEDDING_DIR", str(DEFAULT_EMBEDDING_DIR))),
        )
    return _default_reviewer


def main() -> int:
    parser = argparse.ArgumentParser(description="Review an outfit video with FASHN noise + vibe classifier")
    parser.add_argument("--video", required=True)
    parser.add_argument("--vibe", required=True)
    parser.add_argument("--frames", type=int, default=3)
    parser.add_argument("--no-vlm", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    reviewer = get_default_reviewer()
    result = reviewer.review_video(
        args.video,
        requested_vibe=args.vibe,
        frame_count=args.frames,
        include_vlm=not args.no_vlm,
    )
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
