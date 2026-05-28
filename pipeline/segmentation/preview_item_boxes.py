from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from pipeline.segmentation.zero_shot_item_boxes import detect_item_boxes


COLORS = [
    "#ff3b30",
    "#34c759",
    "#007aff",
    "#ff9500",
    "#af52de",
    "#00c7be",
    "#ff2d55",
]


def pick_random_image(root: Path, vibe: str | None = None) -> Path:
    search_root = root / vibe if vibe else root
    images = [
        path
        for path in search_root.rglob("*")
        if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
    ]
    if not images:
        raise FileNotFoundError(f"no images found under {search_root}")
    return random.choice(images)


def draw_boxes(image_path: Path, detections: list[dict], output_path: Path) -> Path:
    image = Image.open(image_path).convert("RGB")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    for index, detection in enumerate(detections):
        color = COLORS[index % len(COLORS)]
        x1, y1, x2, y2 = detection["box"]
        label = f"{detection['label']} {detection['score']:.2f}"
        draw.rectangle((x1, y1, x2, y2), outline=color, width=5)
        text_bbox = draw.textbbox((x1, y1), label, font=font)
        draw.rectangle(text_bbox, fill=color)
        draw.text((x1, y1), label, fill="white", font=font)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, quality=92)
    return output_path


def make_contact_sheet(crop_paths: list[Path], output_path: Path, thumb_size: int = 220) -> Path | None:
    if not crop_paths:
        return None
    thumbs = []
    for path in crop_paths:
        image = Image.open(path).convert("RGB")
        image.thumbnail((thumb_size, thumb_size))
        canvas = Image.new("RGB", (thumb_size, thumb_size), "white")
        x = (thumb_size - image.width) // 2
        y = (thumb_size - image.height) // 2
        canvas.paste(image, (x, y))
        thumbs.append(canvas)

    cols = min(4, len(thumbs))
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * thumb_size, rows * thumb_size), "white")
    for idx, thumb in enumerate(thumbs):
        x = (idx % cols) * thumb_size
        y = (idx // cols) * thumb_size
        sheet.paste(thumb, (x, y))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, quality=92)
    return output_path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path)
    parser.add_argument("--root", type=Path, default=Path("data/raw"))
    parser.add_argument("--vibe")
    parser.add_argument("--output-dir", type=Path, default=Path("data/segmentation_preview"))
    parser.add_argument("--threshold", type=float, default=0.12)
    parser.add_argument("--model-name", default="google/owlv2-base-patch16-ensemble")
    args = parser.parse_args()

    image_path = args.image or pick_random_image(args.root, args.vibe)
    result = detect_item_boxes(
        image_path=image_path,
        output_dir=args.output_dir,
        labels=[
            "hat",
            "sunglasses",
            "shirt",
            "t-shirt",
            "polo shirt",
            "sweater",
            "cardigan",
            "blazer",
            "jacket",
            "coat",
            "dress",
            "skirt",
            "trousers",
            "pants",
            "jeans",
            "shorts",
            "sneakers",
            "loafers",
            "boots",
            "heels",
            "handbag",
            "belt",
            "scarf",
        ],
        model_name=args.model_name,
        threshold=args.threshold,
    )
    boxed_path = args.output_dir / f"{image_path.stem}_boxed.jpg"
    sheet_path = args.output_dir / f"{image_path.stem}_crops.jpg"
    draw_boxes(image_path, result["detections"], boxed_path)
    make_contact_sheet([Path(item["crop_path"]) for item in result["detections"]], sheet_path)

    print(
        json.dumps(
            {
                "image": str(image_path),
                "boxed_preview": str(boxed_path),
                "crop_sheet": str(sheet_path),
                "detections": result["detections"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

