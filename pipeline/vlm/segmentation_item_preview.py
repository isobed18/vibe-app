from __future__ import annotations

import argparse
import json
import random
import textwrap
from pathlib import Path

import ollama
from PIL import Image, ImageDraw, ImageOps

from pipeline.segmentation.sam2_mask_preview import create_sam2_mask_preview
from pipeline.segmentation.zero_shot_item_boxes import DEFAULT_LABELS
from pipeline.vlm.prelabel import parse_json_response


COLORS = [
    (42, 157, 143),
    (231, 111, 81),
    (233, 196, 106),
    (93, 95, 239),
    (214, 40, 40),
    (46, 196, 182),
]


def _random_image(root: Path, vibe: str | None) -> Path:
    search_root = root / vibe if vibe else root
    candidates = list(search_root.rglob("*.jpg")) + list(search_root.rglob("*.jpeg")) + list(search_root.rglob("*.png"))
    if not candidates:
        raise FileNotFoundError(f"No image files found under {search_root}")
    return random.choice(candidates)


def _short_detections(segmentation: dict) -> list[dict]:
    return [
        {
            "id": idx,
            "detector_label": item.get("label"),
            "box": item.get("box"),
            "pair_group": item.get("pair_group", ""),
        }
        for idx, item in enumerate(segmentation.get("detections", []))
    ]


def draw_numbered_boxes(image_path: Path, segmentation: dict, output_path: Path) -> Path:
    image = Image.open(image_path).convert("RGB")
    draw = ImageDraw.Draw(image)
    for idx, detection in enumerate(segmentation.get("detections", [])):
        color = COLORS[idx % len(COLORS)]
        box = detection.get("box")
        if not box:
            continue
        draw.rectangle(box, outline=color, width=5)
        label = f"id {idx}: {detection.get('label', 'unknown')}"
        label_w = max(88, len(label) * 7 + 10)
        y = max(0, box[1] - 22)
        draw.rectangle((box[0], y, box[0] + label_w, y + 22), fill=color)
        draw.text((box[0] + 5, y + 5), label, fill=(255, 255, 255))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, quality=92)
    return output_path


def build_prompt(segmentation: dict) -> str:
    detections = _short_detections(segmentation)
    return f"""
You are a fashion item annotator.

You may receive one or more helper images:
- the original full fashion image,
- a full image with numbered segmentation boxes,
- a numbered crop sheet where each crop corresponds to one detected region.

A segmentation model detected these rough regions:
{json.dumps(detections, ensure_ascii=False)}

For each detection id, use the helper images that are provided.
If a numbered full image is provided, use the box location for context.
If a crop sheet is provided, use the matching numbered crop for item detail.
Write what you can actually see in that detected region.
If a crop is not a real visible fashion item, set "visible": false and leave the fashion details empty.
Return one item object for every detection id in the same order as the input boxes.
Do not score confidence.
Do not invent hidden items.
Do not write styling advice, suitability claims, recommendations, or phrases like "ideal for", "suitable for", "pairs well with", or "completes the outfit".
The description must contain only visual fashion details: color, material/fabric if visible or strongly implied, texture, silhouette/cut, pattern, closures, collar/neckline, hem, sleeve shape, hardware, and other visible construction details.
If left and right shoes are separate detections and both are visible, annotate both as visible. Use the same description for matching shoes when they appear to be the same pair.
Do not merge shoes, bags, or repeated objects unless the crop itself visibly contains the same item.
Do not guess identity, age, ethnicity, or body traits.
Use "menswear", "womenswear", "unisex_or_unclear", or "mixed" for gender_presentation.

Return ONLY valid JSON in English:
{{
  "image_type": "full_outfit | flat_lay | product | collage | other",
  "gender_presentation": "menswear | womenswear | unisex_or_unclear | mixed",
  "overall_style_phrase": "short phrase",
  "items": [
    {{
      "id": 0,
      "visible": true,
      "detector_label": "rough detector label",
      "vlm_label": "concise item label",
      "category": "top | bottom | outerwear | shoes | bag | accessory | one_piece | unknown",
      "description": "visual design details only; no styling advice or suitability language"
    }}
  ],
  "missing_visible_items": [
    {{
      "label": "visible item not covered by the segmentation boxes",
      "category": "top | bottom | outerwear | shoes | bag | accessory | one_piece | unknown",
      "description": "short description"
    }}
  ],
  "notes": "short note if needed"
}}
""".strip()


