from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from pipeline.segmentation.sam2_mask_preview import create_sam2_mask_preview
from pipeline.segmentation.zero_shot_item_boxes import DEFAULT_LABELS
from pipeline.vlm.segmentation_item_preview import (
    annotate_segmented_items,
    create_crop_sheet,
    normalize_vlm_items,
)


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def image_candidates(root: Path, vibes: list[str], limit_per_vibe: int, seed: int) -> list[tuple[str, Path]]:
    rng = random.Random(seed)
    selected: list[tuple[str, Path]] = []
    for vibe in vibes:
        vibe_dir = root / vibe
        if not vibe_dir.exists():
            continue
        images = [path for path in vibe_dir.rglob("*") if path.suffix.lower() in IMAGE_EXTENSIONS]
        rng.shuffle(images)
        selected.extend((vibe, path) for path in images[:limit_per_vibe])
    return selected


def merge_items(segmentation: dict, vlm_result: dict) -> dict:
    detections = segmentation.get("detections", [])
    items_by_id = {int(item["id"]): item for item in vlm_result.get("items", []) if "id" in item}
    merged_items = []
    for idx, detection in enumerate(detections):
        vlm_item = items_by_id.get(
            idx,
            {
                "id": idx,
                "visible": False,
                "vlm_label": "",
                "category": "unknown",
                "description": "",
            },
        )
        merged_items.append(
            {
                "id": idx,
                "visible": bool(vlm_item.get("visible", True)),
                "detector_label": detection.get("label"),
                "vlm_label": vlm_item.get("vlm_label") or "",
                "category": vlm_item.get("category") or "unknown",
                "description": vlm_item.get("description") or "",
                "box": detection.get("box"),
                "detector_score": detection.get("score"),
                "crop_path": detection.get("crop_path"),
            }
        )
    return {
        "image_type": vlm_result.get("image_type"),
        "gender_presentation": vlm_result.get("gender_presentation"),
        "overall_style_phrase": vlm_result.get("overall_style_phrase"),
        "items": merged_items,
        "missing_visible_items": vlm_result.get("missing_visible_items") or [],
        "notes": vlm_result.get("notes", ""),
    }


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def process_image(
    vibe: str,
    image_path: Path,
    output_dir: Path,
    model: str,
    box_threshold: float,
    sam_model_name: str,
    skip_existing: bool,
    save_preview: bool,
) -> dict:
    item_dir = output_dir / vibe / image_path.stem
    segmentation_dir = item_dir / "segmentation"
    vlm_dir = item_dir / "vlm"
    merged_dir = item_dir / "merged"
    preview_dir = item_dir / "preview"

    raw_segmentation_json = segmentation_dir / f"{image_path.stem}_sam2_masks.json"
    crop_sheet_path = vlm_dir / "crop_sheet.jpg"
    vlm_json = vlm_dir / "vlm_items.json"
    merged_json = merged_dir / "items_merged.json"
    preview_path = preview_dir / "vlm_items_preview.jpg"

    if skip_existing and merged_json.exists():
        return {
            "vibe": vibe,
            "image_path": str(image_path),
            "status": "skipped_existing",
            "merged_json": str(merged_json),
        }

    if raw_segmentation_json.exists():
        segmentation = json.loads(raw_segmentation_json.read_text(encoding="utf-8"))
    else:
        segmentation = create_sam2_mask_preview(
            image_path=image_path,
            output_dir=segmentation_dir,
            labels=DEFAULT_LABELS,
            box_model_name="google/owlv2-base-patch16-ensemble",
            sam_model_name=sam_model_name,
            box_threshold=box_threshold,
            max_box_area_ratio=0.82,
            nms_iou_threshold=0.78,
            alpha=0.55,
        )

    create_crop_sheet(image_path, segmentation, crop_sheet_path)

    vlm_result = annotate_segmented_items(
        image_path=image_path,
        segmentation=segmentation,
        model=model,
        host=None,
        crop_sheet_path=crop_sheet_path,
    )
    vlm_result = normalize_vlm_items(segmentation, vlm_result)
    write_json(vlm_json, vlm_result)

    merged = {
        "vibe": vibe,
        "image_path": str(image_path),
        "segmentation_raw_json": str(raw_segmentation_json),
        "crop_sheet_path": str(crop_sheet_path),
        "vlm_json": str(vlm_json),
        "preview_path": str(preview_path) if save_preview else None,
        "data": merge_items(segmentation, vlm_result),
    }
    write_json(merged_json, merged)
    if save_preview:
        from pipeline.vlm.segmentation_item_preview import draw_vlm_preview

        draw_vlm_preview(image_path, segmentation, vlm_result, preview_path)

    return {
        "vibe": vibe,
        "image_path": str(image_path),
        "status": "ok",
        "segmentation_raw_json": str(raw_segmentation_json),
        "crop_sheet_path": str(crop_sheet_path),
        "vlm_json": str(vlm_json),
        "merged_json": str(merged_json),
        "preview_path": str(preview_path) if save_preview else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch SAM2 segmentation + VLM item description pipeline.")
    parser.add_argument("--root", type=Path, default=Path("data/raw"))
    parser.add_argument("--vibes", nargs="+", required=True)
    parser.add_argument("--limit-per-vibe", type=int, default=2)
    parser.add_argument("--output-dir", type=Path, default=Path("data/item_pipeline"))
    parser.add_argument("--model", default="qwen2.5vl:7b")
    parser.add_argument("--box-threshold", type=float, default=0.12)
    parser.add_argument("--sam-model-name", default="sam2.1_t.pt")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--skip-existing", action="store_true")
    parser.add_argument("--save-preview", action="store_true", help="Save bbox + VLM overlay images for visual QA.")
    args = parser.parse_args()

    results = []
    for vibe, image_path in image_candidates(args.root, args.vibes, args.limit_per_vibe, args.seed):
        try:
            result = process_image(
                vibe=vibe,
                image_path=image_path,
                output_dir=args.output_dir,
                model=args.model,
                box_threshold=args.box_threshold,
                sam_model_name=args.sam_model_name,
                skip_existing=args.skip_existing,
                save_preview=args.save_preview,
            )
        except Exception as exc:
            result = {
                "vibe": vibe,
                "image_path": str(image_path),
                "status": "failed",
                "error": str(exc),
            }
        print(json.dumps(result, ensure_ascii=False), flush=True)
        results.append(result)

    summary = {
        "seen": len(results),
        "ok": sum(1 for item in results if item["status"] == "ok"),
        "skipped_existing": sum(1 for item in results if item["status"] == "skipped_existing"),
        "failed": sum(1 for item in results if item["status"] == "failed"),
    }
    write_json(args.output_dir / "last_run_summary.json", {"summary": summary, "results": results})
    print(json.dumps({"summary": summary}, ensure_ascii=False, indent=2))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
