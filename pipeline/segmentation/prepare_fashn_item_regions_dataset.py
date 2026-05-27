"""Prepare FASHN label-region crops for outfit-level item experiments.

Each source outfit becomes one output folder:
    outfits/<vibe>/<image_stem>/
      whole_foreground_noise.jpg
      regions/00_upper_clothes.jpg
      regions/01_pants.jpg
      metadata.json

The region images keep only one FASHN semantic label at a time and replace the
rest of the crop with deterministic Gaussian noise. This is meant for later
item-by-item or outfit-set embedding experiments without trusting background.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from pipeline.segmentation.prepare_fashn_noise_dataset import DirectFashnParser, load_rows, stable_seed


def slugify(value: str) -> str:
    slug = "".join(char.lower() if char.isalnum() else "_" for char in value).strip("_")
    while "__" in slug:
        slug = slug.replace("__", "_")
    return slug or "item"


def output_folder_for(source_path: Path, output_root: Path) -> Path:
    parts = source_path.parts
    if "raw" in parts:
        raw_idx = parts.index("raw")
        rel = Path(*parts[raw_idx + 1 :])
    else:
        rel = Path(source_path.parent.name) / source_path.name
    return output_root / "outfits" / rel.parent / rel.stem


def make_noise_image(size: tuple[int, int], seed: int, mean: int, std: int) -> Image.Image:
    width, height = size
    rng = np.random.default_rng(seed)
    noise = rng.normal(loc=mean, scale=std, size=(height, width, 3))
    return Image.fromarray(np.clip(noise, 0, 255).astype(np.uint8), mode="RGB")


def make_region_sheet(items: list[dict], output_path: Path, tile_size: int = 260) -> Path:
    if not items:
        Image.new("RGB", (tile_size, tile_size), (12, 14, 16)).save(output_path, quality=92)
        return output_path
    label_h = 28
    cols = min(4, max(1, len(items)))
    rows = int(np.ceil(len(items) / cols))
    sheet = Image.new("RGB", (cols * tile_size, rows * (tile_size + label_h)), (12, 14, 16))
    from PIL import ImageDraw

    draw = ImageDraw.Draw(sheet)
    for item in items:
        index = int(item["index"])
        row = index // cols
        col = index % cols
        x = col * tile_size
        y = row * (tile_size + label_h)
        region = Image.open(item["region_image_path"]).convert("RGB")
        region.thumbnail((tile_size, tile_size), Image.Resampling.LANCZOS)
        sheet.paste(region, (x + (tile_size - region.width) // 2, y + label_h + (tile_size - region.height) // 2))
        draw.text((x + 8, y + 7), f"{index}: {item['label']}", fill=(242, 242, 239))
    sheet.save(output_path, quality=92)
    return output_path


def segment_to_mask(segment: dict, image_size: tuple[int, int]) -> np.ndarray:
    return np.array(segment["mask"].convert("L").resize(image_size, Image.Resampling.NEAREST)) > 0


def process_image(
    parser_model: DirectFashnParser,
    source_path: Path,
    row: dict,
    output_root: Path,
    noise_mean: int,
    noise_std: int,
    quality: int,
) -> dict:
    image = ImageOps.exif_transpose(Image.open(source_path)).convert("RGB")
    outfit_dir = output_folder_for(source_path, output_root)
    regions_dir = outfit_dir / "regions"
    regions_dir.mkdir(parents=True, exist_ok=True)
    metadata_path = outfit_dir / "metadata.json"
    whole_path = outfit_dir / "whole_foreground_noise.jpg"

    segments = parser_model([image], batch_size=1)[0]
    foreground = np.zeros((image.height, image.width), dtype=bool)
    items = []
    base_seed = stable_seed(str(source_path.resolve()))
    noise_image = make_noise_image(image.size, base_seed, noise_mean, noise_std)

    for segment in segments:
        label = str(segment["label"])
        if label.lower() == "background":
            continue
        mask = segment_to_mask(segment, image.size)
        if not mask.any():
            continue
        foreground |= mask
        ys, xs = np.where(mask)
        box = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
        item_mask = Image.fromarray((mask * 255).astype(np.uint8), mode="L")
        item_canvas = Image.composite(image, noise_image, item_mask)
        index = len(items)
        label_slug = slugify(label)
        region_path = regions_dir / f"{index:02d}_{label_slug}.jpg"
        item_canvas.crop(tuple(box)).save(region_path, quality=quality, optimize=True)
        items.append(
            {
                "index": index,
                "label": label,
                "box": box,
                "pixel_ratio": round(float(mask.sum() / mask.size), 6),
                "region_image_path": str(region_path),
            }
        )

    foreground_mask = Image.fromarray((foreground * 255).astype(np.uint8), mode="L")
    whole_noise = Image.composite(image, noise_image, foreground_mask)
    whole_noise.save(whole_path, quality=quality, optimize=True)
    region_sheet_path = outfit_dir / "region_sheet.jpg"
    make_region_sheet(items, region_sheet_path)

    metadata = {
        "vibe": row.get("vibe"),
        "source_image_path": str(source_path),
        "outfit_dir": str(outfit_dir),
        "whole_foreground_noise_path": str(whole_path),
        "region_sheet_path": str(region_sheet_path),
        "width": image.width,
        "height": image.height,
        "noise_mean": noise_mean,
        "noise_std": noise_std,
        "noise_seed": base_seed,
        "items": items,
        "item_count": len(items),
        "model_name": "fashn-ai/fashn-human-parser",
    }
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return metadata


def prepare_split(
    parser_model: DirectFashnParser,
    split: str,
    splits_dir: Path,
    output_root: Path,
    output_splits_dir: Path,
    noise_mean: int,
    noise_std: int,
    quality: int,
    limit: int,
    resume: bool,
) -> dict:
    rows = load_rows(splits_dir / f"{split}.jsonl")
    if limit > 0:
        rows = rows[:limit]
    output_splits_dir.mkdir(parents=True, exist_ok=True)
    output_rows = []
    processed = 0
    skipped = 0
    errors = 0
    started = time.perf_counter()
    for index, row in enumerate(rows, start=1):
        source_path = Path(row["image_path"])
        outfit_dir = output_folder_for(source_path, output_root)
        metadata_path = outfit_dir / "metadata.json"
        if resume and metadata_path.exists():
            skipped += 1
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        else:
            try:
                metadata = process_image(
                    parser_model=parser_model,
                    source_path=source_path,
                    row=row,
                    output_root=output_root,
                    noise_mean=noise_mean,
                    noise_std=noise_std,
                    quality=quality,
                )
                processed += 1
            except Exception as exc:
                errors += 1
                metadata = {**row, "source_image_path": str(source_path), "error": str(exc)}
        output_rows.append({**row, "source_image_path": str(source_path), "outfit_dir": metadata.get("outfit_dir"), "metadata_path": str(metadata_path)})
        if index % 100 == 0 or index == len(rows):
            elapsed = time.perf_counter() - started
            print(
                json.dumps(
                    {
                        "split": split,
                        "done": index,
                        "total": len(rows),
                        "processed": processed,
                        "skipped": skipped,
                        "errors": errors,
                        "img_per_sec": round(index / elapsed, 3) if elapsed > 0 else 0,
                    }
                ),
                flush=True,
            )
    split_path = output_splits_dir / f"{split}.jsonl"
    split_path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in output_rows), encoding="utf-8")
    elapsed = time.perf_counter() - started
    return {
        "split": split,
        "total": len(rows),
        "processed": processed,
        "skipped": skipped,
        "errors": errors,
        "elapsed_sec": round(elapsed, 3),
        "img_per_sec": round(len(rows) / elapsed, 3) if elapsed > 0 else 0,
        "output_split": str(split_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Create FASHN item-region Gaussian-noise outfit folders.")
    parser.add_argument("--splits-dir", type=Path, default=Path("data/splits/vibe_full_image_v1"))
    parser.add_argument("--output-root", type=Path, default=Path("data/processed/fashn_item_regions_v1"))
    parser.add_argument("--output-splits-dir", type=Path, default=Path("data/splits/fashn_item_regions_v1"))
    parser.add_argument("--splits", nargs="+", default=["train", "val", "test"])
    parser.add_argument("--noise-mean", type=int, default=127)
    parser.add_argument("--noise-std", type=int, default=52)
    parser.add_argument("--quality", type=int, default=92)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--no-resume", action="store_true")
    args = parser.parse_args()

    device = "cuda" if __import__("torch").cuda.is_available() else "cpu"
    parser_model = DirectFashnParser("fashn-ai/fashn-human-parser", device)
    output_root = args.output_root
    output_root.mkdir(parents=True, exist_ok=True)
    summary = [
        prepare_split(
            parser_model=parser_model,
            split=split,
            splits_dir=args.splits_dir,
            output_root=output_root,
            output_splits_dir=args.output_splits_dir,
            noise_mean=args.noise_mean,
            noise_std=args.noise_std,
            quality=args.quality,
            limit=args.limit,
            resume=not args.no_resume,
        )
        for split in args.splits
    ]
    manifest = {
        "model_name": "fashn-ai/fashn-human-parser",
        "output_root": str(output_root),
        "output_splits_dir": str(args.output_splits_dir),
        "noise_mean": args.noise_mean,
        "noise_std": args.noise_std,
        "splits": summary,
    }
    (output_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
