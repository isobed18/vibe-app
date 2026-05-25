from __future__ import annotations

import argparse
import json
from pathlib import Path

import ollama

from pipeline.vlm.prelabel import parse_json_response


DEFAULT_VIBES = ["streetwear", "skater", "y2k", "techwear", "old_money", "clean_girl"]


def build_prompt(vibes: list[str], language: str = "Turkish") -> str:
    score_rows = ",\n    ".join(
        f'{{"vibe": "{vibe}", "score": 0, "reason": "short reason"}}'
        for vibe in vibes
    )
    return f"""
You are a fashion vibe judge. Look at the outfit image.
Return ONLY valid JSON in {language} with this schema:
{{
  "free_vibe": "short vibe phrase",
  "one_sentence": "one short sentence describing the style",
  "scores": [
    {score_rows}
  ],
  "best_match": "vibe name",
  "suggestion": "one short styling suggestion"
}}
Score means how compatible the full outfit is with that vibe, from 0 to 100.
Be direct and concise.
""".strip()


def score_image(
    image_path: Path,
    vibes: list[str],
    model: str,
    language: str = "Turkish",
) -> dict:
    response = ollama.Client().chat(
        model=model,
        messages=[
            {
                "role": "user",
                "content": build_prompt(vibes, language=language),
                "images": [str(image_path)],
            }
        ],
        options={"temperature": 0.1, "num_predict": 768},
    )
    return parse_json_response(response["message"]["content"])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--model", default="qwen2.5vl:7b")
    parser.add_argument("--vibes", nargs="+", default=DEFAULT_VIBES)
    parser.add_argument("--language", default="Turkish")
    args = parser.parse_args()

    print(
        json.dumps(
            score_image(args.image, args.vibes, model=args.model, language=args.language),
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

