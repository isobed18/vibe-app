"""Extract FashionSigLIP embeddings for FASHN item-region crops.

Only fashion/clothing regions are embedded for training. Body/human labels such
as face, hair, arms, hands, legs, and torso remain in metadata but are excluded
from this embedding export.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import torch
import yaml
from PIL import Image, ImageOps
from torch.utils.data import DataLoader, Dataset


DEFAULT_EXCLUDED_LABELS = {
    "background",
    "face",
    "hair",
    "arms",
    "arm",
    "hands",
    "hand",
    "legs",
    "leg",
    "torso",
    "skin",
    "neck",
}


class ItemRegionDataset(Dataset):
    def __init__(self, rows: list[dict], preprocess) -> None:
        self.rows = rows
        self.preprocess = preprocess

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int):
        row = self.rows[index]
        image = ImageOps.exif_transpose(Image.open(row["region_image_path"])).convert("RGB")
        return self.preprocess(image), index


def load_group_allowed_vibes(groups_yaml: Path | None) -> set[str] | None:
    if groups_yaml is None:
        return None
    data = yaml.safe_load(groups_yaml.read_text(encoding="utf-8"))
    allowed: set[str] = set()
    for members in data["groups"].values():
        allowed.update(members)
    return allowed


def is_clothing_label(label: str, excluded_labels: set[str]) -> bool:
    return label.strip().lower().replace("_", "-") not in excluded_labels


def read_split_rows(split_path: Path, allowed_vibes: set[str] | None, excluded_labels: set[str], min_pixel_ratio: float) -> tuple[list[dict], list[dict]]:
    outfits: list[dict] = []
    item_rows: list[dict] = []
    for line in split_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        vibe = row["vibe"]
        if allowed_vibes is not None and vibe not in allowed_vibes:
            continue
        metadata_path = Path(row["metadata_path"])
        if not metadata_path.exists():
            continue
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        outfit_index = len(outfits)
        clothing_items = []
        for item in metadata.get("items", []):
            label = str(item.get("label", ""))
            if not is_clothing_label(label, excluded_labels):
                continue
            if float(item.get("pixel_ratio", 0.0)) < min_pixel_ratio:
                continue
            region_path = Path(item["region_image_path"])
            if not region_path.exists():
                continue
            item_row = {
                "outfit_index": outfit_index,
                "vibe": vibe,
                "label": label,
                "region_image_path": str(region_path),
                "source_image_path": metadata.get("source_image_path"),
                "metadata_path": str(metadata_path),
                "pixel_ratio": float(item.get("pixel_ratio", 0.0)),
                "box": item.get("box"),
            }
            clothing_items.append(len(item_rows))
            item_rows.append(item_row)
        outfits.append(
            {
                "outfit_index": outfit_index,
                "vibe": vibe,
                "source_image_path": metadata.get("source_image_path"),
                "metadata_path": str(metadata_path),
                "whole_foreground_noise_path": metadata.get("whole_foreground_noise_path"),
                "item_indices": clothing_items,
                "num_clothing_items": len(clothing_items),
                "num_all_regions": len(metadata.get("items", [])),
            }
        )
    return outfits, item_rows


def load_model(model_name: str, device: str):
    import open_clip

    model, _, preprocess = open_clip.create_model_and_transforms(model_name)
    return model.to(device).eval(), preprocess


@torch.inference_mode()
def embed_items(model, preprocess, item_rows: list[dict], device: str, batch_size: int, num_workers: int, use_fp16: bool) -> torch.Tensor:
    dataset = ItemRegionDataset(item_rows, preprocess)
    loader = DataLoader(
        dataset,
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=device != "cpu",
        persistent_workers=num_workers > 0,
    )
    embeddings = []
    done = 0
    for images, _indices in loader:
        images = images.to(device)
        if use_fp16 and device != "cpu":
            with torch.autocast(device_type="cuda", dtype=torch.float16):
                features = model.encode_image(images, normalize=True)
        else:
            features = model.encode_image(images, normalize=True)
        embeddings.append(features.float().cpu())
        done += len(images)
        if done % (batch_size * 10) == 0 or done == len(dataset):
            print(f"    items {done}/{len(dataset)} ({done / max(len(dataset), 1):.0%})", flush=True)
    if not embeddings:
        return torch.empty((0, 0), dtype=torch.float32)
    return torch.cat(embeddings, dim=0)


def export_split(
    split: str,
    splits_dir: Path,
    output_dir: Path,
    model,
    preprocess,
    device: str,
    allowed_vibes: set[str] | None,
    excluded_labels: set[str],
    min_pixel_ratio: float,
    min_items: int,
    batch_size: int,
    num_workers: int,
    use_fp16: bool,
) -> dict:
    out_path = output_dir / f"{split}.pt"
    if out_path.exists():
        print(f"[{split}] exists, skipping: {out_path}")
        return {"split": split, "status": "skipped_existing", "path": str(out_path)}

    outfits, item_rows = read_split_rows(splits_dir / f"{split}.jsonl", allowed_vibes, excluded_labels, min_pixel_ratio)
    keep_outfits = [outfit for outfit in outfits if len(outfit["item_indices"]) >= min_items]
    keep_indices = {outfit["outfit_index"] for outfit in keep_outfits}
    item_rows = [row for row in item_rows if row["outfit_index"] in keep_indices]

    old_to_new_outfit = {outfit["outfit_index"]: idx for idx, outfit in enumerate(keep_outfits)}
    for new_idx, outfit in enumerate(keep_outfits):
        outfit["outfit_index"] = new_idx
        outfit["item_indices"] = []

    for new_item_idx, row in enumerate(item_rows):
        new_outfit_idx = old_to_new_outfit[row["outfit_index"]]
        row["outfit_index"] = new_outfit_idx
        keep_outfits[new_outfit_idx]["item_indices"].append(new_item_idx)

    print(f"[{split}] outfits={len(keep_outfits)} items={len(item_rows)} min_items={min_items}")
    started = time.perf_counter()
    item_embeddings = embed_items(model, preprocess, item_rows, device, batch_size, num_workers, use_fp16)
    elapsed = time.perf_counter() - started

    payload = {
        "item_embeddings": item_embeddings,
        "item_rows": item_rows,
        "outfits": keep_outfits,
        "embedding_dim": int(item_embeddings.shape[1]) if item_embeddings.ndim == 2 and item_embeddings.numel() else 0,
        "num_items": len(item_rows),
        "num_outfits": len(keep_outfits),
        "split": split,
        "excluded_labels": sorted(excluded_labels),
        "min_pixel_ratio": min_pixel_ratio,
        "min_items": min_items,
    }
    torch.save(payload, out_path)
    print(f"[{split}] saved {out_path} in {elapsed:.1f}s ({len(item_rows) / max(elapsed, 1):.2f} items/s)")
    return {"split": split, "path": str(out_path), "num_outfits": len(keep_outfits), "num_items": len(item_rows), "elapsed_sec": round(elapsed, 3)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract embeddings for FASHN clothing item regions.")
    parser.add_argument("--splits-dir", type=Path, default=Path("data/splits/fashn_item_regions_v1"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/embeddings/fashionsiglip_item_regions_v1"))
    parser.add_argument("--groups-yaml", type=Path, default=Path("pipeline/taxonomy/vibe_groups_v2.yaml"))
    parser.add_argument("--model-name", default="hf-hub:Marqo/marqo-fashionSigLIP")
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--num-workers", type=int, default=4)
    parser.add_argument("--min-pixel-ratio", type=float, default=0.001)
    parser.add_argument("--min-items", type=int, default=2)
    parser.add_argument("--exclude-labels", nargs="*", default=sorted(DEFAULT_EXCLUDED_LABELS))
    parser.add_argument("--splits", nargs="+", default=["train", "val", "test"])
    parser.add_argument("--no-fp16", action="store_true")
    args = parser.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    allowed_vibes = load_group_allowed_vibes(args.groups_yaml)
    excluded_labels = {label.lower().replace("_", "-") for label in args.exclude_labels}
    args.output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Device: {device}")
    print(f"Model: {args.model_name}")
    print(f"Excluding non-clothing labels: {sorted(excluded_labels)}")
    model, preprocess = load_model(args.model_name, device)

    summaries = [
        export_split(
            split=split,
            splits_dir=args.splits_dir,
            output_dir=args.output_dir,
            model=model,
            preprocess=preprocess,
            device=device,
            allowed_vibes=allowed_vibes,
            excluded_labels=excluded_labels,
            min_pixel_ratio=args.min_pixel_ratio,
            min_items=args.min_items,
            batch_size=args.batch_size,
            num_workers=args.num_workers,
            use_fp16=not args.no_fp16,
        )
        for split in args.splits
    ]
    meta = {
        "model_name": args.model_name,
        "splits_dir": str(args.splits_dir),
        "groups_yaml": str(args.groups_yaml),
        "excluded_labels": sorted(excluded_labels),
        "min_pixel_ratio": args.min_pixel_ratio,
        "min_items": args.min_items,
        "summaries": summaries,
    }
    (args.output_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
