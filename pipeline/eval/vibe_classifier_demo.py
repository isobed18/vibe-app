"""Local web/CLI demo for grouped vibe classifier inference.

The model path defaults to the current strongest baseline:
FashionSigLIP image embeddings + supervised grouped classifier.

Examples:
    python -m pipeline.eval.vibe_classifier_demo --image "C:/path/image.jpg"
    python -m pipeline.eval.vibe_classifier_demo --host 127.0.0.1 --port 8765
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import open_clip
import torch
from fastapi import FastAPI, File, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from PIL import Image, ImageOps

from pipeline.train.train_vibe_classifier_grouped import VibeClassifier
from pipeline.train.train_vibe_triplet_grouped import load_group_mapping, remap_dataset


DEFAULT_BACKBONE = "hf-hub:Marqo/marqo-fashionSigLIP"
DEFAULT_CLASSIFIER = Path("models/vibe_classifier_grouped_fashionsiglip_v1/best_model.pt")


HTML = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Vibe Classifier Demo</title>
  <style>
    :root { color-scheme: light dark; font-family: Inter, system-ui, -apple-system, Segoe UI, sans-serif; }
    body { margin: 0; background: #101214; color: #f2f2ef; }
    main { max-width: 1180px; margin: 0 auto; padding: 28px; }
    h1 { font-size: 24px; margin: 0 0 18px; font-weight: 650; }
    .grid { display: grid; grid-template-columns: minmax(280px, 420px) 1fr; gap: 24px; align-items: start; }
    .panel { border: 1px solid #30353b; background: #171a1e; border-radius: 8px; padding: 16px; }
    .drop { display: grid; place-items: center; min-height: 180px; border: 1px dashed #59616a; border-radius: 8px; cursor: pointer; text-align: center; padding: 18px; }
    .drop:hover { border-color: #9aa7b6; background: #1c2025; }
    input { display: none; }
    img { width: 100%; max-height: 720px; object-fit: contain; border-radius: 6px; background: #0b0d0f; }
    .bars { display: grid; gap: 14px; }
    .row { display: grid; grid-template-columns: 190px 1fr 70px; gap: 10px; align-items: center; }
    .name { font-size: 14px; color: #f2f2ef; overflow-wrap: anywhere; }
    .bar { height: 12px; background: #2a3036; border-radius: 999px; overflow: hidden; }
    .fill { height: 100%; background: #78b7ff; width: 0%; }
    .pct { font-variant-numeric: tabular-nums; color: #d9e2ea; text-align: right; }
    .pred { display: grid; gap: 8px; }
    .examples { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin-left: 200px; }
    .examples img { aspect-ratio: 3 / 4; width: 100%; max-height: none; object-fit: cover; border: 1px solid #313842; }
    .caption { font-size: 11px; color: #aeb8c2; margin-top: 3px; overflow-wrap: anywhere; }
    .meta { color: #aeb8c2; font-size: 13px; line-height: 1.5; margin-top: 14px; }
    pre { white-space: pre-wrap; word-break: break-word; background: #0b0d0f; border-radius: 6px; padding: 12px; color: #ccd7e0; max-height: 320px; overflow: auto; }
    button { display: inline-flex; align-items: center; gap: 8px; border: 1px solid #3a424b; background: #222831; color: #fff; padding: 10px 12px; border-radius: 6px; cursor: pointer; }
    button:hover { background: #2b333d; }
    @media (max-width: 840px) { .grid { grid-template-columns: 1fr; } }
  </style>
</head>
<body>
  <main>
    <h1>Grouped Vibe Classifier</h1>
    <div class="grid">
      <section class="panel">
        <label class="drop" for="file">
          <div>
            <strong>Upload an outfit image</strong><br />
            <span class="meta">FashionSigLIP image encoder + grouped classifier</span>
          </div>
        </label>
        <input id="file" type="file" accept="image/*" />
        <div style="height:14px"></div>
        <img id="preview" alt="" />
      </section>
      <section class="panel">
        <div class="bars" id="bars"></div>
        <div class="meta" id="meta">Waiting for an image.</div>
        <div style="height:14px"></div>
        <button id="copy" type="button">Copy JSON</button>
        <div style="height:10px"></div>
        <pre id="json">{}</pre>
      </section>
    </div>
  </main>
  <script>
    const fileInput = document.getElementById("file");
    const preview = document.getElementById("preview");
    const bars = document.getElementById("bars");
    const meta = document.getElementById("meta");
    const jsonBox = document.getElementById("json");
    const copy = document.getElementById("copy");
    let lastJson = {};

    function render(result) {
      lastJson = result;
      bars.innerHTML = "";
      for (const [index, item] of result.top_predictions.entries()) {
        const pred = document.createElement("div");
        pred.className = "pred";
        const row = document.createElement("div");
        row.className = "row";
        row.innerHTML = `<div class="name">${item.group}</div><div class="bar"><div class="fill" style="width:${item.percent}%"></div></div><div class="pct">${item.percent.toFixed(2)}%</div>`;
        pred.appendChild(row);
        if (index < 3 && item.examples && item.examples.length) {
          const examples = document.createElement("div");
          examples.className = "examples";
          for (const ex of item.examples) {
            const card = document.createElement("div");
            card.innerHTML = `<img src="${ex.url}" alt="${ex.raw_vibe}"><div class="caption">${ex.raw_vibe}</div>`;
            examples.appendChild(card);
          }
          pred.appendChild(examples);
        }
        bars.appendChild(pred);
      }
      meta.textContent = `Top prediction: ${result.predicted_group} · confidence ${result.confidence_percent.toFixed(2)}% · device ${result.device}`;
      jsonBox.textContent = JSON.stringify(result, null, 2);
    }

    async function run(file) {
      preview.src = URL.createObjectURL(file);
      meta.textContent = "Running inference...";
      bars.innerHTML = "";
      const form = new FormData();
      form.append("file", file);
      const response = await fetch("/predict", { method: "POST", body: form });
      if (!response.ok) {
        const text = await response.text();
        throw new Error(text);
      }
      render(await response.json());
    }

    fileInput.addEventListener("change", async () => {
      const file = fileInput.files[0];
      if (!file) return;
      try { await run(file); } catch (err) { meta.textContent = String(err); }
    });

    copy.addEventListener("click", async () => {
      await navigator.clipboard.writeText(JSON.stringify(lastJson, null, 2));
    });
  </script>
</body>
</html>"""


