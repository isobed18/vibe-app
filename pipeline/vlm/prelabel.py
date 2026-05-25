from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import jsonschema
import ollama

from pipeline.scraper.db import connect, rows_for_review, update_vlm_fields


DEFAULT_PROMPT_PATH = Path("pipeline/vlm/prompts/vibe_description.txt")
DEFAULT_SCHEMA = {
    "type": "object",
    "required": ["is_fashion_image", "image_type", "description", "suggested_vibes", "quality_flags"],
    "properties": {
        "is_fashion_image": {"type": "boolean"},
        "image_type": {"type": "string"},
        "description": {"type": "string"},
        "gender_presentation": {"type": "string"},
        "visible_items": {"type": "array"},
        "items": {"type": "array"},
        "taxonomy": {"type": "object"},
        "colors": {"type": "array"},
        "materials_or_textures": {"type": "array"},
        "silhouette": {"type": "string"},
        "suggested_vibes": {"type": "array"},
        "negative_vibes": {"type": "array"},
        "quality_flags": {"type": "array"},
        "review_note": {"type": "string"},
    },
}


def parse_json_response(text: str) -> dict:
    cleaned = text.strip()
    if "```json" in cleaned:
        cleaned = cleaned.split("```json", 1)[1].split("```", 1)[0].strip()
    elif cleaned.startswith("```"):
        cleaned = cleaned.split("```", 1)[1].split("```", 1)[0].strip()
    return json.loads(cleaned)


def describe_image(
    image_path: str,
    prompt: str,
    model: str,
    host: str | None = None,
    max_retries: int = 2,
) -> dict:
    client = ollama.Client(host=host) if host else ollama.Client()
    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        retry_note = "" if attempt == 0 else "\nReturn compact JSON only. No markdown. Finish every string and bracket."
        response = client.chat(
            model=model,
            messages=[
                {
                    "role": "user",
                    "content": prompt + retry_note,
                    "images": [image_path],
                }
            ],
            options={"temperature": 0.1, "num_predict": 1024},
        )
        try:
            data = parse_json_response(response["message"]["content"])
            jsonschema.validate(instance=data, schema=DEFAULT_SCHEMA)
            return data
        except Exception as exc:
            last_error = exc
    raise ValueError(f"VLM returned invalid JSON after retries: {last_error}")


def prelabel_pending(
    db_path: Path,
    limit: int,
    model: str,
    prompt_path: Path = DEFAULT_PROMPT_PATH,
    host: str | None = None,
    dry_run: bool = False,
    status: str = "pending",
    vibe: str | None = None,
) -> dict:
    conn = connect(db_path)
    rows = rows_for_review(conn, vibe=vibe, status=status, limit=limit)
    prompt = prompt_path.read_text(encoding="utf-8")
    summary = {"seen": len(rows), "success": 0, "failed": 0}

    for row in rows:
        local_path = row["local_path"]
        if not local_path or not Path(local_path).exists():
            summary["failed"] += 1
            continue
        try:
            result = describe_image(local_path, prompt=prompt, model=model, host=host)
        except Exception as exc:
            print(f"VLM failed for {row['id']}: {exc}")
            summary["failed"] += 1
            continue

        if dry_run:
            print(json.dumps({"id": row["id"], "vlm": result}, ensure_ascii=False, indent=2))
        else:
            update_vlm_fields(
                conn,
                image_id=row["id"],
                description=result.get("description"),
                clothing_type=result.get("image_type"),
                gender_presentation=result.get("gender_presentation"),
                taxonomy_json=json.dumps(result.get("taxonomy"), ensure_ascii=False)
                if result.get("taxonomy") is not None
                else None,
                items_json=json.dumps(result.get("items"), ensure_ascii=False)
                if result.get("items") is not None
                else None,
            )
        summary["success"] += 1

    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=Path("data/scraper.db"))
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--model", default=os.getenv("VLM_MODEL", "qwen2.5-vl:7b"))
    parser.add_argument("--host", default=os.getenv("OLLAMA_HOST"))
    parser.add_argument("--prompt", type=Path, default=DEFAULT_PROMPT_PATH)
    parser.add_argument("--status", default="pending")
    parser.add_argument("--vibe")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    summary = prelabel_pending(
        db_path=args.db,
        limit=args.limit,
        model=args.model,
        prompt_path=args.prompt,
        host=args.host,
        dry_run=args.dry_run,
        status=args.status,
        vibe=args.vibe,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
