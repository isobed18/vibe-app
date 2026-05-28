"""Prepare FASHN foreground + Gaussian-noise background training images.

This removes background shortcuts while keeping the person, outfit, shoes, bag,
hair, face, and other foreground human-parser classes. It also writes per-image
metadata with parser labels and bounding boxes for future item/crop work.

Usage:
    python -m pipeline.segmentation.prepare_fashn_noise_dataset --splits train val test
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps
from transformers import AutoImageProcessor, AutoModelForSemanticSegmentation, pipeline


class DirectFashnParser:
    def __init__(self, model_name: str, device: str) -> None:
        self.device = device
        self.processor = AutoImageProcessor.from_pretrained(model_name)
        self.model = AutoModelForSemanticSegmentation.from_pretrained(model_name).to(device).eval()
        self.id2label = {int(k): v for k, v in self.model.config.id2label.items()}

    @torch.inference_mode()
    def __call__(self, images: list[Image.Image], batch_size: int = 1) -> list[list[dict]]:
        results: list[list[dict]] = []
        for start in range(0, len(images), batch_size):
            batch = images[start : start + batch_size]
            inputs = self.processor(images=batch, return_tensors="pt").to(self.device)
            outputs = self.model(**inputs)
            for image_index, image in enumerate(batch):
                logits = outputs.logits[image_index : image_index + 1]
                upsampled = torch.nn.functional.interpolate(
                    logits,
                    size=image.size[::-1],
                    mode="bilinear",
                    align_corners=False,
                )
                seg_map = upsampled.argmax(dim=1).squeeze(0).cpu().numpy().astype(np.uint8)
                segments = []
                for class_id in np.unique(seg_map):
                    label = self.id2label.get(int(class_id), f"class_{int(class_id)}")
                    mask = (seg_map == class_id).astype(np.uint8) * 255
                    segments.append({"label": label, "mask": Image.fromarray(mask, mode="L")})
                results.append(segments)
        return results


def load_rows(jsonl_path: Path) -> list[dict]:
    rows = []
    for line in jsonl_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def stable_seed(text: str) -> int:
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:16], 16) % (2**32)


def mask_to_bool(mask: Image.Image, image_size: tuple[int, int]) -> np.ndarray:
    return np.array(mask.convert("L").resize(image_size, Image.Resampling.NEAREST)) > 0


def relative_output_path(source_path: Path, output_images_dir: Path) -> Path:
    parts = source_path.parts
    if "raw" in parts:
        raw_idx = parts.index("raw")
        rel = Path(*parts[raw_idx + 1 :])
    else:
        rel = Path(source_path.parent.name) / source_path.name
    return output_images_dir / rel.with_suffix(".jpg")


def metadata_path_for(processed_path: Path, output_images_dir: Path, metadata_dir: Path) -> Path:
    rel = processed_path.relative_to(output_images_dir)
    return metadata_dir / rel.with_suffix(".json")


def composite_fashn_noise(
    image: Image.Image,
    segments: list[dict],
    seed: int,
    noise_mean: int,
    noise_std: int,
) -> tuple[Image.Image, dict]:
    image = ImageOps.exif_transpose(image).convert("RGB")
    foreground = np.zeros((image.height, image.width), dtype=bool)
    labels = []

    for segment in segments:
        label = str(segment["label"])
        mask = mask_to_bool(segment["mask"], image.size)
        if label.lower() == "background" or not mask.any():
            continue
        foreground |= mask
        ys, xs = np.where(mask)
        labels.append(
            {
                "label": label,
                "box": [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1],
                "pixel_ratio": round(float(mask.sum() / mask.size), 6),
                "pixel_count": int(mask.sum()),
            }
        )

    rng = np.random.default_rng(seed)
    noise = rng.normal(loc=noise_mean, scale=noise_std, size=(image.height, image.width, 3))
    noise_image = Image.fromarray(np.clip(noise, 0, 255).astype(np.uint8), mode="RGB")
    foreground_mask = Image.fromarray((foreground * 255).astype(np.uint8), mode="L")
    processed = Image.composite(image, noise_image, foreground_mask)

    if foreground.any():
        ys, xs = np.where(foreground)
        foreground_box = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
    else:
        foreground_box = [0, 0, image.width, image.height]

    metadata = {
        "width": image.width,
        "height": image.height,
        "foreground_pixel_ratio": round(float(foreground.sum() / foreground.size), 6),
        "foreground_box": foreground_box,
        "noise_mean": noise_mean,
        "noise_std": noise_std,
        "noise_seed": seed,
        "labels": labels,
    }
    return processed, metadata


def prepare_split(
    parser,
    split: str,
    splits_dir: Path,
    output_images_dir: Path,
    metadata_dir: Path,
    output_splits_dir: Path,
    noise_mean: int,
    noise_std: int,
    quality: int,
    limit: int,
    shard_index: int,
    num_shards: int,
    batch_size: int,
    resume: bool,
) -> dict:
    source_split = splits_dir / f"{split}.jsonl"
    if not source_split.exists():
        return {"split": split, "status": "missing_split", "path": str(source_split)}

    rows = load_rows(source_split)
    if num_shards > 1:
        rows = [row for idx, row in enumerate(rows) if idx % num_shards == shard_index]
    if limit > 0:
        rows = rows[:limit]

    output_split = output_splits_dir / f"{split}.jsonl"
    output_split.parent.mkdir(parents=True, exist_ok=True)
    output_rows = []
    processed_count = 0
    skipped_count = 0
    error_count = 0
    t0 = time.perf_counter()

    pending: list[tuple[int, dict, Path, Path, Path]] = []
    for index, row in enumerate(rows, start=1):
        source_path = Path(row["image_path"])
        processed_path = relative_output_path(source_path, output_images_dir)
        meta_path = metadata_path_for(processed_path, output_images_dir, metadata_dir)
        processed_path.parent.mkdir(parents=True, exist_ok=True)
        meta_path.parent.mkdir(parents=True, exist_ok=True)

        output_row = {**row, "source_image_path": row["image_path"], "image_path": str(processed_path)}
        output_rows.append(output_row)

        if resume and processed_path.exists() and meta_path.exists():
            skipped_count += 1
        else:
            pending.append((index, row, source_path, processed_path, meta_path))

        if len(pending) >= batch_size or (index == len(rows) and pending):
            images = []
            valid_items = []
            for item in pending:
                _, row_item, source_item, processed_item, meta_item = item
                try:
                    image_item = Image.open(source_item)
                    images.append(ImageOps.exif_transpose(image_item).convert("RGB"))
                    valid_items.append((row_item, source_item, processed_item, meta_item, image_item))
                except Exception as exc:
                    error_count += 1
                    meta_item.with_suffix(".error.json").write_text(
                        json.dumps(
                            {
                                "split": split,
                                "vibe": row_item.get("vibe"),
                                "source_image_path": str(source_item),
                                "processed_image_path": str(processed_item),
                                "error": str(exc),
                            },
                            ensure_ascii=False,
                            indent=2,
                        ),
                        encoding="utf-8",
                    )

            if images:
                try:
                    batch_segments = parser(images, batch_size=batch_size)
                except Exception as exc:
                    batch_segments = []
                    for row_item, source_item, processed_item, meta_item, _ in valid_items:
                        error_count += 1
                        meta_item.with_suffix(".error.json").write_text(
                            json.dumps(
                                {
                                    "split": split,
                                    "vibe": row_item.get("vibe"),
                                    "source_image_path": str(source_item),
                                    "processed_image_path": str(processed_item),
                                    "error": str(exc),
                                },
                                ensure_ascii=False,
                                indent=2,
                            ),
                            encoding="utf-8",
                        )

                for (row_item, source_item, processed_item, meta_item, image_item), segments in zip(valid_items, batch_segments, strict=False):
                    try:
                        seed = stable_seed(str(source_item.resolve()))
                        processed, metadata = composite_fashn_noise(
                            image=image_item,
                            segments=segments,
                            seed=seed,
                            noise_mean=noise_mean,
                            noise_std=noise_std,
                        )
                        processed.save(processed_item, quality=quality, optimize=True)
                        metadata.update(
                            {
                                "split": split,
                                "vibe": row_item.get("vibe"),
                                "source_image_path": str(source_item),
                                "processed_image_path": str(processed_item),
                                "model_name": "fashn-ai/fashn-human-parser",
                            }
                        )
                        meta_item.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
                        processed_count += 1
                    except Exception as exc:
                        error_count += 1
                        meta_item.with_suffix(".error.json").write_text(
                            json.dumps(
                                {
                                    "split": split,
                                    "vibe": row_item.get("vibe"),
                                    "source_image_path": str(source_item),
                                    "processed_image_path": str(processed_item),
                                    "error": str(exc),
                                },
                                ensure_ascii=False,
                                indent=2,
                            ),
                            encoding="utf-8",
                        )
            pending = []

        if index % 100 == 0 or index == len(rows):
            elapsed = time.perf_counter() - t0
            rate = index / elapsed if elapsed > 0 else 0.0
            print(
                json.dumps(
                    {
                        "split": split,
                        "done": index,
                        "total": len(rows),
                        "processed": processed_count,
                        "skipped": skipped_count,
                        "errors": error_count,
                        "img_per_sec": round(rate, 3),
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )

    output_split.write_text(
        "".join(json.dumps(output_row, ensure_ascii=False) + "\n" for output_row in output_rows),
        encoding="utf-8",
    )
    elapsed = time.perf_counter() - t0
    return {
        "split": split,
        "status": "ok",
        "total": len(rows),
        "processed": processed_count,
        "skipped": skipped_count,
        "errors": error_count,
        "elapsed_sec": round(elapsed, 3),
        "img_per_sec": round(len(rows) / elapsed, 3) if elapsed > 0 else 0.0,
        "output_split": str(output_split),
        "shard_index": shard_index,
        "num_shards": num_shards,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Create FASHN foreground + Gaussian-noise processed dataset.")
    parser.add_argument("--splits-dir", type=Path, default=Path("data/splits/vibe_full_image_v1"))
    parser.add_argument("--output-root", type=Path, default=Path("data/processed/fashn_gaussian_noise_v1"))
    parser.add_argument("--output-splits-dir", type=Path, default=Path("data/splits/fashn_gaussian_noise_v1"))
    parser.add_argument("--splits", nargs="+", default=["train", "val", "test"])
    parser.add_argument("--noise-mean", type=int, default=127)
    parser.add_argument("--noise-std", type=int, default=52)
    parser.add_argument("--quality", type=int, default=92)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--shard-index", type=int, default=0)
    parser.add_argument("--num-shards", type=int, default=1)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--backend", choices=["direct", "pipeline"], default="direct")
    parser.add_argument("--no-resume", action="store_true")
    args = parser.parse_args()
    if args.num_shards < 1:
        raise ValueError("--num-shards must be >= 1")
    if not 0 <= args.shard_index < args.num_shards:
        raise ValueError("--shard-index must satisfy 0 <= shard_index < num_shards")

    if torch.cuda.is_available():
        parser_model = (
            DirectFashnParser("fashn-ai/fashn-human-parser", "cuda")
            if args.backend == "direct"
            else pipeline("image-segmentation", model="fashn-ai/fashn-human-parser", device=0)
        )
    else:
        parser_model = (
            DirectFashnParser("fashn-ai/fashn-human-parser", "cpu")
            if args.backend == "direct"
            else pipeline("image-segmentation", model="fashn-ai/fashn-human-parser", device=-1)
        )
    output_images_dir = args.output_root / "images"
    metadata_dir = args.output_root / "metadata"
    summary = []
    for split in args.splits:
        summary.append(
            prepare_split(
                parser=parser_model,
                split=split,
                splits_dir=args.splits_dir,
                output_images_dir=output_images_dir,
                metadata_dir=metadata_dir,
                output_splits_dir=args.output_splits_dir,
                noise_mean=args.noise_mean,
                noise_std=args.noise_std,
                quality=args.quality,
                limit=args.limit,
                shard_index=args.shard_index,
                num_shards=args.num_shards,
                batch_size=max(1, args.batch_size),
                resume=not args.no_resume,
            )
        )

    manifest = {
        "model_name": "fashn-ai/fashn-human-parser",
        "output_root": str(args.output_root),
        "output_splits_dir": str(args.output_splits_dir),
        "noise_mean": args.noise_mean,
        "noise_std": args.noise_std,
        "shard_index": args.shard_index,
        "num_shards": args.num_shards,
        "batch_size": max(1, args.batch_size),
        "backend": args.backend,
        "splits": summary,
    }
    args.output_root.mkdir(parents=True, exist_ok=True)
    manifest_name = "manifest.json" if args.num_shards == 1 else f"manifest_shard_{args.shard_index}_of_{args.num_shards}.json"
    (args.output_root / manifest_name).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
