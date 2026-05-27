"""Local web demo comparing OWLv2->SAM2 masks with FASHN Human Parser masks.

Usage:
    python -m pipeline.segmentation.mask_compare_demo --host 127.0.0.1 --port 8770
"""
from __future__ import annotations

import argparse
import io
import json
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
import torch
from fastapi import FastAPI, File, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from PIL import Image, ImageDraw, ImageFilter, ImageOps
from transformers import Owlv2ForObjectDetection, Owlv2Processor, pipeline
from ultralytics import SAM

from pipeline.segmentation.sam2_mask_preview import DEFAULT_COLORS, _clean_detections, _overlay_masks
from pipeline.segmentation.zero_shot_item_boxes import DEFAULT_LABELS


HTML = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Mask Compare</title>
  <style>
    :root { color-scheme: light dark; font-family: Inter, system-ui, -apple-system, Segoe UI, sans-serif; }
    body { margin: 0; background: #101214; color: #f2f2ef; }
    main { max-width: 1460px; margin: 0 auto; padding: 24px; }
    h1 { font-size: 22px; margin: 0 0 16px; }
    .drop { display: grid; place-items: center; min-height: 120px; border: 1px dashed #59616a; border-radius: 8px; cursor: pointer; text-align: center; margin-bottom: 18px; }
    .drop:hover { border-color: #9aa7b6; background: #171a1e; }
    input { display: none; }
    .grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
    .panel { border: 1px solid #30353b; background: #171a1e; border-radius: 8px; padding: 10px; }
    .title { font-weight: 650; margin-bottom: 4px; color: #f2f2ef; }
    .stat { color: #aeb8c2; font-size: 12px; min-height: 18px; margin-bottom: 8px; }
    img { width: 100%; aspect-ratio: 3 / 4; object-fit: contain; background: #090b0d; border-radius: 6px; }
    pre { white-space: pre-wrap; word-break: break-word; max-height: 380px; overflow: auto; background: #090b0d; border-radius: 6px; padding: 10px; color: #cdd7e0; }
    table { width: 100%; border-collapse: collapse; font-size: 12px; color: #cdd7e0; }
    th, td { border-bottom: 1px solid #30353b; padding: 6px; text-align: left; vertical-align: top; }
    th { color: #f2f2ef; font-weight: 650; }
    .meta { color: #aeb8c2; font-size: 13px; line-height: 1.5; margin: 10px 0; }
    @media (max-width: 1100px) { .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
    @media (max-width: 640px) { .grid { grid-template-columns: 1fr; } }
  </style>
</head>
<body>
  <main>
    <h1>FASHN Human Parser vs OWLv2 → SAM2.1</h1>
    <label class="drop" for="file"><div><strong>Upload outfit image</strong><br><span class="meta">Both mask pipelines run locally.</span></div></label>
    <input id="file" type="file" accept="image/*" />
    <div class="meta" id="status">Waiting for image.</div>
    <div class="grid">
      <section class="panel"><div class="title">Original</div><div class="stat" id="rawStat">-</div><img id="raw" alt=""></section>
      <section class="panel"><div class="title">OWLv2 boxes → SAM2.1 masks</div><div class="stat" id="samStat">-</div><img id="sam" alt=""></section>
      <section class="panel"><div class="title">FASHN semantic masks</div><div class="stat" id="fashnStat">-</div><img id="fashn" alt=""></section>
      <section class="panel"><div class="title">FASHN foreground + blurred background</div><div class="stat" id="fgStat">-</div><img id="fg" alt=""></section>
      <section class="panel"><div class="title">FASHN foreground + white background</div><div class="stat" id="whiteStat">-</div><img id="white" alt=""></section>
      <section class="panel"><div class="title">FASHN foreground + Gaussian noise</div><div class="stat" id="noiseStat">-</div><img id="noise" alt=""></section>
      <section class="panel"><div class="title">FASHN tight crop + white background</div><div class="stat" id="cropStat">-</div><img id="crop" alt=""></section>
      <section class="panel"><div class="title">FASHN item regions + Gaussian noise</div><div class="stat" id="itemStat">-</div><img id="items" alt=""></section>
    </div>
    <div style="height:14px"></div>
    <section class="panel"><div class="title">FASHN labels</div><div id="labelTable"></div></section>
    <div style="height:14px"></div>
    <section class="panel"><div class="title">JSON</div><pre id="json">{}</pre></section>
  </main>
  <script>
    const fileInput = document.getElementById("file");
    const statusEl = document.getElementById("status");
    const jsonEl = document.getElementById("json");
    const rawStat = document.getElementById("rawStat");
    const samStat = document.getElementById("samStat");
    const fashnStat = document.getElementById("fashnStat");
    const fgStat = document.getElementById("fgStat");
    const whiteStat = document.getElementById("whiteStat");
    const noiseStat = document.getElementById("noiseStat");
    const cropStat = document.getElementById("cropStat");
    const itemStat = document.getElementById("itemStat");
    const labelTable = document.getElementById("labelTable");
    const imgs = {
      raw: document.getElementById("raw"),
      sam: document.getElementById("sam"),
      fashn: document.getElementById("fashn"),
      fg: document.getElementById("fg"),
      white: document.getElementById("white"),
      noise: document.getElementById("noise"),
      crop: document.getElementById("crop"),
      items: document.getElementById("items"),
    };

    fileInput.addEventListener("change", async () => {
      const file = fileInput.files[0];
      if (!file) return;
      imgs.raw.src = URL.createObjectURL(file);
      statusEl.textContent = "Running both mask pipelines...";
      rawStat.textContent = "-";
      samStat.textContent = "-";
      fashnStat.textContent = "-";
      fgStat.textContent = "-";
      whiteStat.textContent = "-";
      noiseStat.textContent = "-";
      cropStat.textContent = "-";
      itemStat.textContent = "-";
      labelTable.innerHTML = "";
      const form = new FormData();
      form.append("file", file);
      try {
        const res = await fetch("/compare", { method: "POST", body: form });
        if (!res.ok) throw new Error(await res.text());
        const data = await res.json();
        imgs.raw.src = data.images.original;
        imgs.sam.src = data.images.sam_overlay;
        imgs.fashn.src = data.images.fashn_overlay;
        imgs.fg.src = data.images.fashn_foreground_blur;
        imgs.white.src = data.images.fashn_foreground_white;
        imgs.noise.src = data.images.fashn_foreground_noise;
        imgs.crop.src = data.images.fashn_crop_white;
        imgs.items.src = data.images.fashn_item_regions_sheet;
        rawStat.textContent = `${data.image.width}×${data.image.height}`;
        samStat.textContent = `${data.sam2.time_sec.toFixed(3)}s · ${data.sam2.num_detections} detections`;
        fashnStat.textContent = `${data.fashn.time_sec.toFixed(3)}s · ${data.fashn.num_classes} classes`;
        fgStat.textContent = `${data.fashn.time_sec.toFixed(3)}s source · foreground ${(data.fashn.foreground_pixel_ratio * 100).toFixed(1)}%`;
        whiteStat.textContent = `${data.fashn.time_sec.toFixed(3)}s source · background removed`;
        noiseStat.textContent = `seeded Gaussian μ=${data.fashn.noise_mean} σ=${data.fashn.noise_std}`;
        cropStat.textContent = `${data.fashn.crop_box.join(", ")}`;
        statusEl.textContent = `Done · SAM ${data.sam2.time_sec.toFixed(3)}s · FASHN ${data.fashn.time_sec.toFixed(3)}s`;
        itemStat.textContent = `${data.fashn.labels.length} labeled regions`;
        labelTable.innerHTML = renderLabels(data.fashn.labels);
        jsonEl.textContent = JSON.stringify(data, null, 2);
      } catch (err) {
        statusEl.textContent = String(err);
      }
    });

    function renderLabels(labels) {
      if (!labels || labels.length === 0) return "<div class='meta'>No fashion regions found.</div>";
      const rows = labels.map((item, index) => `
        <tr>
          <td>${index}</td>
          <td>${escapeHtml(item.label)}</td>
          <td>${item.pixel_ratio}</td>
          <td>${item.box.join(", ")}</td>
          <td>${item.region_image ? `<a href="${item.region_image}" target="_blank">region</a>` : ""}</td>
        </tr>`).join("");
      return `<table><thead><tr><th>#</th><th>label</th><th>pixel ratio</th><th>box</th><th>file</th></tr></thead><tbody>${rows}</tbody></table>`;
    }

    function escapeHtml(value) {
      return String(value).replace(/[&<>"']/g, (char) => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
      }[char]));
    }
  </script>
</body>
</html>"""


@dataclass
class MaskComparer:
    labels: list[str]
    box_threshold: float
    max_box_area_ratio: float
    nms_iou_threshold: float
    alpha: float
    device: str
    processor: Any
    box_model: Any
    sam_model: SAM
    fashn_pipe: Any
    output_dir: Path

    @classmethod
    def load(
        cls,
        output_dir: Path,
        labels: list[str],
        box_model_name: str,
        sam_model_name: str,
        fashn_model_name: str,
        box_threshold: float,
        max_box_area_ratio: float,
        nms_iou_threshold: float,
        alpha: float,
    ) -> "MaskComparer":
        device = "cuda" if torch.cuda.is_available() else "cpu"
        processor = Owlv2Processor.from_pretrained(box_model_name)
        box_model = Owlv2ForObjectDetection.from_pretrained(box_model_name).to(device).eval()
        sam_model = SAM(sam_model_name)
        fashn_pipe = pipeline("image-segmentation", model=fashn_model_name, device=0 if torch.cuda.is_available() else -1)
        output_dir.mkdir(parents=True, exist_ok=True)
        return cls(
            labels=labels,
            box_threshold=box_threshold,
            max_box_area_ratio=max_box_area_ratio,
            nms_iou_threshold=nms_iou_threshold,
            alpha=alpha,
            device=device,
            processor=processor,
            box_model=box_model,
            sam_model=sam_model,
            fashn_pipe=fashn_pipe,
            output_dir=output_dir,
        )

    @torch.inference_mode()
    def detect_boxes(self, image: Image.Image) -> list[dict]:
        prompts = [[f"a photo of {label}" for label in self.labels]]
        inputs = self.processor(text=prompts, images=image, return_tensors="pt").to(self.device)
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
        detections = []
        result_labels = results.get("labels")
        result_text_labels = results.get("text_labels")
        for idx, (box, score) in enumerate(zip(results["boxes"], results["scores"], strict=False)):
            if result_text_labels is not None:
                label = str(result_text_labels[idx]).replace("a photo of ", "")
            elif result_labels is not None:
                label = self.labels[int(result_labels[idx])]
            else:
                label = "unknown"
            detections.append(
                {
                    "label": label,
                    "score": float(score.detach().cpu()),
                    "box": [int(v) for v in box.detach().cpu().tolist()],
                }
            )
        return _clean_detections(detections, image.size, self.max_box_area_ratio, self.nms_iou_threshold)

    def run_sam2(self, image: Image.Image, image_path: Path) -> dict:
        t0 = time.perf_counter()
        detections = self.detect_boxes(image)
        masks = np.zeros((0, image.height, image.width), dtype=np.uint8)
        if detections:
            boxes = [d["box"] for d in detections]
            results = self.sam_model(str(image_path), bboxes=boxes, verbose=False)
            masks_tensor = results[0].masks.data if results and results[0].masks is not None else None
            if masks_tensor is not None:
                masks = masks_tensor.detach().cpu().numpy().astype(np.uint8)
        elapsed = time.perf_counter() - t0
        overlay = _overlay_masks(image, masks, detections, self.alpha)
        return {
            "time_sec": elapsed,
            "num_detections": len(detections),
            "detections": detections,
            "masks": masks,
            "overlay": overlay,
        }

    def run_fashn(self, image: Image.Image) -> dict:
        t0 = time.perf_counter()
        outputs = self.fashn_pipe(image)
        elapsed = time.perf_counter() - t0
        base = np.array(image.convert("RGB"), dtype=np.float32)
        overlay = base.copy()
        foreground = np.zeros((image.height, image.width), dtype=bool)
        labels = []
        region_images = []
        noise_mean = 127
        noise_std = 52
        rng = np.random.default_rng(abs(hash(image.tobytes())) % (2**32))
        noise = rng.normal(loc=noise_mean, scale=noise_std, size=(image.height, image.width, 3))
        noise_image = Image.fromarray(np.clip(noise, 0, 255).astype(np.uint8), mode="RGB")

        for idx, item in enumerate(outputs):
            label = str(item["label"])
            mask = np.array(item["mask"].convert("L").resize(image.size)) > 0
            if label.lower() != "background":
                foreground |= mask
            if label.lower() == "background" or not mask.any():
                continue
            color = np.array(DEFAULT_COLORS[idx % len(DEFAULT_COLORS)], dtype=np.float32)
            overlay[mask] = overlay[mask] * (1.0 - self.alpha) + color * self.alpha
            ys, xs = np.where(mask)
            box = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
            item_mask = Image.fromarray((mask * 255).astype(np.uint8), mode="L")
            item_region = Image.composite(image.convert("RGB"), noise_image, item_mask).crop(tuple(box))
            labels.append(
                {
                    "label": label,
                    "box": box,
                    "pixel_ratio": round(float(mask.sum() / mask.size), 4),
                }
            )
            region_images.append((label, item_region))

        overlay_img = Image.fromarray(np.clip(overlay, 0, 255).astype(np.uint8))
        draw = ImageDraw.Draw(overlay_img)
        for idx, item in enumerate(labels):
            color = DEFAULT_COLORS[idx % len(DEFAULT_COLORS)]
            box = item["box"]
            draw.rectangle(box, outline=color, width=3)
            draw.text((box[0] + 3, box[1] + 3), item["label"], fill=(255, 255, 255))

        blurred = image.filter(ImageFilter.GaussianBlur(radius=18)).convert("RGB")
        foreground_mask = Image.fromarray((foreground * 255).astype(np.uint8), mode="L")
        foreground_blur = Image.composite(image.convert("RGB"), blurred, foreground_mask)
        foreground_white = Image.composite(image.convert("RGB"), Image.new("RGB", image.size, (255, 255, 255)), foreground_mask)
        foreground_noise = Image.composite(image.convert("RGB"), noise_image, foreground_mask)

        if foreground.any():
            ys, xs = np.where(foreground)
            crop_box = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
            crop_white = foreground_white.crop(tuple(crop_box))
        else:
            crop_box = [0, 0, image.width, image.height]
            crop_white = foreground_white.copy()

        return {
            "time_sec": elapsed,
            "num_classes": len(labels),
            "labels": labels,
            "foreground_pixel_ratio": round(float(foreground.sum() / foreground.size), 4),
            "crop_box": crop_box,
            "noise_mean": noise_mean,
            "noise_std": noise_std,
            "overlay": overlay_img,
            "foreground_blur": foreground_blur,
            "foreground_white": foreground_white,
            "foreground_noise": foreground_noise,
            "crop_white": crop_white,
            "region_images": region_images,
        }

    @staticmethod
    def make_region_sheet(region_images: list[tuple[str, Image.Image]], tile_size: int = 260) -> Image.Image:
        if not region_images:
            return Image.new("RGB", (tile_size, tile_size), (12, 14, 16))
        label_h = 28
        cols = min(4, max(1, len(region_images)))
        rows = int(np.ceil(len(region_images) / cols))
        sheet = Image.new("RGB", (cols * tile_size, rows * (tile_size + label_h)), (12, 14, 16))
        draw = ImageDraw.Draw(sheet)
        for index, (label, region) in enumerate(region_images):
            row = index // cols
            col = index % cols
            x = col * tile_size
            y = row * (tile_size + label_h)
            thumb = region.copy()
            thumb.thumbnail((tile_size, tile_size), Image.Resampling.LANCZOS)
            sheet.paste(thumb, (x + (tile_size - thumb.width) // 2, y + label_h + (tile_size - thumb.height) // 2))
            draw.text((x + 8, y + 7), f"{index}: {label}", fill=(242, 242, 239))
        return sheet

    def compare(self, image: Image.Image, original_name: str) -> dict:
        run_id = uuid4().hex[:12]
        run_dir = self.output_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        image = ImageOps.exif_transpose(image).convert("RGB")
        original_path = run_dir / f"original_{Path(original_name).stem or 'upload'}.jpg"
        tmp_input_path = run_dir / "input.jpg"
        image.save(original_path, quality=94)
        image.save(tmp_input_path, quality=94)

        sam = self.run_sam2(image, tmp_input_path)
        fashn = self.run_fashn(image)

        sam_overlay_path = run_dir / "sam2_overlay.jpg"
        fashn_overlay_path = run_dir / "fashn_overlay.jpg"
        foreground_path = run_dir / "fashn_foreground_blur.jpg"
        white_path = run_dir / "fashn_foreground_white.jpg"
        noise_path = run_dir / "fashn_foreground_noise.jpg"
        crop_path = run_dir / "fashn_crop_white.jpg"
        item_sheet_path = run_dir / "fashn_item_regions_sheet.jpg"
        sam["overlay"].save(sam_overlay_path, quality=92)
        fashn["overlay"].save(fashn_overlay_path, quality=92)
        fashn["foreground_blur"].save(foreground_path, quality=92)
        fashn["foreground_white"].save(white_path, quality=92)
        fashn["foreground_noise"].save(noise_path, quality=92)
        fashn["crop_white"].save(crop_path, quality=92)
        region_dir = run_dir / "fashn_item_regions"
        region_dir.mkdir(exist_ok=True)
        for index, (label, region_image) in enumerate(fashn["region_images"]):
            safe_label = "".join(char if char.isalnum() else "_" for char in label.lower()).strip("_") or "region"
            region_path = region_dir / f"{index:02d}_{safe_label}.jpg"
            region_image.save(region_path, quality=92)
            fashn["labels"][index]["region_image"] = f"/outputs/{run_id}/fashn_item_regions/{region_path.name}"
        self.make_region_sheet(fashn["region_images"]).save(item_sheet_path, quality=92)

        np.savez_compressed(run_dir / "sam2_masks.npz", masks=sam["masks"].astype(np.uint8))
        payload = {
            "run_id": run_id,
            "device": self.device,
            "image": {
                "width": image.width,
                "height": image.height,
            },
            "images": {
                "original": f"/outputs/{run_id}/{original_path.name}",
                "sam_overlay": f"/outputs/{run_id}/{sam_overlay_path.name}",
                "fashn_overlay": f"/outputs/{run_id}/{fashn_overlay_path.name}",
                "fashn_foreground_blur": f"/outputs/{run_id}/{foreground_path.name}",
                "fashn_foreground_white": f"/outputs/{run_id}/{white_path.name}",
                "fashn_foreground_noise": f"/outputs/{run_id}/{noise_path.name}",
                "fashn_crop_white": f"/outputs/{run_id}/{crop_path.name}",
                "fashn_item_regions_sheet": f"/outputs/{run_id}/{item_sheet_path.name}",
            },
            "sam2": {
                "time_sec": round(sam["time_sec"], 4),
                "num_detections": sam["num_detections"],
                "detections": sam["detections"],
                "raw_masks": f"/outputs/{run_id}/sam2_masks.npz",
            },
            "fashn": {
                "time_sec": round(fashn["time_sec"], 4),
                "num_classes": fashn["num_classes"],
                "foreground_pixel_ratio": fashn["foreground_pixel_ratio"],
                "crop_box": fashn["crop_box"],
                "noise_mean": fashn["noise_mean"],
                "noise_std": fashn["noise_std"],
                "labels": fashn["labels"],
            },
        }
        (run_dir / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return payload


def make_app(comparer: MaskComparer) -> FastAPI:
    app = FastAPI(title="Mask Compare Demo")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return HTML

    @app.post("/compare")
    async def compare(file: UploadFile = File(...)) -> JSONResponse:
        content = await file.read()
        with Image.open(io.BytesIO(content)) as image:
            result = comparer.compare(image, file.filename or "upload")
        return JSONResponse(result)

    @app.get("/outputs/{run_id}/{filename}")
    def output_file(run_id: str, filename: str) -> FileResponse:
        path = comparer.output_dir / run_id / filename
        if not path.exists():
            return JSONResponse({"error": "not found"}, status_code=404)
        return FileResponse(path)

    @app.get("/outputs/{run_id}/{folder}/{filename}")
    def nested_output_file(run_id: str, folder: str, filename: str) -> FileResponse:
        path = comparer.output_dir / run_id / folder / filename
        if not path.exists():
            return JSONResponse({"error": "not found"}, status_code=404)
        return FileResponse(path)

    return app


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare FASHN Human Parser masks vs OWLv2->SAM2 masks in a local web UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--output-dir", type=Path, default=Path("data/mask_compare_demo"))
    parser.add_argument("--box-model-name", default="google/owlv2-base-patch16-ensemble")
    parser.add_argument("--sam-model-name", default="sam2.1_t.pt")
    parser.add_argument("--fashn-model-name", default="fashn-ai/fashn-human-parser")
    parser.add_argument("--box-threshold", type=float, default=0.12)
    parser.add_argument("--max-box-area-ratio", type=float, default=0.82)
    parser.add_argument("--nms-iou-threshold", type=float, default=0.78)
    parser.add_argument("--alpha", type=float, default=0.55)
    parser.add_argument("--labels", nargs="*", default=DEFAULT_LABELS)
    args = parser.parse_args()

    comparer = MaskComparer.load(
        output_dir=args.output_dir,
        labels=args.labels,
        box_model_name=args.box_model_name,
        sam_model_name=args.sam_model_name,
        fashn_model_name=args.fashn_model_name,
        box_threshold=args.box_threshold,
        max_box_area_ratio=args.max_box_area_ratio,
        nms_iou_threshold=args.nms_iou_threshold,
        alpha=args.alpha,
    )

    import uvicorn

    print(f"Open http://{args.host}:{args.port}")
    with tempfile.TemporaryDirectory():
        uvicorn.run(make_app(comparer), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
