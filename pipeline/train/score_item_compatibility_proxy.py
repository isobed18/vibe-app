from __future__ import annotations

import argparse
import json
from itertools import combinations
from pathlib import Path

import torch
from PIL import Image


def load_openclip_model(model_name: str, device: str):
    import open_clip

    model, _, preprocess = open_clip.create_model_and_transforms(model_name)
    tokenizer = open_clip.get_tokenizer(model_name)
    model = model.to(device)
    model.eval()
    return model, preprocess, tokenizer


def embed_image(model, preprocess, path: Path, device: str) -> torch.Tensor:
    image = preprocess(Image.open(path).convert("RGB")).unsqueeze(0).to(device)
    with torch.no_grad():
        return model.encode_image(image, normalize=True)[0]


def embed_text(model, tokenizer, text: str, device: str) -> torch.Tensor:
    tokens = tokenizer([text]).to(device)
    with torch.no_grad():
        return model.encode_text(tokens, normalize=True)[0]


def cosine(a: torch.Tensor, b: torch.Tensor) -> float:
    return float((a * b).sum().detach().cpu())


def score_crops(crops_dir: Path, vibe: str | None, model_name: str) -> dict:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model, preprocess, tokenizer = load_openclip_model(model_name, device)
    crop_paths = sorted(
        path for path in crops_dir.iterdir()
        if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
    )
    embeddings = [(path, embed_image(model, preprocess, path, device)) for path in crop_paths]
    pair_scores = []
    for (path_a, emb_a), (path_b, emb_b) in combinations(embeddings, 2):
        pair_scores.append(
            {
                "item_a": path_a.name,
                "item_b": path_b.name,
                "cosine": cosine(emb_a, emb_b),
            }
        )

    mean_pair = sum(item["cosine"] for item in pair_scores) / max(len(pair_scores), 1)
    # FashionCLIP item embeddings are not trained as a compatibility score.
    # This maps cohesion into a readable probe score, not a calibrated model output.
    cohesion_score = max(0, min(100, round((mean_pair + 0.1) / 0.7 * 100)))

    result = {
        "model_name": model_name,
        "device": device,
        "crops_dir": str(crops_dir),
        "num_items": len(embeddings),
        "mean_pairwise_cosine": mean_pair,
        "compatibility_proxy_score": cohesion_score,
        "pair_scores": pair_scores,
    }
    if vibe:
        text_emb = embed_text(model, tokenizer, f"a cohesive fashion outfit in {vibe} style", device)
        style_scores = [
            {"item": path.name, "cosine": cosine(emb, text_emb)}
            for path, emb in embeddings
        ]
        mean_style = sum(item["cosine"] for item in style_scores) / max(len(style_scores), 1)
        style_score = max(0, min(100, round((mean_style + 0.05) / 0.45 * 100)))
        result.update(
            {
                "requested_vibe": vibe,
                "mean_item_style_cosine": mean_style,
                "style_proxy_score": style_score,
                "combined_proxy_score": round(0.55 * style_score + 0.45 * cohesion_score),
                "item_style_scores": style_scores,
            }
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--crops-dir", type=Path, required=True)
    parser.add_argument("--vibe")
    parser.add_argument("--model-name", default="hf-hub:Marqo/marqo-fashionCLIP")
    args = parser.parse_args()

    print(json.dumps(score_crops(args.crops_dir, args.vibe, args.model_name), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

