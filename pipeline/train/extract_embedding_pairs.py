from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import torch
from PIL import Image


LABEL_COMPATIBLE = "compatible"
LABEL_NON_COMPATIBLE = "non_compatible"


def load_openclip_model(model_name: str, device: str):
    import open_clip

    model, _, preprocess = open_clip.create_model_and_transforms(model_name)
    tokenizer = open_clip.get_tokenizer(model_name)
    model = model.to(device)
    model.eval()
    return model, preprocess, tokenizer


def embed_text(model, tokenizer, text: str, device: str) -> list[float]:
    tokens = tokenizer([text]).to(device)
    with torch.no_grad():
        features = model.encode_text(tokens, normalize=True)
    return features[0].detach().cpu().float().tolist()


def embed_image(model, preprocess, image_path: Path, device: str) -> list[float]:
    image = preprocess(Image.open(image_path).convert("RGB")).unsqueeze(0).to(device)
    with torch.no_grad():
        features = model.encode_image(image, normalize=True)
    return features[0].detach().cpu().float().tolist()


def read_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def vibe_prompt(vibe: str) -> str:
    return f"a fashion outfit in the {vibe.replace('_', ' ')} style"


def extract_pairs(
    dataset_dir: Path,
    split: str,
    output_path: Path,
    model_name: str,
    seed: int = 42,
    max_rows: int | None = None,
) -> dict:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model, preprocess, tokenizer = load_openclip_model(model_name, device)
    rows = read_jsonl(dataset_dir / f"{split}.jsonl")
    if max_rows:
        rows = rows[:max_rows]

    vibes = sorted({row["vibe"] for row in rows})
    text_embeddings = {
        vibe: embed_text(model, tokenizer, vibe_prompt(vibe), device)
        for vibe in vibes
    }
    rng = random.Random(seed)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    count = 0

    with output_path.open("w", encoding="utf-8") as handle:
        for row in rows:
            image_path = dataset_dir / row["image_path"]
            image_embedding = embed_image(model, preprocess, image_path, device)
            positive_vibe = row["vibe"]
            positive = {
                "image_path": row["image_path"],
                "requested_vibe": positive_vibe,
                "true_vibe": positive_vibe,
                "label": LABEL_COMPATIBLE,
                "image_embedding": image_embedding,
                "vibe_embedding": text_embeddings[positive_vibe],
            }
            handle.write(json.dumps(positive) + "\n")
            count += 1

            negative_choices = [vibe for vibe in vibes if vibe != positive_vibe]
            if negative_choices:
                negative_vibe = rng.choice(negative_choices)
                negative = {
                    "image_path": row["image_path"],
                    "requested_vibe": negative_vibe,
                    "true_vibe": positive_vibe,
                    "label": LABEL_NON_COMPATIBLE,
                    "image_embedding": image_embedding,
                    "vibe_embedding": text_embeddings[negative_vibe],
                }
                handle.write(json.dumps(negative) + "\n")
                count += 1

    return {
        "status": "completed",
        "device": device,
        "model_name": model_name,
        "rows_in": len(rows),
        "pairs_out": count,
        "output_path": str(output_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-dir", type=Path, default=Path("dataset/vibe_v1"))
    parser.add_argument("--split", default="train")
    parser.add_argument("--output", type=Path, default=Path("dataset/vibe_v1/train_pairs.jsonl"))
    parser.add_argument("--model-name", default="hf-hub:Marqo/marqo-fashionCLIP")
    parser.add_argument("--max-rows", type=int)
    args = parser.parse_args()

    result = extract_pairs(
        dataset_dir=args.dataset_dir,
        split=args.split,
        output_path=args.output,
        model_name=args.model_name,
        max_rows=args.max_rows,
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