@dataclass
class Predictor:
    backbone_name: str
    classifier_path: Path
    device: str
    clip_model: Any
    preprocess: Any
    classifier: VibeClassifier
    idx_to_group: dict[int, str]
    examples_by_group: dict[str, list[dict]]
    example_paths: dict[str, Path]

    @classmethod
    def load(
        cls,
        backbone_name: str,
        classifier_path: Path,
        embedding_dir: Path,
        groups_yaml: Path,
        examples_per_class: int,
    ) -> "Predictor":
        device = "cuda" if torch.cuda.is_available() else "cpu"
        clip_model, _, preprocess = open_clip.create_model_and_transforms(backbone_name)
        clip_model = clip_model.to(device).eval()

        checkpoint = torch.load(classifier_path, map_location="cpu", weights_only=False)
        config = checkpoint["config"]
        classifier = VibeClassifier(
            input_dim=config["input_dim"],
            num_classes=config["num_classes"],
            hidden_dim=config["hidden_dim"],
            dropout=config["dropout"],
            kind=config["kind"],
        )
        classifier.load_state_dict(checkpoint["model_state_dict"])
        classifier = classifier.to(device).eval()
        idx_to_group = {idx: group for group, idx in checkpoint["vibe_to_idx"].items()}
        examples_by_group, example_paths = build_examples(
            classifier=classifier,
            embedding_dir=embedding_dir,
            groups_yaml=groups_yaml,
            idx_to_group=idx_to_group,
            device=device,
            examples_per_class=examples_per_class,
        )

        return cls(
            backbone_name=backbone_name,
            classifier_path=classifier_path,
            device=device,
            clip_model=clip_model,
            preprocess=preprocess,
            classifier=classifier,
            idx_to_group=idx_to_group,
            examples_by_group=examples_by_group,
            example_paths=example_paths,
        )

    @torch.inference_mode()
    def predict_image(self, image: Image.Image, top_k: int = 5) -> dict:
        image = ImageOps.exif_transpose(image).convert("RGB")
        pixels = self.preprocess(image).unsqueeze(0).to(self.device)
        embedding = self.clip_model.encode_image(pixels, normalize=True).float()
        logits = self.classifier(embedding)[0]
        probs = torch.softmax(logits, dim=0)
        top_k = min(top_k, len(self.idx_to_group))
        top = probs.topk(top_k)
        top_predictions = []
        for rank, (prob, idx) in enumerate(zip(top.values.tolist(), top.indices.tolist(), strict=False)):
            group = self.idx_to_group[int(idx)]
            top_predictions.append(
                {
                    "group": group,
                    "probability": float(prob),
                    "percent": float(prob) * 100,
                    "logit": float(logits[int(idx)].item()),
                    "examples": self.examples_by_group.get(group, []) if rank < 3 else [],
                }
            )

        return {
            "predicted_group": top_predictions[0]["group"],
            "confidence": top_predictions[0]["probability"],
            "confidence_percent": top_predictions[0]["percent"],
            "top_predictions": top_predictions,
            "backbone": self.backbone_name,
            "classifier_path": str(self.classifier_path),
            "device": self.device,
            "note": "Softmax confidence is not calibrated; use ranking and margins, not raw confidence, for decisions.",
        }

    def predict_path(self, image_path: Path, top_k: int = 5) -> dict:
        with Image.open(image_path) as image:
            result = self.predict_image(image, top_k=top_k)
        result["image_path"] = str(image_path)
        return result


