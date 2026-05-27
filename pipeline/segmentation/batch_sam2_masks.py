from __future__ import annotations

import argparse
import json
import logging
import random
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from transformers import Owlv2ForObjectDetection, Owlv2Processor
from ultralytics import SAM

from pipeline.paths import IMAGE_EXTENSIONS
from pipeline.segmentation.sam2_mask_preview import _clean_detections, _draw_boxed, _overlay_masks
from pipeline.segmentation.zero_shot_item_boxes import DEFAULT_LABELS

logger = logging.getLogger(__name__)


class BatchSegmenter:
    def __init__(
        self,
        labels: list[str],
        box_model_name: str,
        sam_model_name: str,
        box_threshold: float,
        max_box_area_ratio: float,
        nms_iou_threshold: float,
        alpha: float,
        local_files_only: bool,
        save_crops: bool,
    ) -> None:
        self.labels = labels
        self.box_model_name = box_model_name
        self.sam_model_name = sam_model_name
        self.box_threshold = box_threshold
        self.max_box_area_ratio = max_box_area_ratio
        self.nms_iou_threshold = nms_iou_threshold
        self.alpha = alpha
        self.save_crops = save_crops
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.processor = Owlv2Processor.from_pretrained(
            box_model_name,
            local_files_only=local_files_only,
        )
        self.box_model = Owlv2ForObjectDetection.from_pretrained(
            box_model_name,
            local_files_only=local_files_only,
        ).to(self.device)
        self.box_model.eval()
        self.sam_model = SAM(sam_model_name)

    def detect_boxes(self, image_path: Path, boxes_dir: Path) -> dict:
        image = Image.open(image_path).convert("RGB")
        prompts = [[f"a photo of {label}" for label in self.labels]]
        inputs = self.processor(text=prompts, images=image, return_tensors="pt").to(self.device)

        with torch.inference_mode():
            outputs = self.box_model(**inputs)

        target_sizes = torch.tensor([(image.height, image.width)], device=self.device)
        if hasattr(self.processor, "post_process_object_detection"):
            results = self.processor.post_process_object_detection(
                outputs=outputs,
                target_sizes=target_sizes,
                threshold=self.box_threshold,
            )[0]
        else:
            results = self.processor.post_process_grounded_object_detection(
                outputs=outputs,
                target_sizes=target_sizes,
                threshold=self.box_threshold,
                text_labels=prompts,
            )[0]

        boxes_dir.mkdir(parents=True, exist_ok=True)
        crops_dir = boxes_dir / "crops" if self.save_crops else None
        if crops_dir:
            crops_dir.mkdir(exist_ok=True)
        detections = []
        result_labels = results.get("labels")
        result_text_labels = results.get("text_labels")
        for idx, (box, score) in enumerate(zip(results["boxes"], results["scores"], strict=False)):
            x1, y1, x2, y2 = [int(v) for v in box.detach().cpu().tolist()]
            if result_text_labels is not None:
                item_label = str(result_text_labels[idx]).replace("a photo of ", "")
            elif result_labels is not None:
                item_label = self.labels[int(result_labels[idx])]
            else:
                item_label = "unknown"
            crop_path = None
            if crops_dir:
                crop_path = crops_dir / f"{image_path.stem}_{idx:03d}_{item_label.replace(' ', '_')}.jpg"
                image.crop((x1, y1, x2, y2)).save(crop_path, quality=92)
            detections.append(
                {
                    "label": item_label,
                    "score": float(score.detach().cpu()),
                    "box": [x1, y1, x2, y2],
                    "crop_path": str(crop_path) if crop_path else None,
                }
            )

        result = {
            "image_path": str(image_path),
            "model_name": self.box_model_name,
            "device": self.device,
            "threshold": self.box_threshold,
            "detections": detections,
        }
        (boxes_dir / f"{image_path.stem}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return result

    def segment_one(
        self,
        image_path: Path,
        output_dir: Path,
        save_preview: bool,
        save_raw_masks: bool,
        mask_format: str,
    ) -> dict:
        output_dir.mkdir(parents=True, exist_ok=True)
        json_path = output_dir / f"{image_path.stem}_sam2_masks.json"
        if json_path.exists():
            return {"image_path": str(image_path), "status": "skipped_existing", "json_path": str(json_path)}

        boxes_dir = output_dir / "owlv2_boxes"
        box_result = self.detect_boxes(image_path, boxes_dir)
        image = Image.open(image_path).convert("RGB")
        detections = _clean_detections(
            box_result["detections"],
            image.size,
            max_box_area_ratio=self.max_box_area_ratio,
            nms_iou_threshold=self.nms_iou_threshold,
        )
        if not detections:
            return {"image_path": str(image_path), "status": "no_detections", "json_path": str(json_path)}

        bboxes = [detection["box"] for detection in detections]
        results = self.sam_model(str(image_path), bboxes=bboxes, verbose=False)
        masks_tensor = results[0].masks.data if results and results[0].masks is not None else None
        if masks_tensor is None:
            raise RuntimeError("SAM2 did not return masks for the detected boxes.")
        masks = masks_tensor.detach().cpu().numpy()

        boxed_path = output_dir / f"{image_path.stem}_owlv2_boxes.jpg"
        mask_path = output_dir / f"{image_path.stem}_sam2_masks.jpg"
        raw_mask_path = output_dir / f"{image_path.stem}_sam2_masks.{mask_format}"
        if save_preview:
            _draw_boxed(image, detections).save(boxed_path, quality=92)
            _overlay_masks(image, masks, detections, alpha=self.alpha).save(mask_path, quality=92)
        if save_raw_masks:
            masks_uint8 = masks.astype(np.uint8)
            if mask_format == "npz":
                np.savez_compressed(raw_mask_path, masks=masks_uint8)
            else:
                np.save(raw_mask_path, masks_uint8)

        payload = {
            "image_path": str(image_path),
            "box_model_name": self.box_model_name,
            "sam_model_name": self.sam_model_name,
            "box_threshold": self.box_threshold,
            "max_box_area_ratio": self.max_box_area_ratio,
            "nms_iou_threshold": self.nms_iou_threshold,
            "num_detections": len(detections),
            "detections": detections,
            "boxed_preview": str(boxed_path) if save_preview else None,
            "mask_preview": str(mask_path) if save_preview else None,
            "raw_masks": str(raw_mask_path) if save_raw_masks else None,
        }
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"status": "ok", **payload}


