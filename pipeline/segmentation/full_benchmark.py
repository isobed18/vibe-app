"""Comprehensive benchmark: all detector + mask + gender pipelines side by side.

Compares:
  Detection:  OWLv2  |  YOLOS-Fashionpedia  |  YOLO-World-S  |  SegFormer-B2-Clothes | FASHN Human Parser
  Masking:    SAM2.1-tiny  |  (SegFormer provides masks natively)
  Gender:     CLIP zero-shot

Outputs a rich comparison JSON + printed table per image.

Usage:
    python -m pipeline.segmentation.full_benchmark --samples 3
    python -m pipeline.segmentation.full_benchmark --vibes old_money streetwear techwear --samples 2
"""
from __future__ import annotations

import argparse
import gc
import json
import random
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw

from pipeline.paths import collect_images


def _device() -> str:
    return "cuda" if torch.cuda.is_available() else "cpu"


def _clear_gpu():
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


# ── OWLv2 ────────────────────────────────────────────────────────────────────

OWL_LABELS = [
    "shirt", "t-shirt", "polo shirt", "sweater", "cardigan", "blazer",
    "jacket", "coat", "trousers", "pants", "jeans", "skirt", "dress",
    "shorts", "loafers", "sneakers", "boots", "heels", "handbag",
    "belt", "sunglasses", "scarf", "hat",
]

def bench_owlv2(image: Image.Image, threshold: float = 0.12) -> dict:
    from transformers import Owlv2ForObjectDetection, Owlv2Processor
    device = _device()
    processor = Owlv2Processor.from_pretrained("google/owlv2-base-patch16-ensemble")
    model = Owlv2ForObjectDetection.from_pretrained("google/owlv2-base-patch16-ensemble").to(device)
    model.eval()
    prompts = [[f"a photo of {label}" for label in OWL_LABELS]]
    inputs = processor(text=prompts, images=image, return_tensors="pt").to(device)

    t0 = time.perf_counter()
    with torch.inference_mode():
        outputs = model(**inputs)
    elapsed = time.perf_counter() - t0

    target_sizes = torch.tensor([(image.height, image.width)], device=device)
    if hasattr(processor, "post_process_object_detection"):
        results = processor.post_process_object_detection(outputs=outputs, target_sizes=target_sizes, threshold=threshold)[0]
    else:
        results = processor.post_process_grounded_object_detection(
            outputs=outputs, target_sizes=target_sizes, threshold=threshold,
            text_labels=prompts)[0]
    dets = []
    result_labels = results.get("labels")
    result_text_labels = results.get("text_labels")
    for idx, (box, score) in enumerate(zip(results["boxes"], results["scores"], strict=False)):
        if result_text_labels is not None:
            label = str(result_text_labels[idx]).replace("a photo of ", "")
        elif result_labels is not None:
            label = OWL_LABELS[int(result_labels[idx])]
        else:
            label = "unknown"
        dets.append({"label": label, "score": round(float(score.cpu()), 3),
                      "box": [int(v) for v in box.cpu().tolist()]})
    del model, processor
    _clear_gpu()
    return {"model": "OWLv2-base", "params_M": 250, "time_sec": round(elapsed, 4),
            "detections": sorted(dets, key=lambda d: d["score"], reverse=True)}


# ── YOLOS-Fashionpedia ───────────────────────────────────────────────────────

def bench_yolos_fashionpedia(image: Image.Image, threshold: float = 0.3) -> dict:
    from transformers import AutoImageProcessor, AutoModelForObjectDetection
    device = _device()
    processor = AutoImageProcessor.from_pretrained("valentinafevu/yolos-fashionpedia")
    model = AutoModelForObjectDetection.from_pretrained("valentinafevu/yolos-fashionpedia").to(device)
    model.eval()
    inputs = processor(images=image, return_tensors="pt").to(device)

    t0 = time.perf_counter()
    with torch.inference_mode():
        outputs = model(**inputs)
    elapsed = time.perf_counter() - t0

    target_sizes = torch.tensor([image.size[::-1]], device=device)
    results = processor.post_process_object_detection(outputs, threshold=threshold, target_sizes=target_sizes)[0]
    dets = []
    for score, label_id, box in zip(results["scores"], results["labels"], results["boxes"], strict=False):
        label = model.config.id2label.get(int(label_id), f"cls_{label_id}")
        dets.append({"label": label, "score": round(float(score.cpu()), 3),
                      "box": [int(v) for v in box.cpu().tolist()]})
    del model, processor
    _clear_gpu()
    return {"model": "YOLOS-Fashionpedia", "params_M": 30, "time_sec": round(elapsed, 4),
            "detections": sorted(dets, key=lambda d: d["score"], reverse=True)}


