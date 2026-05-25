from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from ultralytics import SAM

from pipeline.segmentation.zero_shot_item_boxes import DEFAULT_LABELS, detect_item_boxes


DEFAULT_COLORS = [
    (42, 157, 143),
    (231, 111, 81),
    (233, 196, 106),
    (38, 70, 83),
    (244, 162, 97),
    (93, 95, 239),
    (214, 40, 40),
    (46, 196, 182),
]


def _area(box: list[int]) -> int:
    x1, y1, x2, y2 = box
    return max(0, x2 - x1) * max(0, y2 - y1)


def _iou(box_a: list[int], box_b: list[int]) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    intersection = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    union = _area(box_a) + _area(box_b) - intersection
    return intersection / union if union > 0 else 0.0


def _overlap_of_smaller(box_a: list[int], box_b: list[int]) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    intersection = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    smaller = min(_area(box_a), _area(box_b))
    return intersection / smaller if smaller > 0 else 0.0


def _labels_can_suppress(label_a: str, label_b: str) -> bool:
    if label_a == label_b:
        return True
    groups = [
        {"shirt", "t-shirt", "polo shirt", "upper-clothes"},
        {"pants", "trousers", "jeans", "shorts"},
        {"sneakers", "boots", "heels", "loafers"},
    ]
    return any(label_a in group and label_b in group for group in groups)


def _clean_detections(
    detections: list[dict],
    image_size: tuple[int, int],
    max_box_area_ratio: float,
    nms_iou_threshold: float,
) -> list[dict]:
    width, height = image_size
    image_area = width * height
    cleaned = []
    for detection in detections:
        x1, y1, x2, y2 = detection["box"]
        box = [
            max(0, min(width - 1, x1)),
            max(0, min(height - 1, y1)),
            max(0, min(width - 1, x2)),
            max(0, min(height - 1, y2)),
        ]
        if _area(box) <= 0:
            continue
        if _area(box) / image_area > max_box_area_ratio:
            continue
        cleaned.append({**detection, "box": box})

    kept: list[dict] = []
    for detection in sorted(cleaned, key=lambda item: item["score"], reverse=True):
        duplicate = False
        for other in kept:
            same_family = _labels_can_suppress(detection["label"], other["label"])
            too_overlapped = _iou(detection["box"], other["box"]) >= nms_iou_threshold
            contained = _overlap_of_smaller(detection["box"], other["box"]) >= 0.88
            if too_overlapped or (same_family and contained):
                duplicate = True
                break
        if not duplicate:
            kept.append(detection)
    return kept


def _random_image(root: Path, vibe: str | None) -> Path:
    search_root = root / vibe if vibe else root
    candidates = list(search_root.rglob("*.jpg")) + list(search_root.rglob("*.jpeg")) + list(search_root.rglob("*.png"))
    if not candidates:
        raise FileNotFoundError(f"No image files found under {search_root}")
    return random.choice(candidates)


def _draw_boxed(image: Image.Image, detections: list[dict]) -> Image.Image:
    boxed = image.copy()
    draw = ImageDraw.Draw(boxed)
    for idx, detection in enumerate(detections):
        color = DEFAULT_COLORS[idx % len(DEFAULT_COLORS)]
        box = detection["box"]
        label = f"{detection['label']} {detection['score']:.2f}"
        draw.rectangle(box, outline=color, width=4)
        draw.rectangle((box[0], max(0, box[1] - 18), box[0] + max(90, len(label) * 7), box[1]), fill=color)
        draw.text((box[0] + 3, max(0, box[1] - 17)), label, fill=(255, 255, 255))
    return boxed


