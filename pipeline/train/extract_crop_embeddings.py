"""Extract item-level embeddings using YOLO-World detection + FashionSigLIP.

For each image:
  1. YOLO-World-v2-S detects fashion items (boxes)
  2. Each item is cropped from the original image
  3. Each crop → FashionSigLIP → 768d embedding
  4. Item embeddings are mean-pooled into a single outfit embedding

This closes the domain gap: FashionSigLIP sees clean single-item crops
(its training domain) instead of noisy full-body outfit photos.

Usage:
    python -m pipeline.train.extract_crop_embeddings
    python -m pipeline.train.extract_crop_embeddings --batch-size 64 --num-workers 4
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import torch
from PIL import Image
from torch.utils.data import DataLoader, Dataset

from pipeline.segmentation.ab_test_detectors import OWL_LABELS


class CropDataset(Dataset):
    """Dataset that returns pre-cropped item images."""

    def __init__(self, crops: list[Image.Image], preprocess):
        self.crops = crops
        self.preprocess = preprocess

    def __len__(self):
        return len(self.crops)

    def __getitem__(self, index):
        return self.preprocess(self.crops[index])


def detect_items_yolo(image_path: str, model, confidence: float = 0.15) -> list[list[int]]:
    try:
        results = model.predict(image_path, conf=confidence, verbose=False)
    except Exception:
        return []
    boxes = []
    if results and results[0].boxes is not None:
        for box_data in results[0].boxes:
            xyxy = [int(v) for v in box_data.xyxy[0].cpu().tolist()]
            if xyxy[2] > xyxy[0] and xyxy[3] > xyxy[1]:
                boxes.append(xyxy)
    return boxes


def crop_items(image: Image.Image, boxes: list[list[int]], min_size: int = 20) -> list[Image.Image]:
    crops = []
    for x1, y1, x2, y2 in boxes:
        if (x2 - x1) < min_size or (y2 - y1) < min_size:
            continue
        crops.append(image.crop((x1, y1, x2, y2)))
    return crops


def read_split(jsonl_path: Path) -> list[dict]:
    rows = []
    for line in jsonl_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if Path(row["image_path"]).exists():
            rows.append(row)
    return rows


@torch.inference_mode()
def embed_crops(crops: list[Image.Image], clip_model, preprocess, device: str, batch_size: int = 64) -> torch.Tensor:
    """Embed a list of crop images, return [N, D] tensor."""
    if not crops:
        return torch.zeros(0)

    dataset = CropDataset(crops, preprocess)
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=False, num_workers=0)

    all_emb = []
    for pixel_values in loader:
        pixel_values = pixel_values.to(device)
        with torch.autocast(device_type="cuda", dtype=torch.float16):
            features = clip_model.encode_image(pixel_values, normalize=True)
        all_emb.append(features.float().cpu())

    return torch.cat(all_emb, dim=0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract item-crop embeddings via YOLO-World + FashionSigLIP.")
    parser.add_argument("--splits-dir", type=Path, default=Path("data/splits/vibe_full_image_v1"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/embeddings/fashionsiglip_crops_v1"))
    parser.add_argument("--clip-model-name", default="hf-hub:Marqo/marqo-fashionSigLIP")
    parser.add_argument("--yolo-model", default="yolov8s-worldv2.pt")
    parser.add_argument("--confidence", type=float, default=0.15)
    parser.add_argument("--crop-batch-size", type=int, default=64)
    parser.add_argument("--splits", nargs="*", default=["train", "val", "test"])
    parser.add_argument("--pooling", choices=["mean", "max"], default="mean")
    args = parser.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Device: {device}")

    args.output_dir.mkdir(parents=True, exist_ok=True)

    print("Loading YOLO-World...")
    from ultralytics import YOLO
    yolo = YOLO(args.yolo_model)
    yolo.set_classes(OWL_LABELS)

    print("Loading FashionSigLIP...")
    import open_clip
    clip_model, _, preprocess = open_clip.create_model_and_transforms(args.clip_model_name)
    clip_model = clip_model.to(device).eval()

    for split in args.splits:
        out_path = args.output_dir / f"{split}.pt"
        if out_path.exists():
            print(f"[{split}] Already exists, skipping.")
            continue

        jsonl_path = args.splits_dir / f"{split}.jsonl"
        if not jsonl_path.exists():
            print(f"[{split}] No split file, skipping.")
            continue

        rows = read_split(jsonl_path)
        print(f"[{split}] {len(rows)} images.")

        all_embeddings = []
        vibes = []
        paths = []
        n_no_detect = 0
        t0 = time.perf_counter()

        for i, row in enumerate(rows):
            image_path = row["image_path"]
            image = Image.open(image_path).convert("RGB")

            boxes = detect_items_yolo(image_path, yolo, args.confidence)
            crops = crop_items(image, boxes)

            if not crops:
                n_no_detect += 1
                full_emb = embed_crops([image], clip_model, preprocess, device, args.crop_batch_size)
                all_embeddings.append(full_emb.squeeze(0))
            else:
                crop_embs = embed_crops(crops, clip_model, preprocess, device, args.crop_batch_size)
                if args.pooling == "mean":
                    pooled = crop_embs.mean(dim=0)
                else:
                    pooled = crop_embs.max(dim=0).values
                pooled = torch.nn.functional.normalize(pooled, p=2, dim=0)
                all_embeddings.append(pooled)

            vibes.append(row["vibe"])
            paths.append(image_path)

            if (i + 1) % 500 == 0 or (i + 1) == len(rows):
                elapsed = time.perf_counter() - t0
                print(f"    {i+1}/{len(rows)} ({(i+1)/len(rows):.0%}) — {elapsed:.0f}s — {n_no_detect} no-detect fallbacks", flush=True)

        embeddings = torch.stack(all_embeddings, dim=0)
        unique_vibes = sorted(set(vibes))
        vibe_to_idx = {v: i for i, v in enumerate(unique_vibes)}
        vibe_indices = torch.tensor([vibe_to_idx[v] for v in vibes], dtype=torch.long)

        result = {
            "embeddings": embeddings,
            "vibe_indices": vibe_indices,
            "vibes": vibes,
            "paths": paths,
            "vibe_to_idx": vibe_to_idx,
            "idx_to_vibe": {i: v for v, i in vibe_to_idx.items()},
            "embedding_dim": embeddings.shape[1],
            "num_samples": embeddings.shape[0],
            "num_vibes": len(unique_vibes),
            "no_detection_fallbacks": n_no_detect,
        }
        torch.save(result, out_path)
        elapsed = time.perf_counter() - t0
        print(f"[{split}] Done in {elapsed:.1f}s — {result['num_samples']} embeddings, {n_no_detect} fallbacks. Saved to {out_path}")

    meta = {
        "clip_model": args.clip_model_name,
        "yolo_model": args.yolo_model,
        "confidence": args.confidence,
        "pooling": args.pooling,
        "device": device,
    }
    (args.output_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("All done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
