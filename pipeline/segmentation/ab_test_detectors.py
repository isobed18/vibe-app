"""A/B test: compare OWLv2 (current) vs YOLOS-Fashionpedia vs YOLO-World for fashion item detection.

Usage:
    python -m pipeline.segmentation.ab_test_detectors --root data/raw --vibes old_money streetwear --samples 5
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

import torch
from PIL import Image

from pipeline.paths import IMAGE_EXTENSIONS, collect_images

FASHIONPEDIA_LABELS = [
    "shirt, blouse", "top, t-shirt, sweatshirt", "sweater", "cardigan", "jacket",
    "vest", "pants", "shorts", "skirt", "coat", "dress", "jumpsuit",
    "cape", "glasses", "hat", "headband, head covering, hair accessory",
    "tie", "glove", "watch", "belt", "leg warmer", "tights, stockings",
    "sock", "shoe", "bag, wallet", "scarf", "umbrella", "hood", "collar",
    "lapel", "epaulette", "sleeve", "pocket", "neckline", "buckle",
    "zipper", "applique", "bead", "bow", "flower", "fringe", "ribbon",
    "rivet", "ruffle", "sequin", "tassel",
]

OWL_LABELS = [
    "shirt", "t-shirt", "polo shirt", "sweater", "cardigan", "blazer",
    "jacket", "coat", "trousers", "pants", "jeans", "skirt", "dress",
    "shorts", "loafers", "sneakers", "boots", "heels", "handbag",
    "belt", "sunglasses", "scarf", "hat",
]


def test_owlv2(image_path: Path, threshold: float = 0.12) -> dict:
    from transformers import Owlv2ForObjectDetection, Owlv2Processor

    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = Owlv2Processor.from_pretrained("google/owlv2-base-patch16-ensemble")
    model = Owlv2ForObjectDetection.from_pretrained("google/owlv2-base-patch16-ensemble").to(device)
    model.eval()

    image = Image.open(image_path).convert("RGB")
    prompts = [[f"a photo of {label}" for label in OWL_LABELS]]
    inputs = processor(text=prompts, images=image, return_tensors="pt").to(device)

    start = time.perf_counter()
    with torch.inference_mode():
        outputs = model(**inputs)
    elapsed = time.perf_counter() - start

    target_sizes = torch.tensor([(image.height, image.width)], device=device)
    results = processor.post_process_object_detection(outputs=outputs, target_sizes=target_sizes, threshold=threshold)[0]

    detections = []
    for idx, (box, score) in enumerate(zip(results["boxes"], results["scores"], strict=False)):
        label_idx = int(results["labels"][idx])
        detections.append({
            "label": OWL_LABELS[label_idx],
            "score": round(float(score.cpu()), 3),
            "box": [int(v) for v in box.cpu().tolist()],
        })

    return {"model": "owlv2", "time_sec": round(elapsed, 3), "num_detections": len(detections), "detections": detections}


def test_yolos_fashionpedia(image_path: Path, threshold: float = 0.3) -> dict:
    from transformers import AutoImageProcessor, AutoModelForObjectDetection

    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = AutoImageProcessor.from_pretrained("valentinafevu/yolos-fashionpedia")
    model = AutoModelForObjectDetection.from_pretrained("valentinafevu/yolos-fashionpedia").to(device)
    model.eval()

    image = Image.open(image_path).convert("RGB")
    inputs = processor(images=image, return_tensors="pt").to(device)

    start = time.perf_counter()
    with torch.inference_mode():
        outputs = model(**inputs)
    elapsed = time.perf_counter() - start

    target_sizes = torch.tensor([image.size[::-1]], device=device)
    results = processor.post_process_object_detection(outputs, threshold=threshold, target_sizes=target_sizes)[0]

    detections = []
    for score, label_id, box in zip(results["scores"], results["labels"], results["boxes"], strict=False):
        label = model.config.id2label.get(int(label_id), f"class_{label_id}")
        detections.append({
            "label": label,
            "score": round(float(score.cpu()), 3),
            "box": [int(v) for v in box.cpu().tolist()],
        })

    return {"model": "yolos_fashionpedia", "time_sec": round(elapsed, 3), "num_detections": len(detections), "detections": detections}


def test_yolo_world(image_path: Path, confidence: float = 0.12) -> dict:
    from ultralytics import YOLO

    model = YOLO("yolov8s-worldv2.pt")
    model.set_classes(OWL_LABELS)

    start = time.perf_counter()
    results = model.predict(str(image_path), conf=confidence, verbose=False)
    elapsed = time.perf_counter() - start

    detections = []
    if results and results[0].boxes is not None:
        for box_data in results[0].boxes:
            cls_id = int(box_data.cls.cpu())
            detections.append({
                "label": model.names.get(cls_id, f"class_{cls_id}"),
                "score": round(float(box_data.conf.cpu()), 3),
                "box": [int(v) for v in box_data.xyxy[0].cpu().tolist()],
            })

    return {"model": "yolo_world_v2_s", "time_sec": round(elapsed, 3), "num_detections": len(detections), "detections": detections}


RUNNERS = {
    "owlv2": test_owlv2,
    "yolos_fashionpedia": test_yolos_fashionpedia,
    "yolo_world": test_yolo_world,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="A/B test fashion item detectors.")
    parser.add_argument("--root", type=Path, default=Path("data/raw"))
    parser.add_argument("--vibes", nargs="+", default=["old_money", "streetwear"])
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--models", nargs="+", default=list(RUNNERS.keys()), choices=list(RUNNERS.keys()))
    parser.add_argument("--output", type=Path, default=Path("data/ab_test/detector_comparison.json"))
    args = parser.parse_args()

    all_images = collect_images(args.root, args.vibes)
    rng = random.Random(args.seed)
    rng.shuffle(all_images)
    selected = all_images[: args.samples]

    if not selected:
        print("No images found.")
        return 1

    results = []
    for vibe, image_path in selected:
        image_results = {"vibe": vibe, "image_path": str(image_path), "detectors": {}}
        for model_name in args.models:
            try:
                result = RUNNERS[model_name](image_path)
                image_results["detectors"][model_name] = result
                print(f"  {model_name}: {result['num_detections']} detections in {result['time_sec']}s")
            except Exception as exc:
                image_results["detectors"][model_name] = {"model": model_name, "error": str(exc)}
                print(f"  {model_name}: FAILED - {exc}")
        results.append(image_results)

    summary = {
        "samples": len(selected),
        "models": args.models,
        "per_model": {},
    }
    for model_name in args.models:
        times = [r["detectors"][model_name]["time_sec"] for r in results if "time_sec" in r["detectors"].get(model_name, {})]
        counts = [r["detectors"][model_name]["num_detections"] for r in results if "num_detections" in r["detectors"].get(model_name, {})]
        summary["per_model"][model_name] = {
            "avg_time_sec": round(sum(times) / len(times), 3) if times else None,
            "avg_detections": round(sum(counts) / len(counts), 1) if counts else None,
            "total_runs": len(times),
        }

    output = {"summary": summary, "results": results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