def collect_images(
    root: Path,
    vibes: list[str] | None,
    seed: int,
    allowed_paths: set[str] | None = None,
) -> list[tuple[str, Path]]:
    rng = random.Random(seed)
    vibe_dirs = [root / vibe for vibe in vibes] if vibes else [path for path in root.iterdir() if path.is_dir()]
    items = []
    for vibe_dir in sorted(vibe_dirs):
        if not vibe_dir.exists():
            continue
        images = [path for path in vibe_dir.rglob("*") if path.suffix.lower() in IMAGE_EXTENSIONS]
        if allowed_paths is not None:
            images = [p for p in images if str(p) in allowed_paths]
        rng.shuffle(images)
        items.extend((vibe_dir.name, image_path) for image_path in images)
    rng.shuffle(items)
    return items


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch OWLv2 + SAM2 segmentation without VLM.")
    parser.add_argument("--root", type=Path, default=Path("data/raw"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/item_pipeline/segmentation"))
    parser.add_argument("--vibes", nargs="*")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--shard-index", type=int, default=0)
    parser.add_argument("--num-shards", type=int, default=1)
    parser.add_argument("--box-model-name", default="google/owlv2-base-patch16-ensemble")
    parser.add_argument("--sam-model-name", default="sam2.1_t.pt")
    parser.add_argument("--box-threshold", type=float, default=0.12)
    parser.add_argument("--max-box-area-ratio", type=float, default=0.82)
    parser.add_argument("--nms-iou-threshold", type=float, default=0.78)
    parser.add_argument("--alpha", type=float, default=0.55)
    parser.add_argument("--labels", nargs="*", default=DEFAULT_LABELS)
    parser.add_argument("--allow-download", action="store_true")
    parser.add_argument("--no-preview", action="store_true")
    parser.add_argument("--no-raw-masks", action="store_true")
    parser.add_argument("--save-crops", action="store_true")
    parser.add_argument("--mask-format", choices=["npz", "npy"], default="npz")
    parser.add_argument("--use-db", type=Path, default=None, help="Filter images through scraper DB, skipping rejected ones.")
    args = parser.parse_args()

    if args.num_shards < 1:
        raise ValueError("--num-shards must be >= 1")
    if not 0 <= args.shard_index < args.num_shards:
        raise ValueError("--shard-index must satisfy 0 <= shard_index < num_shards")

    allowed_paths: set[str] | None = None
    if args.use_db:
        from pipeline.scraper.db import connect, non_rejected_local_paths
        conn = connect(args.use_db)
        allowed_paths = non_rejected_local_paths(conn)
        logger.info("DB filter: %d non-rejected paths loaded", len(allowed_paths))

    images = collect_images(args.root, args.vibes, args.seed, allowed_paths=allowed_paths)
    images = [item for idx, item in enumerate(images) if idx % args.num_shards == args.shard_index]
    if args.limit > 0:
        images = images[: args.limit]

    segmenter = BatchSegmenter(
        labels=args.labels,
        box_model_name=args.box_model_name,
        sam_model_name=args.sam_model_name,
        box_threshold=args.box_threshold,
        max_box_area_ratio=args.max_box_area_ratio,
        nms_iou_threshold=args.nms_iou_threshold,
        alpha=args.alpha,
        local_files_only=not args.allow_download,
        save_crops=args.save_crops,
    )

    manifest_path = args.output_dir / f"batch_manifest_shard_{args.shard_index}_of_{args.num_shards}.jsonl"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("a", encoding="utf-8") as manifest:
        for vibe, image_path in images:
            output_dir = args.output_dir / vibe / image_path.stem
            try:
                result = segmenter.segment_one(
                    image_path=image_path,
                    output_dir=output_dir,
                    save_preview=not args.no_preview,
                    save_raw_masks=not args.no_raw_masks,
                    mask_format=args.mask_format,
                )
            except Exception as exc:
                result = {
                    "status": "error",
                    "vibe": vibe,
                    "image_path": str(image_path),
                    "error": str(exc),
                }
            result["vibe"] = vibe
            manifest.write(json.dumps(result, ensure_ascii=False) + "\n")
            manifest.flush()
            print(json.dumps(result, ensure_ascii=False), flush=True)

    print(json.dumps({"status": "done", "count": len(images), "manifest": str(manifest_path)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