# ── YOLO-World-v2-S ──────────────────────────────────────────────────────────

def bench_yolo_world(image_path: Path, confidence: float = 0.12) -> dict:
    from ultralytics import YOLO
    model = YOLO("yolov8s-worldv2.pt")
    model.set_classes(OWL_LABELS)

    t0 = time.perf_counter()
    results = model.predict(str(image_path), conf=confidence, verbose=False)
    elapsed = time.perf_counter() - t0

    dets = []
    if results and results[0].boxes is not None:
        for bd in results[0].boxes:
            cls_id = int(bd.cls.cpu())
            dets.append({"label": model.names.get(cls_id, f"cls_{cls_id}"),
                          "score": round(float(bd.conf.cpu()), 3),
                          "box": [int(v) for v in bd.xyxy[0].cpu().tolist()]})
    del model
    _clear_gpu()
    return {"model": "YOLO-World-v2-S", "params_M": 30, "time_sec": round(elapsed, 4),
            "detections": sorted(dets, key=lambda d: d["score"], reverse=True)}


# ── SegFormer-B2-Clothes (semantic segmentation — no box detector needed) ─────

SEGFORMER_LABELS = [
    "background", "hat", "hair", "sunglasses", "upper-clothes", "skirt",
    "pants", "dress", "belt", "left-shoe", "right-shoe", "face",
    "left-leg", "right-leg", "left-arm", "right-arm", "bag", "scarf",
]

def bench_segformer_clothes(image: Image.Image) -> dict:
    from transformers import SegformerForSemanticSegmentation, SegformerImageProcessor
    device = _device()
    processor = SegformerImageProcessor.from_pretrained("mattmdjaga/segformer_b2_clothes")
    model = SegformerForSemanticSegmentation.from_pretrained("mattmdjaga/segformer_b2_clothes").to(device)
    model.eval()
    inputs = processor(images=image, return_tensors="pt").to(device)

    t0 = time.perf_counter()
    with torch.inference_mode():
        outputs = model(**inputs)
    elapsed = time.perf_counter() - t0

    logits = outputs.logits
    upsampled = torch.nn.functional.interpolate(logits, size=image.size[::-1], mode="bilinear", align_corners=False)
    seg_map = upsampled.argmax(dim=1).squeeze().cpu().numpy()

    found_classes = {}
    for cls_id in np.unique(seg_map):
        if cls_id == 0:
            continue
        label = SEGFORMER_LABELS[cls_id] if cls_id < len(SEGFORMER_LABELS) else f"cls_{cls_id}"
        pixel_count = int((seg_map == cls_id).sum())
        pixel_ratio = round(pixel_count / seg_map.size, 4)
        ys, xs = np.where(seg_map == cls_id)
        bbox = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
        found_classes[label] = {"pixel_ratio": pixel_ratio, "bbox": bbox}

    del model, processor
    _clear_gpu()
    return {"model": "SegFormer-B2-Clothes", "params_M": 27, "time_sec": round(elapsed, 4),
            "type": "semantic_segmentation", "classes_found": found_classes}


# ── FASHN Human Parser (fashion human parsing semantic masks) ───────────────

def bench_fashn_human_parser(image: Image.Image) -> dict:
    from transformers import pipeline

    device = 0 if torch.cuda.is_available() else -1
    pipe = pipeline("image-segmentation", model="fashn-ai/fashn-human-parser", device=device)

    t0 = time.perf_counter()
    outputs = pipe(image)
    elapsed = time.perf_counter() - t0

    found_classes = {}
    for item in outputs:
        label = item["label"]
        if label == "background":
            continue
        mask = np.array(item["mask"].convert("L")) > 0
        pixel_count = int(mask.sum())
        if pixel_count == 0:
            continue
        ys, xs = np.where(mask)
        found_classes[label] = {
            "pixel_ratio": round(pixel_count / mask.size, 4),
            "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
        }

    del pipe
    _clear_gpu()
    return {"model": "FASHN-Human-Parser", "params_M": 244, "time_sec": round(elapsed, 4),
            "type": "semantic_segmentation", "classes_found": found_classes}


# ── SAM2 mask from boxes ─────────────────────────────────────────────────────

