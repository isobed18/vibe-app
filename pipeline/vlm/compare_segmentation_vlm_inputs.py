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
    draw_numbered_boxes,
    draw_vlm_preview,
    normalize_vlm_items,
)


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
INPUT_MODES = ["crop_sheet", "boxed_full", "full_boxed_crop_sheet"]


def collect_images(root: Path, vibes: list[str], limit: int, seed: int) -> list[tuple[str, Path]]:
    rng = random.Random(seed)
    pool = []
    for vibe in vibes:
        vibe_dir = root / vibe
        if not vibe_dir.exists():
            continue
        images = [path for path in vibe_dir.rglob("*") if path.suffix.lower() in IMAGE_EXTENSIONS]
        rng.shuffle(images)
        pool.extend((vibe, image) for image in images)
    rng.shuffle(pool)
    return pool[:limit]


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def process_one(
    vibe: str,
    image_path: Path,
    output_dir: Path,
    model: str,
    box_threshold: float,
    sam_model_name: str,
) -> dict:
    stem_dir = output_dir / vibe / image_path.stem
    seg_dir = stem_dir / "segmentation"
    helper_dir = stem_dir / "helpers"
    modes_dir = stem_dir / "modes"

    segmentation = create_sam2_mask_preview(
        image_path=image_path,
        output_dir=seg_dir,
        labels=DEFAULT_LABELS,
        box_model_name="google/owlv2-base-patch16-ensemble",
        sam_model_name=sam_model_name,
        box_threshold=box_threshold,
        max_box_area_ratio=0.82,
        nms_iou_threshold=0.78,
        alpha=0.55,
    )
    crop_sheet_path = create_crop_sheet(image_path, segmentation, helper_dir / "crop_sheet.jpg")
    boxed_image_path = draw_numbered_boxes(image_path, segmentation, helper_dir / "numbered_boxes.jpg")

    mode_results = {}
    for mode in INPUT_MODES:
        vlm_result = annotate_segmented_items(
            image_path=image_path,
            segmentation=segmentation,
            model=model,
            host=None,
            crop_sheet_path=crop_sheet_path,
            boxed_image_path=boxed_image_path,
            input_mode=mode,
        )
        vlm_result = normalize_vlm_items(segmentation, vlm_result)
        mode_dir = modes_dir / mode
        preview_path = mode_dir / "preview.jpg"
        json_path = mode_dir / "vlm_items.json"
        write_json(json_path, vlm_result)
        draw_vlm_preview(image_path, segmentation, vlm_result, preview_path)
        mode_results[mode] = {
            "json_path": str(json_path),
            "preview_path": str(preview_path),
        }

    payload = {
        "vibe": vibe,
        "image_path": str(image_path),
        "segmentation_json": str(seg_dir / f"{image_path.stem}_sam2_masks.json"),
        "crop_sheet": str(crop_sheet_path),
        "numbered_boxes": str(boxed_image_path),
        "modes": mode_results,
    }
    write_json(stem_dir / "comparison_manifest.json", payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare VLM item annotation input modes on the same images.")
    parser.add_argument("--root", type=Path, default=Path("data/raw"))
    parser.add_argument("--vibes", nargs="+", default=["mens_streetwear", "rugby_prep", "coquette", "old_money"])
    parser.add_argument("--limit", type=int, default=4)
    parser.add_argument("--output-dir", type=Path, default=Path("data/vlm_input_comparison"))
    parser.add_argument("--model", default="qwen2.5vl:7b")
    parser.add_argument("--box-threshold", type=float, default=0.12)
    parser.add_argument("--sam-model-name", default="sam2.1_t.pt")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    results = []
    for vibe, image_path in collect_images(args.root, args.vibes, args.limit, args.seed):
        try:
            result = process_one(
                vibe=vibe,
                image_path=image_path,
                output_dir=args.output_dir,
                model=args.model,
                box_threshold=args.box_threshold,
                sam_model_name=args.sam_model_name,
            )
        except Exception as exc:
            result = {
                "vibe": vibe,
                "image_path": str(image_path),
                "error": str(exc),
            }
        print(json.dumps(result, ensure_ascii=False), flush=True)
        results.append(result)

    write_json(args.output_dir / "comparison_summary.json", {"results": results})
    print(json.dumps({"seen": len(results), "output_dir": str(args.output_dir)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
