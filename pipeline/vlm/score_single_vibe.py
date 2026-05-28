from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import ollama

from pipeline.vlm.prelabel import parse_json_response


def build_prompt(vibe: str) -> str:
    return f"""
You are a fashion vibe judge.

User-requested vibe:
{vibe}

Look at the outfit image and judge ONLY this requested vibe.
The requested vibe may be a word, phrase, emoji, or a mix of text and emoji. Interpret it as the user wrote it.
Return ONLY valid JSON in English:
{{
  "requested_vibe": "{vibe}",
  "detected_vibe_phrase": "short phrase for the image's natural vibe",
  "score": 0,
  "reason": "one short reason for the score",
  "suggestion": "one short styling suggestion to better match the requested vibe"
}}

Score is 0-100: how compatible the full outfit is with the requested vibe.
Do not compare against other vibes unless needed in the reason.
Do not use gender stereotypes. Judge clothing, styling, silhouette, color, texture, accessories, and context.
Do not output emojis.
""".strip()

def score_single_vibe(image_path: Path, vibe: str, model: str) -> dict:
    response = ollama.Client().chat(
        model=model,
        messages=[
            {
                "role": "user",
                "content": build_prompt(vibe),
                "images": [str(image_path)],
            }
        ],
        options={"temperature": 0.1, "num_predict": 512},
    )
    return parse_json_response(response["message"]["content"])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--vibe", required=True)
    parser.add_argument("--model", default="qwen2.5vl:7b")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    print(
        json.dumps(
            score_single_vibe(args.image, args.vibe, args.model),
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
