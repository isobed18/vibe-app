from __future__ import annotations

import argparse
import json
from pathlib import Path

import ollama

from pipeline.vlm.prelabel import parse_json_response


def _short_detections(segmentation: dict) -> list[dict]:
    return [
        {
            "id": idx,
            "detected_label": item.get("label"),
            "box": item.get("box"),
            "detector_score": round(float(item.get("score", 0.0)), 4),
        }
        for idx, item in enumerate(segmentation.get("detections", []))
    ]


def build_raw_taxonomy_prompt() -> str:
    return """
You are a fashion image annotator.

Look at the image and return ONLY valid JSON in English.
Do not use markdown.
Do not guess identity, age, ethnicity, or body traits.
Use "menswear", "womenswear", "unisex_or_unclear", or "mixed" for gender_presentation.

Schema:
{
  "is_fashion_image": true,
  "image_type": "full_outfit | flat_lay | product | collage | other",
  "gender_presentation": "menswear | womenswear | unisex_or_unclear | mixed",
  "overall_style_phrase": "short style phrase",
  "taxonomy": {
    "tops": [],
    "bottoms": [],
    "outerwear": [],
    "shoes": [],
    "bags": [],
    "accessories": [],
    "one_piece": [],
    "unknown": []
  },
  "items": [
    {
      "category": "top | bottom | outerwear | shoes | bag | accessory | one_piece | unknown",
      "item_label": "concise fashion label",
      "description": "short item-level fashion description",
      "colors": [],
      "materials_or_textures": [],
      "style_cues": []
    }
  ],
  "notes": "short uncertainty note if needed"
}
""".strip()


def build_segmentation_refinement_prompt(segmentation: dict) -> str:
    detections = _short_detections(segmentation)
    return f"""
You are a fashion item annotator.

You will see the original image. A segmentation model also detected these rough clothing labels and boxes:
{json.dumps(detections, ensure_ascii=False)}

Refine each detected item using the image.
Keep the detector ids. Correct labels only when the image clearly supports it.
Return exactly one refined_items entry for every input detection id, even when confidence is low.
If a detection is likely wrong, keep its id and explain it with category "unknown" and confidence "low".
Write concise fashion labels and short descriptions.
Do not over-explain. Do not invent hidden items.
Do not guess identity, age, ethnicity, or body traits.
Use "menswear", "womenswear", "unisex_or_unclear", or "mixed" for gender_presentation.

Return ONLY valid JSON in English:
{{
  "image_type": "full_outfit | flat_lay | product | collage | other",
  "gender_presentation": "menswear | womenswear | unisex_or_unclear | mixed",
  "overall_style_phrase": "short style phrase",
  "refined_items": [
    {{
      "id": 0,
      "detected_label": "original detector label",
      "refined_label": "more specific fashion label",
      "category": "top | bottom | outerwear | shoes | bag | accessory | one_piece | unknown",
      "description": "short item-level fashion description",
      "colors": [],
      "materials_or_textures": [],
      "style_cues": [],
      "confidence": "low | medium | high"
    }}
  ],
  "missing_obvious_items": [],
  "notes": "short uncertainty note if needed"
}}
""".strip()


def annotate_image(
    image_path: Path,
    model: str,
    segmentation_json: Path | None = None,
    host: str | None = None,
) -> dict:
    client = ollama.Client(host=host) if host else ollama.Client()
    segmentation = None
    if segmentation_json:
        segmentation = json.loads(segmentation_json.read_text(encoding="utf-8"))
        prompt = build_segmentation_refinement_prompt(segmentation)
    else:
        prompt = build_raw_taxonomy_prompt()

    response = client.chat(
        model=model,
        messages=[
            {
                "role": "user",
                "content": prompt,
                "images": [str(image_path)],
            }
        ],
        options={"temperature": 0.1, "num_predict": 1200},
    )
    result = parse_json_response(response["message"]["content"])
    if segmentation is not None:
        result["_input_detections"] = _short_detections(segmentation)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--segmentation-json", type=Path)
    parser.add_argument("--model", default="qwen2.5vl:7b")
    parser.add_argument("--host")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    result = annotate_image(
        image_path=args.image,
        model=args.model,
        segmentation_json=args.segmentation_json,
        host=args.host,
    )
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
