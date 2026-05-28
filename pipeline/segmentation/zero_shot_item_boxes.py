from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
from PIL import Image
from transformers import Owlv2ForObjectDetection, Owlv2Processor


DEFAULT_LABELS = [
    "shirt",
    "t-shirt",
    "polo shirt",
    "sweater",
    "cardigan",
    "blazer",
    "jacket",
    "coat",
    "trousers",
    "pants",
    "jeans",
    "skirt",
    "dress",
    "shorts",
    "loafers",
    "sneakers",
    "boots",
    "heels",
    "handbag",
    "belt",
    "sunglasses",
    "scarf",
    "hat",
]


def detect_item_boxes(
    image_path: Path,
    output_dir: Path,
    labels: list[str],
    model_name: str,
    threshold: float,
) -> dict:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = Owlv2Processor.from_pretrained(model_name)
    model = Owlv2ForObjectDetection.from_pretrained(model_name).to(device)
    image = Image.open(image_path).convert("RGB")
    prompts = [[f"a photo of {label}" for label in labels]]
    inputs = processor(text=prompts, images=image, return_tensors="pt").to(device)

    with torch.no_grad():
        outputs = model(**inputs)

    target_sizes = torch.tensor([(image.height, image.width)], device=device)
    if hasattr(processor, "post_process_object_detection"):
        results = processor.post_process_object_detection(
            outputs=outputs,
            target_sizes=target_sizes,
            threshold=threshold,
        )[0]
    else:
        results = processor.post_process_grounded_object_detection(
            outputs=outputs,
            target_sizes=target_sizes,
            threshold=threshold,
            text_labels=prompts,
        )[0]

    output_dir.mkdir(parents=True, exist_ok=True)
    crops_dir = output_dir / "crops"
    crops_dir.mkdir(exist_ok=True)
    detections = []
    result_labels = results.get("labels")
    result_text_labels = results.get("text_labels")
    for idx, (box, score) in enumerate(zip(results["boxes"], results["scores"], strict=False)):
        x1, y1, x2, y2 = [int(v) for v in box.detach().cpu().tolist()]
        if result_text_labels is not None:
            item_label = str(result_text_labels[idx]).replace("a photo of ", "")
        elif result_labels is not None:
            item_label = labels[int(result_labels[idx])]
        else:
            item_label = "unknown"
        crop_path = crops_dir / f"{image_path.stem}_{idx:03d}_{item_label.replace(' ', '_')}.jpg"
        image.crop((x1, y1, x2, y2)).save(crop_path, quality=92)
        detections.append(
            {
                "label": item_label,
                "score": float(score.detach().cpu()),
                "box": [x1, y1, x2, y2],
                "crop_path": str(crop_path),
            }
        )

    result = {
        "image_path": str(image_path),
        "model_name": model_name,
        "device": device,
        "threshold": threshold,
        "detections": detections,
    }
    (output_dir / f"{image_path.stem}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("data/segmentation_probe"))
    parser.add_argument("--model-name", default="google/owlv2-base-patch16-ensemble")
    parser.add_argument("--threshold", type=float, default=0.12)
    parser.add_argument("--labels", nargs="*", default=DEFAULT_LABELS)
    args = parser.parse_args()

    print(
        json.dumps(
            detect_item_boxes(
                image_path=args.image,
                output_dir=args.output_dir,
                labels=args.labels,
                model_name=args.model_name,
                threshold=args.threshold,
            ),
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