def build_examples(
    classifier: VibeClassifier,
    embedding_dir: Path,
    groups_yaml: Path,
    idx_to_group: dict[int, str],
    device: str,
    examples_per_class: int,
) -> tuple[dict[str, list[dict]], dict[str, Path]]:
    """Pick high-confidence correct test examples for each group."""
    if examples_per_class <= 0 or not (embedding_dir / "test.pt").exists():
        return {}, {}

    mapping = load_group_mapping(groups_yaml)
    data = remap_dataset(embedding_dir / "test.pt", mapping)
    classifier.eval()
    with torch.inference_mode():
        logits = classifier(data["embeddings"].float().to(device)).cpu()
        probs = torch.softmax(logits, dim=1)
        confs, preds = probs.max(dim=1)

    labels = data["vibe_indices"]
    candidates: dict[str, list[tuple[float, int]]] = {group: [] for group in idx_to_group.values()}
    fallback: dict[str, list[tuple[float, int]]] = {group: [] for group in idx_to_group.values()}
    for i, label in enumerate(labels.tolist()):
        true_group = idx_to_group[int(label)]
        fallback[true_group].append((float(probs[i, label]), i))
        if int(preds[i]) == int(label):
            candidates[true_group].append((float(confs[i]), i))

    examples_by_group: dict[str, list[dict]] = {}
    example_paths: dict[str, Path] = {}
    counter = 0
    for group in sorted(idx_to_group.values()):
        chosen = sorted(candidates[group], reverse=True)[:examples_per_class]
        if len(chosen) < examples_per_class:
            chosen += sorted(fallback[group], reverse=True)[: examples_per_class - len(chosen)]
        examples = []
        seen_paths = set()
        for score, i in chosen:
            path = Path(data["paths"][i]).resolve()
            if path in seen_paths or not path.exists():
                continue
            seen_paths.add(path)
            example_id = f"ex{counter}"
            counter += 1
            example_paths[example_id] = path
            examples.append(
                {
                    "id": example_id,
                    "url": f"/example/{example_id}",
                    "raw_vibe": data["original_vibes"][i],
                    "group": group,
                    "score": round(score, 6),
                }
            )
        examples_by_group[group] = examples
    return examples_by_group, example_paths


def make_app(predictor: Predictor, top_k: int) -> FastAPI:
    app = FastAPI(title="Grouped Vibe Classifier Demo")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return HTML

    @app.post("/predict")
    async def predict(file: UploadFile = File(...)) -> JSONResponse:
        content = await file.read()
        with Image.open(io.BytesIO(content)) as image:
            result = predictor.predict_image(image, top_k=top_k)
        result["filename"] = file.filename
        result["image_base64"] = base64.b64encode(content[:0]).decode("ascii")
        return JSONResponse(result)

    @app.get("/example/{example_id}")
    def example(example_id: str) -> FileResponse:
        path = predictor.example_paths.get(example_id)
        if path is None:
            return JSONResponse({"error": "example not found"}, status_code=404)
        return FileResponse(path)

    return app


def main() -> int:
    parser = argparse.ArgumentParser(description="Run grouped vibe classifier on an image or as a local web demo.")
    parser.add_argument("--image", type=Path, default=None, help="Optional image path for one-shot CLI inference.")
    parser.add_argument("--backbone", default=DEFAULT_BACKBONE)
    parser.add_argument("--classifier", type=Path, default=DEFAULT_CLASSIFIER)
    parser.add_argument("--embedding-dir", type=Path, default=Path("data/embeddings/fashionsiglip_v1"))
    parser.add_argument("--groups-yaml", type=Path, default=Path("pipeline/taxonomy/vibe_groups_v2.yaml"))
    parser.add_argument("--examples-per-class", type=int, default=4)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    predictor = Predictor.load(
        args.backbone,
        args.classifier,
        embedding_dir=args.embedding_dir,
        groups_yaml=args.groups_yaml,
        examples_per_class=args.examples_per_class,
    )
    if args.image is not None:
        print(json.dumps(predictor.predict_path(args.image, top_k=args.top_k), ensure_ascii=False, indent=2))
        return 0

    import uvicorn

    app = make_app(predictor, top_k=args.top_k)
    print(f"Open http://{args.host}:{args.port}")
    with tempfile.TemporaryDirectory():
        uvicorn.run(app, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
