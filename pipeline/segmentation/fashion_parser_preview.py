from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw
from transformers import pipeline


DEFAULT_COLORS = [
    (42, 157, 143),
    (231, 111, 81),
    (233, 196, 106),
    (38, 70, 83),
    (244, 162, 97),
    (93, 95, 239),
    (214, 40, 40),
    (46, 196, 182),
    (120, 81, 169),
]


def _random_image(root: Path, vibe: str | None) -> Path:
    search_root = root / vibe if vibe else root
    candidates = list(search_root.rglob("*.jpg")) + list(search_root.rglob("*.jpeg")) + list(search_root.rglob("*.png"))
    if not candidates:
        raise FileNotFoundError(f"No image files found under {search_root}")
    return random.choice(candidates)


def _mask_to_bool(mask: Image.Image | np.ndarray, image_size: tuple[int, int]) -> np.ndarray:
    if isinstance(mask, Image.Image):
        mask_image = mask.convert("L").resize(image_size)
        return np.array(mask_image) > 0
    return np.array(mask).astype(bool)


def create_fashion_parser_preview(
    image_path: Path,
    output_dir: Path,
    model_name: str,
    alpha: float,
) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    image = Image.open(image_path).convert("RGB")
    device = 0 if torch.cuda.is_available() else -1
    parser = pipeline("image-segmentation", model=model_name, device=device)
    segments = parser(str(image_path))

    base = np.array(image, dtype=np.float32)
    overlay = base.copy()
    labels = []
    for idx, segment in enumerate(segments):
        label = str(segment["label"])
        if label.lower() == "background":
            continue
        mask_bool = _mask_to_bool(segment["mask"], image.size)
        if not mask_bool.any():
            continue
        color = np.array(DEFAULT_COLORS[idx % len(DEFAULT_COLORS)], dtype=np.float32)
        overlay[mask_bool] = overlay[mask_bool] * (1.0 - alpha) + color * alpha
        ys, xs = np.where(mask_bool)
        labels.append(
            {
                "label": label,
                "score": segment.get("score"),
                "box": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
                "pixel_count": int(mask_bool.sum()),
            }
        )

    preview = Image.fromarray(np.clip(overlay, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(preview)
    for idx, item in enumerate(labels):
        color = DEFAULT_COLORS[idx % len(DEFAULT_COLORS)]
        box = item["box"]
        draw.rectangle(box, outline=color, width=3)
        draw.text((box[0] + 3, box[1] + 3), item["label"], fill=(255, 255, 255))

    preview_path = output_dir / f"{image_path.stem}_{model_name.replace('/', '_')}_semantic_masks.jpg"
    json_path = output_dir / f"{image_path.stem}_{model_name.replace('/', '_')}_semantic_masks.json"
    preview.save(preview_path, quality=92)
    payload = {
        "image_path": str(image_path),
        "model_name": model_name,
        "device": "cuda" if torch.cuda.is_available() else "cpu",
        "labels": labels,
        "preview": str(preview_path),
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Create semantic clothing mask previews with a fashion human parser.")
    parser.add_argument("--image", type=Path)
    parser.add_argument("--root", type=Path, default=Path("data/raw"))
    parser.add_argument("--vibe", help="Pick a random image from this vibe folder when --image is omitted.")
    parser.add_argument("--output-dir", type=Path, default=Path("data/fashion_parser_preview"))
    parser.add_argument("--model-name", default="fashn-ai/fashn-human-parser")
    parser.add_argument("--alpha", type=float, default=0.55)
    args = parser.parse_args()

    image_path = args.image or _random_image(args.root, args.vibe)
    result = create_fashion_parser_preview(
        image_path=image_path,
        output_dir=args.output_dir,
        model_name=args.model_name,
        alpha=args.alpha,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
