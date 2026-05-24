from __future__ import annotations

import argparse
from pathlib import Path

import yaml


REQUIRED_FIELDS = {
    "id",
    "display_name",
    "positive_cues",
    "negative_cues",
    "ambiguous_with",
    "queries",
}


def validate_taxonomy(path: Path) -> list[str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    errors: list[str] = []

    if not isinstance(data, dict) or not isinstance(data.get("vibes"), list):
        return ["taxonomy must contain a top-level 'vibes' list"]

    seen: set[str] = set()
    for index, vibe in enumerate(data["vibes"], start=1):
        if not isinstance(vibe, dict):
            errors.append(f"vibe #{index} must be an object")
            continue

        missing = REQUIRED_FIELDS - set(vibe)
        if missing:
            errors.append(f"{vibe.get('id', f'vibe #{index}')} missing: {sorted(missing)}")

        vibe_id = vibe.get("id")
        if not vibe_id:
            errors.append(f"vibe #{index} has empty id")
        elif vibe_id in seen:
            errors.append(f"duplicate vibe id: {vibe_id}")
        else:
            seen.add(vibe_id)

        for field in ("positive_cues", "negative_cues", "queries"):
            values = vibe.get(field, [])
            if not isinstance(values, list) or len(values) < 3:
                errors.append(f"{vibe_id}.{field} must contain at least 3 items")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    args = parser.parse_args()

    errors = validate_taxonomy(args.path)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1

    print(f"OK: {args.path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
