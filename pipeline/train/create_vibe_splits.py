from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def collect_raw_images(raw_root: Path) -> dict[str, list[Path]]:
    grouped: dict[str, list[Path]] = defaultdict(list)
    for vibe_dir in sorted(path for path in raw_root.iterdir() if path.is_dir()):
        for image_path in vibe_dir.rglob("*"):
            if image_path.suffix.lower() in IMAGE_EXTENSIONS:
                grouped[vibe_dir.name].append(image_path)
    return grouped


def split_name(index: int, total: int, train_ratio: float, val_ratio: float) -> str:
    ratio = index / max(total, 1)
    if ratio < train_ratio:
        return "train"
    if ratio < train_ratio + val_ratio:
        return "val"
    return "test"


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def create_vibe_splits(
    raw_root: Path,
    output_dir: Path,
    train_ratio: float,
    val_ratio: float,
    min_per_vibe: int,
    seed: int,
) -> dict:
    if train_ratio <= 0 or val_ratio < 0 or train_ratio + val_ratio >= 1:
        raise ValueError("Ratios must satisfy 0 < train_ratio and train_ratio + val_ratio < 1")

    grouped = collect_raw_images(raw_root)
    rng = random.Random(seed)
    rows_by_split = {"train": [], "val": [], "test": []}
    eligible_vibes = {}
    skipped_vibes = {}

    for vibe, paths in sorted(grouped.items()):
        if len(paths) < min_per_vibe:
            skipped_vibes[vibe] = len(paths)
            continue
        paths = sorted(paths)
        rng.shuffle(paths)
        eligible_vibes[vibe] = len(paths)
        for index, image_path in enumerate(paths):
            split = split_name(index, len(paths), train_ratio, val_ratio)
            rows_by_split[split].append(
                {
                    "image_path": str(image_path),
                    "vibe": vibe,
                    "source": "raw_scrape_folder",
                    "label": 1,
                }
            )

    output_dir.mkdir(parents=True, exist_ok=True)
    for split, rows in rows_by_split.items():
        write_jsonl(output_dir / f"{split}.jsonl", rows)

    manifest = {
        "raw_root": str(raw_root),
        "output_dir": str(output_dir),
        "seed": seed,
        "train_ratio": train_ratio,
        "val_ratio": val_ratio,
        "test_ratio": 1 - train_ratio - val_ratio,
        "min_per_vibe": min_per_vibe,
        "eligible_vibes": eligible_vibes,
        "skipped_vibes": skipped_vibes,
        "splits": {split: len(rows) for split, rows in rows_by_split.items()},
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Create stratified train/val/test JSONL splits from raw vibe folders.")
    parser.add_argument("--raw-root", type=Path, default=Path("data/raw"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/splits/vibe_full_image_v1"))
    parser.add_argument("--train-ratio", type=float, default=0.8)
    parser.add_argument("--val-ratio", type=float, default=0.1)
    parser.add_argument("--min-per-vibe", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    manifest = create_vibe_splits(
        raw_root=args.raw_root,
        output_dir=args.output_dir,
        train_ratio=args.train_ratio,
        val_ratio=args.val_ratio,
        min_per_vibe=args.min_per_vibe,
        seed=args.seed,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