def bench_sam2_masks(image_path: Path, boxes: list[list[int]]) -> dict:
    if not boxes:
        return {"model": "SAM2.1-tiny", "params_M": 39, "time_sec": 0, "num_masks": 0}
    from ultralytics import SAM
    model = SAM("sam2.1_t.pt")

    t0 = time.perf_counter()
    results = model(str(image_path), bboxes=boxes, verbose=False)
    elapsed = time.perf_counter() - t0

    num_masks = 0
    if results and results[0].masks is not None:
        num_masks = results[0].masks.data.shape[0]
    del model
    _clear_gpu()
    return {"model": "SAM2.1-tiny", "params_M": 39, "time_sec": round(elapsed, 4), "num_masks": num_masks}


# ── Gender CLIP zero-shot ─────────────────────────────────────────────────────

GENDER_PROMPTS = {
    "male": ["a photo of a man wearing an outfit", "menswear outfit photo", "male fashion outfit"],
    "female": ["a photo of a woman wearing an outfit", "womenswear outfit photo", "female fashion outfit"],
}

def bench_gender_clip(image: Image.Image) -> dict:
    from transformers import CLIPModel, CLIPProcessor
    device = _device()
    processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
    model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32").to(device)
    model.eval()

    all_prompts = GENDER_PROMPTS["male"] + GENDER_PROMPTS["female"]
    inputs = processor(text=all_prompts, images=[image] * len(all_prompts), return_tensors="pt", padding=True).to(device)

    t0 = time.perf_counter()
    with torch.inference_mode():
        outputs = model(**inputs)
        logits = outputs.logits_per_image[0]
        probs = logits.softmax(dim=-1).cpu().tolist()
    elapsed = time.perf_counter() - t0

    male_score = round(sum(probs[:3]) / 3, 4)
    female_score = round(sum(probs[3:]) / 3, 4)
    prediction = "male" if male_score > female_score else "female"
    margin = round(abs(male_score - female_score), 4)

    del model, processor
    _clear_gpu()
    return {"model": "CLIP-ViT-B32-gender", "params_M": 150, "time_sec": round(elapsed, 4),
            "prediction": prediction, "male_score": male_score, "female_score": female_score,
            "margin": margin, "ambiguous": margin < 0.02}


# ── Visual comparison grid ────────────────────────────────────────────────────

COLORS = [(42, 157, 143), (231, 111, 81), (233, 196, 106), (38, 70, 83),
          (244, 162, 97), (93, 95, 239), (214, 40, 40), (46, 196, 182)]

def draw_detections(image: Image.Image, detections: list[dict], title: str) -> Image.Image:
    img = image.copy()
    draw = ImageDraw.Draw(img)
    for idx, det in enumerate(detections[:12]):
        color = COLORS[idx % len(COLORS)]
        box = det["box"]
        x1, y1, x2, y2 = box
        if x2 <= x1 or y2 <= y1:
            continue
        draw.rectangle(box, outline=color, width=3)
        label_text = f"{det['label']} {det['score']}"
        lbl_y = max(0, y1 - 16)
        lbl_y2 = lbl_y + 16
        draw.rectangle((x1, lbl_y, x1 + len(label_text) * 7, lbl_y2), fill=color)
        draw.text((x1 + 2, lbl_y + 1), label_text, fill=(255, 255, 255))
    draw.rectangle((0, 0, img.width, 22), fill=(0, 0, 0))
    draw.text((4, 3), title, fill=(255, 255, 255))
    return img


def draw_segformer(image: Image.Image, classes_found: dict, title: str) -> Image.Image:
    img = image.copy()
    draw = ImageDraw.Draw(img)
    for idx, (label, info) in enumerate(classes_found.items()):
        color = COLORS[idx % len(COLORS)]
        x1, y1, x2, y2 = info["bbox"]
        if x2 <= x1 or y2 <= y1:
            continue
        draw.rectangle((x1, y1, x2, y2), outline=color, width=3)
        text = f"{label} {info['pixel_ratio']:.0%}"
        lbl_y = max(0, y1 - 16)
        lbl_y2 = lbl_y + 16
        draw.rectangle((x1, lbl_y, x1 + len(text) * 7, lbl_y2), fill=color)
        draw.text((x1 + 2, lbl_y + 1), text, fill=(255, 255, 255))
    draw.rectangle((0, 0, img.width, 22), fill=(0, 0, 0))
    draw.text((4, 3), title, fill=(255, 255, 255))
    return img


