"""Extract image embeddings from a CLIP-family model for all split images.

Saves compact .pt files per split with embeddings, vibe labels, and paths.
Supports resuming — skips splits that already have a .pt file.

Usage:
    python -m pipeline.train.extract_embeddings
    python -m pipeline.train.extract_embeddings --model-name "hf-hub:Marqo/marqo-fashionSigLIP" --batch-size 64
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import torch
import yaml
from PIL import Image
from torch.utils.data import DataLoader, Dataset


class ImagePathDataset(Dataset):
    def __init__(self, rows: list[dict], preprocess):
        self.rows = rows
        self.preprocess = preprocess

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int):
        row = self.rows[index]
        image = Image.open(row["image_path"]).convert("RGB")
        pixel_values = self.preprocess(image)
        return pixel_values, index


def load_model(model_name: str, device: str):
    import open_clip

    model, _, preprocess = open_clip.create_model_and_transforms(model_name)
    model = model.to(device)
    model.eval()
    return model, preprocess


def read_split(jsonl_path: Path) -> list[dict]:
    rows = []
    for line in jsonl_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if Path(row["image_path"]).exists():
            rows.append(row)
    return rows


def load_allowed_vibes(groups_yaml: Path | None) -> set[str] | None:
    if groups_yaml is None:
        return None
    data = yaml.safe_load(groups_yaml.read_text(encoding="utf-8"))
    allowed: set[str] = set()
    for members in data["groups"].values():
        allowed.update(members)
    return allowed


def filter_rows_by_vibe(rows: list[dict], allowed_vibes: set[str] | None) -> tuple[list[dict], dict[str, int]]:
    if allowed_vibes is None:
        return rows, {}

    filtered = []
    dropped: dict[str, int] = {}
    for row in rows:
        vibe = row["vibe"]
        if vibe in allowed_vibes:
            filtered.append(row)
        else:
            dropped[vibe] = dropped.get(vibe, 0) + 1
    return filtered, dropped


@torch.inference_mode()
def extract_split(
    model,
    preprocess,
    rows: list[dict],
    device: str,
    batch_size: int,
    num_workers: int,
    use_fp16: bool = True,
) -> dict:
    dataset = ImagePathDataset(rows, preprocess)
    loader = DataLoader(
        dataset,
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=device != "cpu",
        persistent_workers=num_workers > 0,
    )

    all_embeddings = []
    vibes = []
    paths = []
    n_done = 0

    for pixel_values, indices in loader:
        pixel_values = pixel_values.to(device)
        if use_fp16 and device != "cpu":
            with torch.autocast(device_type="cuda", dtype=torch.float16):
                features = model.encode_image(pixel_values, normalize=True)
        else:
            features = model.encode_image(pixel_values, normalize=True)
        all_embeddings.append(features.float().cpu())

        for idx in indices:
            row = rows[int(idx)]
            vibes.append(row["vibe"])
            paths.append(row["image_path"])

        n_done += len(indices)
        if n_done % (batch_size * 10) == 0 or n_done == len(rows):
            print(f"    {n_done}/{len(rows)} ({n_done/len(rows):.0%})", flush=True)

    embeddings = torch.cat(all_embeddings, dim=0)

    unique_vibes = sorted(set(vibes))
    vibe_to_idx = {v: i for i, v in enumerate(unique_vibes)}
    vibe_indices = torch.tensor([vibe_to_idx[v] for v in vibes], dtype=torch.long)

    return {
        "embeddings": embeddings,
        "vibe_indices": vibe_indices,
        "vibes": vibes,
        "paths": paths,
        "vibe_to_idx": vibe_to_idx,
        "idx_to_vibe": {i: v for v, i in vibe_to_idx.items()},
        "embedding_dim": embeddings.shape[1],
        "num_samples": embeddings.shape[0],
        "num_vibes": len(unique_vibes),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract CLIP embeddings for vibe classification.")
    parser.add_argument("--splits-dir", type=Path, default=Path("data/splits/vibe_full_image_v1"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/embeddings/fashionsiglip_v1"))
    parser.add_argument("--model-name", default="hf-hub:Marqo/marqo-fashionSigLIP")
    parser.add_argument("--groups-yaml", type=Path, default=None, help="Optional vibe groups file. When set, only member vibes are extracted.")
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--num-workers", type=int, default=4)
    parser.add_argument("--no-fp16", action="store_true")
    parser.add_argument("--splits", nargs="*", default=["train", "val", "test"])
    args = parser.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Device: {device}")
    print(f"Model: {args.model_name}")
    allowed_vibes = load_allowed_vibes(args.groups_yaml)
    if allowed_vibes is not None:
        print(f"Filtering extraction to {len(allowed_vibes)} vibes from {args.groups_yaml}")

    model = None
    preprocess = None
    args.output_dir.mkdir(parents=True, exist_ok=True)
    dropped_by_split = {}

    for split in args.splits:
        out_path = args.output_dir / f"{split}.pt"
        if out_path.exists():
            print(f"[{split}] Already exists at {out_path}, skipping.")
            continue

        jsonl_path = args.splits_dir / f"{split}.jsonl"
        if not jsonl_path.exists():
            print(f"[{split}] No split file at {jsonl_path}, skipping.")
            continue

        if model is None:
            print("Loading model...")
            model, preprocess = load_model(args.model_name, device)
            print("Model loaded.")

        rows = read_split(jsonl_path)
        rows, dropped = filter_rows_by_vibe(rows, allowed_vibes)
        dropped_by_split[split] = dropped
        print(f"[{split}] {len(rows)} images found after filtering. Dropped {sum(dropped.values())}.")

        t0 = time.perf_counter()
        result = extract_split(model, preprocess, rows, device, args.batch_size, args.num_workers, use_fp16=not args.no_fp16)
        elapsed = time.perf_counter() - t0

        torch.save(result, out_path)
        print(f"[{split}] Done in {elapsed:.1f}s — {result['num_samples']} embeddings, {result['num_vibes']} vibes, dim={result['embedding_dim']}. Saved to {out_path}")

    meta = {
        "model_name": args.model_name,
        "splits_dir": str(args.splits_dir),
        "groups_yaml": str(args.groups_yaml) if args.groups_yaml else None,
        "dropped_by_split": dropped_by_split,
        "device": device,
    }
    (args.output_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("All done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
