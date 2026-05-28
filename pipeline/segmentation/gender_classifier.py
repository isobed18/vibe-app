"""Gender classification for outfit images using CLIP zero-shot.

Works on full-body outfit photos without requiring a visible face.
Uses CLIP text-image similarity to classify gender presentation.

Usage:
    python -m pipeline.segmentation.gender_classifier --image data/raw/old_money/abc.jpg
    python -m pipeline.segmentation.gender_classifier --root data/raw --vibes old_money --limit 50 --save-db
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
from PIL import Image

from pipeline.paths import IMAGE_EXTENSIONS, collect_images


GENDER_PROMPTS = {
    "male": [
        "a photo of a man wearing an outfit",
        "menswear outfit photo",
        "male fashion outfit",
    ],
    "female": [
        "a photo of a woman wearing an outfit",
        "womenswear outfit photo",
        "female fashion outfit",
    ],
}


class GenderClassifier:
    def __init__(self, model_name: str = "openai/clip-vit-base-patch32") -> None:
        from transformers import CLIPModel, CLIPProcessor

        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.processor = CLIPProcessor.from_pretrained(model_name)
        self.model = CLIPModel.from_pretrained(model_name).to(self.device)
        self.model.eval()
        self._text_embeddings = self._encode_prompts()

    def _encode_prompts(self) -> dict[str, torch.Tensor]:
        embeddings = {}
        for gender, prompts in GENDER_PROMPTS.items():
            inputs = self.processor(text=prompts, return_tensors="pt", padding=True).to(self.device)
            with torch.inference_mode():
                text_features = self.model.get_text_features(**inputs)
                text_features = text_features / text_features.norm(dim=-1, keepdim=True)
            embeddings[gender] = text_features.mean(dim=0, keepdim=True)
        return embeddings

    def classify(self, image_path: Path) -> dict:
        image = Image.open(image_path).convert("RGB")
        inputs = self.processor(images=image, return_tensors="pt").to(self.device)

        with torch.inference_mode():
            image_features = self.model.get_image_features(**inputs)
            image_features = image_features / image_features.norm(dim=-1, keepdim=True)

        scores = {}
        for gender, text_emb in self._text_embeddings.items():
            similarity = (image_features @ text_emb.T).squeeze().item()
            scores[gender] = round(similarity, 4)

        prediction = max(scores, key=scores.get)  # type: ignore[arg-type]
        confidence = scores[prediction]
        margin = abs(scores["male"] - scores["female"])

        return {
            "prediction": prediction,
            "confidence": confidence,
            "margin": round(margin, 4),
            "ambiguous": margin < 0.02,
            "scores": scores,
        }

    def classify_batch(self, image_paths: list[Path]) -> list[dict]:
        results = []
        for path in image_paths:
            try:
                result = self.classify(path)
                result["image_path"] = str(path)
                results.append(result)
            except Exception as exc:
                results.append({"image_path": str(path), "error": str(exc)})
        return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Classify gender presentation in outfit photos.")
    parser.add_argument("--image", type=Path, help="Single image to classify.")
    parser.add_argument("--root", type=Path, default=Path("data/raw"))
    parser.add_argument("--vibes", nargs="*")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--model", default="openai/clip-vit-base-patch32")
    parser.add_argument("--output", type=Path, default=Path("data/gender_classification.jsonl"))
    parser.add_argument("--save-db", action="store_true", help="Write gender_presentation back to scraper.db.")
    parser.add_argument("--db", type=Path, default=Path("data/scraper.db"))
    args = parser.parse_args()

    classifier = GenderClassifier(model_name=args.model)

    if args.image:
        result = classifier.classify(args.image)
        result["image_path"] = str(args.image)
        print(json.dumps(result, indent=2))
        return 0

    items = collect_images(args.root, args.vibes)
    if args.limit > 0:
        items = items[: args.limit]

    conn = None
    if args.save_db:
        from pipeline.scraper.db import connect
        conn = connect(args.db)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    summary = {"total": 0, "male": 0, "female": 0, "ambiguous": 0, "errors": 0}

    with args.output.open("w", encoding="utf-8") as f:
        for vibe, image_path in items:
            try:
                result = classifier.classify(image_path)
                result["image_path"] = str(image_path)
                result["vibe"] = vibe
                summary["total"] += 1
                if result["ambiguous"]:
                    summary["ambiguous"] += 1
                else:
                    summary[result["prediction"]] += 1

                if conn:
                    conn.execute(
                        "UPDATE images SET gender_presentation = ? WHERE local_path = ?",
                        (result["prediction"] if not result["ambiguous"] else "ambiguous", str(image_path)),
                    )
            except Exception as exc:
                result = {"image_path": str(image_path), "vibe": vibe, "error": str(exc)}
                summary["errors"] += 1

            f.write(json.dumps(result, ensure_ascii=False) + "\n")

    if conn:
        conn.commit()

    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