def make_comparison_grid(image: Image.Image, image_path: Path, results: dict, output_path: Path) -> None:
    panels = []

    for key in ["owlv2", "yolos_fashionpedia", "yolo_world"]:
        r = results.get(key)
        if r and "detections" in r:
            title = f"{r['model']} | {r['time_sec']}s | {len(r['detections'])} det | ~{r['params_M']}M"
            panels.append(draw_detections(image, r["detections"], title))

    for key in ["segformer", "fashn_human_parser"]:
        r = results.get(key)
        if r and "classes_found" in r:
            title = f"{r['model']} | {r['time_sec']}s | {len(r['classes_found'])} cls | ~{r['params_M']}M"
            panels.append(draw_segformer(image, r["classes_found"], title))

    if not panels:
        return

    w = max(p.width for p in panels)
    h = max(p.height for p in panels)
    cols = min(len(panels), 2)
    rows = (len(panels) + cols - 1) // cols
    grid = Image.new("RGB", (w * cols + 4 * (cols - 1), h * rows + 4 * (rows - 1)), (30, 30, 30))
    for i, panel in enumerate(panels):
        col = i % cols
        row = i // cols
        grid.paste(panel.resize((w, h)), (col * (w + 4), row * (h + 4)))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    grid.save(output_path, quality=92)


# ── Main ──────────────────────────────────────────────────────────────────────

def run_benchmark(image_path: Path, image: Image.Image) -> dict:
    results = {}

    print("  [1/7] OWLv2...", end=" ", flush=True)
    results["owlv2"] = bench_owlv2(image)
    print(f"{results['owlv2']['time_sec']}s, {len(results['owlv2']['detections'])} det")

    print("  [2/7] YOLOS-Fashionpedia...", end=" ", flush=True)
    results["yolos_fashionpedia"] = bench_yolos_fashionpedia(image)
    print(f"{results['yolos_fashionpedia']['time_sec']}s, {len(results['yolos_fashionpedia']['detections'])} det")

    print("  [3/7] YOLO-World-v2-S...", end=" ", flush=True)
    results["yolo_world"] = bench_yolo_world(image_path)
    print(f"{results['yolo_world']['time_sec']}s, {len(results['yolo_world']['detections'])} det")

    print("  [4/7] SegFormer-B2-Clothes...", end=" ", flush=True)
    results["segformer"] = bench_segformer_clothes(image)
    print(f"{results['segformer']['time_sec']}s, {len(results['segformer']['classes_found'])} cls")

    print("  [5/7] FASHN Human Parser...", end=" ", flush=True)
    results["fashn_human_parser"] = bench_fashn_human_parser(image)
    print(f"{results['fashn_human_parser']['time_sec']}s, {len(results['fashn_human_parser']['classes_found'])} cls")

    # SAM2 masks from the best box detector
    best_box_key = min(["owlv2", "yolos_fashionpedia", "yolo_world"],
                       key=lambda k: results[k].get("time_sec", 999))
    best_boxes = [d["box"] for d in results[best_box_key].get("detections", [])[:10]]
    print(f"  [6/7] SAM2.1-tiny (from {best_box_key} boxes)...", end=" ", flush=True)
    results["sam2_masks"] = bench_sam2_masks(image_path, best_boxes)
    print(f"{results['sam2_masks']['time_sec']}s, {results['sam2_masks']['num_masks']} masks")

    print("  [7/7] Gender CLIP...", end=" ", flush=True)
    results["gender"] = bench_gender_clip(image)
    g = results["gender"]
    print(f"{g['time_sec']}s, {g['prediction']} (M:{g['male_score']:.3f} F:{g['female_score']:.3f} margin:{g['margin']:.3f})")

    return results