def _overlay_masks(image: Image.Image, masks: np.ndarray, detections: list[dict], alpha: float) -> Image.Image:
    base = np.array(image.convert("RGB"), dtype=np.float32)
    overlay = base.copy()
    for idx, mask in enumerate(masks):
        color = np.array(DEFAULT_COLORS[idx % len(DEFAULT_COLORS)], dtype=np.float32)
        mask_bool = mask.astype(bool)
        overlay[mask_bool] = overlay[mask_bool] * (1.0 - alpha) + color * alpha

    result = Image.fromarray(np.clip(overlay, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(result)
    for idx, detection in enumerate(detections):
        color = DEFAULT_COLORS[idx % len(DEFAULT_COLORS)]
        box = detection["box"]
        label = detection["label"]
        draw.rectangle(box, outline=color, width=3)
        draw.text((box[0] + 3, box[1] + 3), label, fill=(255, 255, 255))
    return result


def create_sam2_mask_preview(
    image_path: Path,
    output_dir: Path,
    labels: list[str],
    box_model_name: str,
    sam_model_name: str,
    box_threshold: float,
    max_box_area_ratio: float,
    nms_iou_threshold: float,
    alpha: float,
) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    boxes_dir = output_dir / "owlv2_boxes"
    box_result = detect_item_boxes(
        image_path=image_path,
        output_dir=boxes_dir,
        labels=labels,
        model_name=box_model_name,
        threshold=box_threshold,
    )
    image = Image.open(image_path).convert("RGB")
    detections = _clean_detections(
        box_result["detections"],
        image.size,
        max_box_area_ratio=max_box_area_ratio,
        nms_iou_threshold=nms_iou_threshold,
    )
    if not detections:
        raise RuntimeError("OWLv2 did not return usable boxes; lower --box-threshold or raise --max-box-area-ratio.")

    bboxes = [detection["box"] for detection in detections]
    model = SAM(sam_model_name)
    results = model(str(image_path), bboxes=bboxes, verbose=False)
    masks_tensor = results[0].masks.data if results and results[0].masks is not None else None
    if masks_tensor is None:
        raise RuntimeError("SAM2 did not return masks for the detected boxes.")
    masks = masks_tensor.detach().cpu().numpy()

    boxed_path = output_dir / f"{image_path.stem}_owlv2_boxes.jpg"
    mask_path = output_dir / f"{image_path.stem}_sam2_masks.jpg"
    raw_mask_path = output_dir / f"{image_path.stem}_sam2_masks.npy"
    json_path = output_dir / f"{image_path.stem}_sam2_masks.json"

    _draw_boxed(image, detections).save(boxed_path, quality=92)
    _overlay_masks(image, masks, detections, alpha=alpha).save(mask_path, quality=92)
    np.save(raw_mask_path, masks.astype(np.uint8))

    payload = {
        "image_path": str(image_path),
        "box_model_name": box_model_name,
        "sam_model_name": sam_model_name,
        "box_threshold": box_threshold,
        "max_box_area_ratio": max_box_area_ratio,
        "nms_iou_threshold": nms_iou_threshold,
        "num_detections": len(detections),
        "detections": detections,
        "boxed_preview": str(boxed_path),
        "mask_preview": str(mask_path),
        "raw_masks": str(raw_mask_path),
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Create OWLv2 box + SAM2 mask previews for fashion images.")
    parser.add_argument("--image", type=Path)
    parser.add_argument("--root", type=Path, default=Path("data/raw"))
    parser.add_argument("--vibe", help="Pick a random image from this vibe folder when --image is omitted.")
    parser.add_argument("--output-dir", type=Path, default=Path("data/mask_preview"))
    parser.add_argument("--box-model-name", default="google/owlv2-base-patch16-ensemble")
    parser.add_argument("--sam-model-name", default="sam2.1_t.pt")
    parser.add_argument("--box-threshold", type=float, default=0.12)
    parser.add_argument("--max-box-area-ratio", type=float, default=0.82)
    parser.add_argument("--nms-iou-threshold", type=float, default=0.78)
    parser.add_argument("--alpha", type=float, default=0.55)
    parser.add_argument("--labels", nargs="*", default=DEFAULT_LABELS)
    args = parser.parse_args()

    image_path = args.image or _random_image(args.root, args.vibe)
    result = create_sam2_mask_preview(
        image_path=image_path,
        output_dir=args.output_dir,
        labels=args.labels,
        box_model_name=args.box_model_name,
        sam_model_name=args.sam_model_name,
        box_threshold=args.box_threshold,
        max_box_area_ratio=args.max_box_area_ratio,
        nms_iou_threshold=args.nms_iou_threshold,
        alpha=args.alpha,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