def create_crop_sheet(image_path: Path, segmentation: dict, output_path: Path, tile_size: int = 224) -> Path:
    image = Image.open(image_path).convert("RGB")
    detections = segmentation.get("detections", [])
    if not detections:
        raise ValueError("No detections available for crop sheet.")

    cols = min(4, max(1, len(detections)))
    rows = (len(detections) + cols - 1) // cols
    label_h = 34
    sheet = Image.new("RGB", (cols * tile_size, rows * (tile_size + label_h)), (245, 245, 245))
    draw = ImageDraw.Draw(sheet)

    for idx, detection in enumerate(detections):
        box = detection.get("box")
        if not box:
            continue
        crop = image.crop(tuple(box))
        crop.thumbnail((tile_size, tile_size), Image.Resampling.LANCZOS)
        crop = ImageOps.expand(crop, border=2, fill=(30, 30, 30))
        x = (idx % cols) * tile_size
        y = (idx // cols) * (tile_size + label_h)
        sheet.paste(crop, (x + (tile_size - crop.width) // 2, y + label_h + (tile_size - crop.height) // 2))
        draw.rectangle((x, y, x + tile_size - 1, y + label_h - 1), fill=(35, 35, 35))
        draw.text((x + 6, y + 8), f"id {idx}: {detection.get('label', 'unknown')}", fill=(255, 255, 255))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, quality=92)
    return output_path


def annotate_segmented_items(
    image_path: Path,
    segmentation: dict,
    model: str,
    host: str | None,
    crop_sheet_path: Path | None = None,
    boxed_image_path: Path | None = None,
    input_mode: str = "full_boxed_crop_sheet",
) -> dict:
    client = ollama.Client(host=host) if host else ollama.Client()
    images = []
    if input_mode in {"full", "crop_sheet", "full_crop_sheet", "full_boxed_crop_sheet"}:
        images.append(str(image_path))
    if boxed_image_path and input_mode in {"boxed_full", "full_boxed_crop_sheet"}:
        images.append(str(boxed_image_path))
    if crop_sheet_path and input_mode in {"crop_sheet", "full_crop_sheet", "full_boxed_crop_sheet"}:
        images.append(str(crop_sheet_path))
    if not images:
        images.append(str(image_path))
    response = client.chat(
        model=model,
        messages=[
            {
                "role": "user",
                "content": build_prompt(segmentation),
                "images": images,
            }
        ],
        options={"temperature": 0.1, "num_predict": 1400},
    )
    result = parse_json_response(response["message"]["content"])
    result["_input_detections"] = _short_detections(segmentation)
    return result


def _item_by_id(vlm_result: dict) -> dict[int, dict]:
    items = {}
    for item in vlm_result.get("items", []):
        try:
            items[int(item["id"])] = item
        except (KeyError, TypeError, ValueError):
            continue
    return items


def normalize_vlm_items(segmentation: dict, vlm_result: dict) -> dict:
    by_id = _item_by_id(vlm_result)
    normalized = []
    for detection in _short_detections(segmentation):
        item_id = int(detection["id"])
        item = by_id.get(item_id)
        if item is None:
            item = {
                "id": item_id,
                "visible": False,
                "detector_label": detection["detector_label"],
                "vlm_label": "",
                "category": "unknown",
                "description": "",
            }
        else:
            item.setdefault("id", item_id)
            item.setdefault("visible", True)
            item.setdefault("detector_label", detection["detector_label"])
            item["category"] = item.get("category") or "unknown"
            item["vlm_label"] = item.get("vlm_label") or ""
            item["description"] = item.get("description") or ""
        normalized.append(item)
    return {**vlm_result, "items": normalized}


def _draw_warning_panel(draw: ImageDraw.ImageDraw, image_width: int, vlm_result: dict) -> int:
    missing = vlm_result.get("missing_visible_items") or vlm_result.get("extra_visible_items") or []
    if not missing:
        return 0
    lines = ["WARNING: visible items not covered by segmentation"]
    for item in missing[:4]:
        label = item.get("label") or "item"
        description = item.get("description") or ""
        lines.extend(textwrap.wrap(f"- {label}: {description}", width=72)[:2])
    panel_height = 18 * len(lines) + 12
    draw.rectangle((0, 0, image_width, panel_height), fill=(180, 55, 45))
    for idx, line in enumerate(lines):
        draw.text((8, 6 + idx * 18), line, fill=(255, 255, 255))
    return panel_height


def draw_vlm_preview(image_path: Path, segmentation: dict, vlm_result: dict, output_path: Path) -> None:
    image = Image.open(image_path).convert("RGB")
    draw = ImageDraw.Draw(image)
    items = _item_by_id(vlm_result)
    warning_offset = _draw_warning_panel(draw, image.width, vlm_result)

    for idx, detection in enumerate(segmentation.get("detections", [])):
        color = COLORS[idx % len(COLORS)]
        box = detection["box"]
        item = items.get(idx, {})
        visible = item.get("visible", True)
        label = item.get("vlm_label") or "not visible"
        description = item.get("description") or ""
        if not visible:
            label = "not visible"
            description = item.get("description") or "filtered by VLM"

        draw.rectangle(box, outline=color, width=4)
        lines = [f"{idx}: {label}"]
        if description:
            lines.extend(textwrap.wrap(description, width=34)[:4])
        text_height = 16 * len(lines) + 6
        text_width = max(120, min(360, max(len(line) for line in lines) * 7 + 8))
        x1, y1 = box[0], max(warning_offset, box[1] - text_height)
        draw.rectangle((x1, y1, x1 + text_width, y1 + text_height), fill=color)
        for line_idx, line in enumerate(lines):
            draw.text((x1 + 4, y1 + 3 + line_idx * 16), line, fill=(255, 255, 255))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, quality=92)


def run_preview(
    image_path: Path,
    output_dir: Path,
    model: str,
    segmentation_json: Path | None,
    host: str | None,
    box_threshold: float,
    sam_model_name: str,
) -> dict:
    if segmentation_json:
        segmentation = json.loads(segmentation_json.read_text(encoding="utf-8"))
    else:
        segmentation = create_sam2_mask_preview(
            image_path=image_path,
            output_dir=output_dir,
            labels=DEFAULT_LABELS,
            box_model_name="google/owlv2-base-patch16-ensemble",
            sam_model_name=sam_model_name,
            box_threshold=box_threshold,
            max_box_area_ratio=0.82,
            nms_iou_threshold=0.78,
            alpha=0.55,
        )
    crop_sheet_path = output_dir / f"{image_path.stem}_crop_sheet.jpg"
    boxed_image_path = output_dir / f"{image_path.stem}_numbered_boxes.jpg"
    create_crop_sheet(image_path, segmentation, crop_sheet_path)
    draw_numbered_boxes(image_path, segmentation, boxed_image_path)

    vlm_result = annotate_segmented_items(
        image_path,
        segmentation,
        model=model,
        host=host,
        crop_sheet_path=crop_sheet_path,
        boxed_image_path=boxed_image_path,
        input_mode="full_boxed_crop_sheet",
    )
    vlm_result = normalize_vlm_items(segmentation, vlm_result)
    stem = image_path.stem
    json_path = output_dir / f"{stem}_vlm_items.json"
    preview_path = output_dir / f"{stem}_vlm_items_preview.jpg"
    payload = {
        "image_path": str(image_path),
        "segmentation": segmentation,
        "vlm": vlm_result,
        "numbered_boxes": str(boxed_image_path),
        "crop_sheet": str(crop_sheet_path),
        "vlm_preview": str(preview_path),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    draw_vlm_preview(image_path, segmentation, vlm_result, preview_path)
    return {**payload, "json_path": str(json_path)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path)
    parser.add_argument("--root", type=Path, default=Path("data/raw"))
    parser.add_argument("--vibe")
    parser.add_argument("--output-dir", type=Path, default=Path("data/vlm_item_preview"))
    parser.add_argument("--segmentation-json", type=Path)
    parser.add_argument("--model", default="qwen2.5vl:7b")
    parser.add_argument("--host")
    parser.add_argument("--box-threshold", type=float, default=0.12)
    parser.add_argument("--sam-model-name", default="sam2.1_t.pt")
    args = parser.parse_args()

    image_path = args.image or _random_image(args.root, args.vibe)
    result = run_preview(
        image_path=image_path,
        output_dir=args.output_dir,
        model=args.model,
        segmentation_json=args.segmentation_json,
        host=args.host,
        box_threshold=args.box_threshold,
        sam_model_name=args.sam_model_name,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
