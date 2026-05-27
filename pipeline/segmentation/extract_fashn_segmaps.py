"""Extract FASHN segment maps for all images in splits.

Saves a single uint8 PNG per image where each pixel value = FASHN class ID.
This is much more storage-efficient than per-item crop images, and any item
mask can be reconstructed at runtime via `(segmap == class_id)`.

Also saves per-item metadata JSON if not already present.

Output structure:
    data/segmaps/fashn_v1/
        maps/<vibe>/<image_stem>.png       (uint8 segment map, H x W)
        metadata/<vibe>/<image_stem>.json   (labels, boxes, pixel ratios)

Usage:
    python -m pipeline.segmentation.extract_fashn_segmaps
    python -m pipeline.segmentation.extract_fashn_segmaps --batch-size 16 --splits train val test
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps
from transformers import AutoImageProcessor, AutoModelForSemanticSegmentation


# FASHN labels — clothing items we'll use for training
CLOTHING_LABELS = frozenset({
    "top", "pants", "skirt", "dress", "coat", "jacket",
    "belt", "bag", "hat", "glasses", "scarf", "gloves",
    "feet", "socks", "shorts",
})

BODY_LABELS = frozenset({
    "face", "hair", "arms", "hands", "legs",
})


class FashnSegmenter:
    def __init__(self, model_name: str = "fashn-ai/fashn-human-parser", device: str = "cuda"):
        self.device = device
        self.processor = AutoImageProcessor.from_pretrained(model_name)
        self.model = AutoModelForSemanticSegmentation.from_pretrained(model_name).to(device).eval()
        self.id2label = {int(k): v for k, v in self.model.config.id2label.items()}
        self.label2id = {v: int(k) for k, v in self.model.config.id2label.items()}

    @torch.inference_mode()
    def segment_batch(self, images: list[Image.Image]) -> list[np.ndarray]:
        """Return list of (H, W) uint8 segment maps."""
        inputs = self.processor(images=images, return_tensors="pt").to(self.device)

        with torch.autocast(device_type="cuda", dtype=torch.float16):
            outputs = self.model(**inputs)

        segmaps = []
        for i, image in enumerate(images):
            logits = outputs.logits[i:i+1]
            upsampled = torch.nn.functional.interpolate(
                logits, size=(image.height, image.width),
                mode="bilinear", align_corners=False,
            )
            segmap = upsampled.argmax(dim=1).squeeze(0).cpu().numpy().astype(np.uint8)
            segmaps.append(segmap)
        return segmaps

    def segmap_to_metadata(self, segmap: np.ndarray) -> list[dict]:
        """Extract per-label metadata from a segment map."""
        items = []
        for class_id in np.unique(segmap):
            label = self.id2label.get(int(class_id), f"class_{int(class_id)}")
            if label.lower() == "background":
                continue
            mask = segmap == class_id
            if not mask.any():
                continue
            ys, xs = np.where(mask)
            pixel_count = int(mask.sum())
            items.append({
                "class_id": int(class_id),
                "label": label,
                "is_clothing": label in CLOTHING_LABELS,
                "is_body": label in BODY_LABELS,
                "box": [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1],
                "pixel_ratio": round(pixel_count / mask.size, 6),
                "pixel_count": pixel_count,
            })
        return items


def load_rows(jsonl_path: Path) -> list[dict]:
    rows = []
    for line in jsonl_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if Path(row["image_path"]).exists():
                rows.append(row)
    return rows


def relative_stem(source_path: Path) -> tuple[str, str]:
    """Return (vibe_name, image_stem) from a raw image path."""
    parts = source_path.parts
    if "raw" in parts:
        raw_idx = parts.index("raw")
        return parts[raw_idx + 1], source_path.stem
    return source_path.parent.name, source_path.stem


def process_split(
    segmenter: FashnSegmenter,
    split: str,
    splits_dir: Path,
    output_dir: Path,
    batch_size: int,
    resume: bool,
) -> dict:
    rows = load_rows(splits_dir / f"{split}.jsonl")
    maps_dir = output_dir / "maps"
    meta_dir = output_dir / "metadata"

    processed = 0
    skipped = 0
    errors = 0
    t0 = time.perf_counter()

    batch_rows = []
    batch_images = []

    def flush_batch():
        nonlocal processed, errors
        if not batch_images:
            return
        try:
            segmaps = segmenter.segment_batch(batch_images)
        except Exception as exc:
            errors += len(batch_images)
            print(f"    Batch error: {exc}")
            return

        for row, segmap in zip(batch_rows, segmaps, strict=False):
            vibe, stem = relative_stem(Path(row["image_path"]))
            map_path = maps_dir / vibe / f"{stem}.png"
            json_path = meta_dir / vibe / f"{stem}.json"
            map_path.parent.mkdir(parents=True, exist_ok=True)
            json_path.parent.mkdir(parents=True, exist_ok=True)

            Image.fromarray(segmap, mode="L").save(map_path)

            items = segmenter.segmap_to_metadata(segmap)
            clothing_items = [it for it in items if it["is_clothing"]]
            meta = {
                "vibe": vibe,
                "source_image_path": row["image_path"],
                "segmap_path": str(map_path),
                "width": segmap.shape[1],
                "height": segmap.shape[0],
                "total_items": len(items),
                "clothing_items": len(clothing_items),
                "clothing_labels": [it["label"] for it in clothing_items],
                "items": items,
            }
            json_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            processed += 1

    for i, row in enumerate(rows):
        vibe, stem = relative_stem(Path(row["image_path"]))
        map_path = maps_dir / vibe / f"{stem}.png"

        if resume and map_path.exists():
            skipped += 1
        else:
            try:
                img = ImageOps.exif_transpose(Image.open(row["image_path"])).convert("RGB")
                batch_rows.append(row)
                batch_images.append(img)
            except Exception:
                errors += 1

        if len(batch_images) >= batch_size:
            flush_batch()
            batch_rows.clear()
            batch_images.clear()

        if (i + 1) % 500 == 0 or (i + 1) == len(rows):
            elapsed = time.perf_counter() - t0
            rate = (i + 1) / elapsed if elapsed > 0 else 0
            print(f"    [{split}] {i+1}/{len(rows)} ({(i+1)/len(rows):.0%}) | processed={processed} skipped={skipped} errors={errors} | {rate:.1f} img/s", flush=True)

    flush_batch()
    batch_rows.clear()
    batch_images.clear()

    elapsed = time.perf_counter() - t0
    return {
        "split": split,
        "total": len(rows),
        "processed": processed,
        "skipped": skipped,
        "errors": errors,
        "elapsed_sec": round(elapsed, 1),
        "img_per_sec": round(len(rows) / elapsed, 1) if elapsed > 0 else 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract FASHN segment maps for training.")
    parser.add_argument("--splits-dir", type=Path, default=Path("data/splits/vibe_full_image_v1"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/segmaps/fashn_v1"))
    parser.add_argument("--splits", nargs="+", default=["train", "val", "test"])
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--model-name", default="fashn-ai/fashn-human-parser")
    parser.add_argument("--no-resume", action="store_true")
    args = parser.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Device: {device}")
    print(f"Model: {args.model_name}")

    segmenter = FashnSegmenter(args.model_name, device)
    print(f"Labels: {segmenter.id2label}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for split in args.splits:
        r = process_split(segmenter, split, args.splits_dir, args.output_dir, args.batch_size, resume=not args.no_resume)
        results.append(r)
        print(json.dumps(r, ensure_ascii=False))

    manifest = {
        "model_name": args.model_name,
        "id2label": segmenter.id2label,
        "clothing_labels": sorted(CLOTHING_LABELS),
        "body_labels": sorted(BODY_LABELS),
        "splits": results,
    }
    (args.output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