def print_summary_table(all_results: list[dict]) -> None:
    print("\n" + "=" * 120)
    print(f"{'Image':>50} | {'Model':<25} | {'Time':>7} | {'Params':>7} | {'Detections':>10} | Details")
    print("-" * 120)
    for entry in all_results:
        img_name = Path(entry["image_path"]).stem[:45]
        vibe = entry["vibe"]
        tag = f"{vibe}/{img_name}"

        for key in ["owlv2", "yolos_fashionpedia", "yolo_world"]:
            r = entry["results"].get(key, {})
            dets = r.get("detections", [])
            labels = ", ".join(d["label"] for d in dets[:6])
            if len(dets) > 6:
                labels += f" +{len(dets)-6} more"
            print(f"{tag:>50} | {r.get('model','?'):<25} | {r.get('time_sec',0):>6.3f}s | {r.get('params_M','?'):>5}M | {len(dets):>10} | {labels}")

        for key in ["segformer", "fashn_human_parser"]:
            r = entry["results"].get(key, {})
            cls = r.get("classes_found", {})
            cls_list = ", ".join(f"{k}({v['pixel_ratio']:.0%})" for k, v in list(cls.items())[:6])
            print(f"{tag:>50} | {r.get('model','?'):<25} | {r.get('time_sec',0):>6.3f}s | {r.get('params_M','?'):>5}M | {len(cls):>10} | {cls_list}")

        r = entry["results"].get("sam2_masks", {})
        print(f"{tag:>50} | {r.get('model','?'):<25} | {r.get('time_sec',0):>6.3f}s | {r.get('params_M','?'):>5}M | {r.get('num_masks',0):>10} | mask generation")

        g = entry["results"].get("gender", {})
        gender_detail = f"{g.get('prediction','?')} M:{g.get('male_score',0):.3f} F:{g.get('female_score',0):.3f} margin:{g.get('margin',0):.3f}"
        if g.get("ambiguous"):
            gender_detail += " [AMBIGUOUS]"
        print(f"{tag:>50} | {g.get('model','?'):<25} | {g.get('time_sec',0):>6.3f}s | {g.get('params_M','?'):>5}M | {'':>10} | {gender_detail}")
        print("-" * 120)

    # Averages
    print("\n" + "=" * 80)
    print("AVERAGES")
    print("-" * 80)
    for key in ["owlv2", "yolos_fashionpedia", "yolo_world", "segformer", "fashn_human_parser", "sam2_masks", "gender"]:
        times = [e["results"][key]["time_sec"] for e in all_results if key in e["results"]]
        if not times:
            continue
        model_name = all_results[0]["results"].get(key, {}).get("model", key)
        params = all_results[0]["results"].get(key, {}).get("params_M", "?")
        if key in ["owlv2", "yolos_fashionpedia", "yolo_world"]:
            counts = [len(e["results"][key].get("detections", [])) for e in all_results]
            print(f"  {model_name:<25} | avg {sum(times)/len(times):.3f}s | ~{params}M params | avg {sum(counts)/len(counts):.1f} detections")
        elif key in ["segformer", "fashn_human_parser"]:
            counts = [len(e["results"][key].get("classes_found", {})) for e in all_results]
            print(f"  {model_name:<25} | avg {sum(times)/len(times):.3f}s | ~{params}M params | avg {sum(counts)/len(counts):.1f} classes")
        elif key == "gender":
            print(f"  {model_name:<25} | avg {sum(times)/len(times):.3f}s | ~{params}M params | gender classifier")
        else:
            print(f"  {model_name:<25} | avg {sum(times)/len(times):.3f}s | ~{params}M params")
    print("=" * 80)


def main() -> int:
    parser = argparse.ArgumentParser(description="Full benchmark: detectors + masks + gender on fashion images.")
    parser.add_argument("--root", type=Path, default=Path("data/raw"))
    parser.add_argument("--vibes", nargs="+", default=["old_money", "streetwear", "techwear", "dark_academia", "clean_girl"])
    parser.add_argument("--samples", type=int, default=3, help="Total images to test.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output-dir", type=Path, default=Path("data/benchmark"))
    args = parser.parse_args()

    all_images = collect_images(args.root, args.vibes)
    rng = random.Random(args.seed)
    rng.shuffle(all_images)
    selected = all_images[: args.samples]

    if not selected:
        print("No images found.")
        return 1

    print(f"Benchmarking {len(selected)} images from vibes: {args.vibes}")
    print(f"Device: {_device()}")
    if torch.cuda.is_available():
        print(f"GPU: {torch.cuda.get_device_name()}")
    print()

    all_results = []
    for i, (vibe, image_path) in enumerate(selected):
        print(f"[{i+1}/{len(selected)}] {vibe} / {image_path.name}")
        image = Image.open(image_path).convert("RGB")
        results = run_benchmark(image_path, image)

        entry = {"vibe": vibe, "image_path": str(image_path), "image_size": list(image.size), "results": results}
        all_results.append(entry)

        grid_path = args.output_dir / "grids" / f"{vibe}_{image_path.stem}_comparison.jpg"
        make_comparison_grid(image, image_path, results, grid_path)
        print(f"  Grid saved: {grid_path}")
        print()

    print_summary_table(all_results)

    output_json = args.output_dir / "benchmark_results.json"
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nFull results: {output_json}")
    print(f"Visual grids: {args.output_dir / 'grids'}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
