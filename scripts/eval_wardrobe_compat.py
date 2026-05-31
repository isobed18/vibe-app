"""
Evaluate wardrobe compatibility quality against Polyvore ground truth.

This is a measurement tool, not a training script. It answers two questions:

1. Does the compatibility scorer rank real Polyvore outfits above mismatched
   outfits with the same slots and gender?
2. In Polyvore fill-in-the-blank tasks, does complementary retrieval put the
   hidden correct item near the top?

Outputs are written under logs/wardrobe_eval/ by default, which is ignored by
git. Use the real Outfit Transformer backend for quality numbers; lightweight
mode is only for fast wiring checks.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import random
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for path in [
    PROJECT_ROOT,
    PROJECT_ROOT / "services/ai-service",
    PROJECT_ROOT / "outfit-transformer",
]:
    as_str = str(path)
    if as_str not in sys.path:
        sys.path.insert(0, as_str)

if os.getenv("OUTFIT_TRANSFORMER_DIR"):
    ot_dir = os.environ["OUTFIT_TRANSFORMER_DIR"]
    if ot_dir not in sys.path:
        sys.path.insert(0, ot_dir)

from PIL import Image  # noqa: E402

from ai_svc.core.outfit_transformer_engine import OutfitTransformerEngine, normalize_category  # noqa: E402
from scripts.polyvore_ingest import default_polyvore_dir, load_categories, load_metadata  # noqa: E402


BACKEND_OT = "outfit_transformer"
BACKEND_LIGHTWEIGHT = "lightweight"
SPLITS = ("disjoint", "nondisjoint")
SUBSETS = ("train", "valid", "test")


@dataclass(frozen=True)
class PolyvoreItem:
    ref: str
    item_id: str
    set_id: str
    index: int
    slot: str
    category: str
    gender: str
    description: str
    image_path: Path


@dataclass(frozen=True)
class EvalOutfit:
    set_id: str
    gender: str
    items: tuple[PolyvoreItem, ...]


def _read_json(path: Path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _item_ref(set_id: str, index: int | str) -> str:
    return f"{set_id}_{index}"


def _known_gender(items: Iterable[PolyvoreItem]) -> str | None:
    genders = {item.gender for item in items if item.gender in {"male", "female"}}
    if len(genders) == 1:
        return next(iter(genders))
    return None


def _description(info: dict, category: str) -> str:
    return (
        str(info.get("title") or "").strip()
        or str(info.get("url_name") or "").strip()
        or str(info.get("description") or "").strip()
        or category
    )


def _build_item(
    polyvore_dir: Path,
    categories: dict,
    metadata: dict,
    set_id: str,
    index: int,
    item_id: str,
) -> PolyvoreItem | None:
    info = metadata.get(item_id)
    if not info:
        return None

    image_path = polyvore_dir / "images" / f"{item_id}.jpg"
    if not image_path.exists():
        return None

    category_id = str(info.get("category_id") or "")
    category_info = categories.get(category_id) or {}
    category = str(category_info.get("main") or info.get("semantic_category") or "").lower()
    if not category:
        return None

    gender = str(category_info.get("gender") or "unknown").lower()
    slot = normalize_category(category)
    return PolyvoreItem(
        ref=_item_ref(set_id, index),
        item_id=item_id,
        set_id=set_id,
        index=index,
        slot=slot,
        category=category,
        gender=gender,
        description=_description(info, category),
        image_path=image_path,
    )


def load_ref_lookup(polyvore_dir: Path, split: str) -> dict[str, PolyvoreItem]:
    categories = load_categories(polyvore_dir)
    metadata = load_metadata(polyvore_dir)
    lookup: dict[str, PolyvoreItem] = {}

    for subset in SUBSETS:
        path = polyvore_dir / split / f"{subset}.json"
        if not path.exists():
            continue
        for outfit in _read_json(path):
            set_id = str(outfit.get("set_id") or "")
            for raw_item in outfit.get("items", []):
                index = int(raw_item.get("index"))
                item_id = str(raw_item.get("item_id") or "")
                item = _build_item(polyvore_dir, categories, metadata, set_id, index, item_id)
                if item:
                    lookup[item.ref] = item

    return lookup


def load_outfits(polyvore_dir: Path, split: str, subset: str, lookup: dict[str, PolyvoreItem]) -> list[EvalOutfit]:
    path = polyvore_dir / split / f"{subset}.json"
    records = _read_json(path)
    outfits: list[EvalOutfit] = []

    for record in records:
        set_id = str(record.get("set_id") or "")
        items = []
        for raw_item in record.get("items", []):
            ref = _item_ref(set_id, raw_item.get("index"))
            item = lookup.get(ref)
            if item:
                items.append(item)
        gender = _known_gender(items)
        if gender and len(items) >= 3:
            outfits.append(EvalOutfit(set_id=set_id, gender=gender, items=tuple(items)))

    return outfits


def build_negative_pool(lookup: dict[str, PolyvoreItem]) -> dict[tuple[str, str], list[PolyvoreItem]]:
    pool: dict[tuple[str, str], list[PolyvoreItem]] = defaultdict(list)
    seen: set[str] = set()
    for item in lookup.values():
        if item.item_id in seen or item.gender not in {"male", "female"}:
            continue
        seen.add(item.item_id)
        pool[(item.gender, item.slot)].append(item)
    return pool


def make_negative_outfit(
    positive: EvalOutfit,
    pool: dict[tuple[str, str], list[PolyvoreItem]],
    rng: random.Random,
) -> tuple[PolyvoreItem, ...] | None:
    used_ids = {item.item_id for item in positive.items}
    negative: list[PolyvoreItem] = []

    for positive_item in positive.items:
        candidates = [
            item
            for item in pool.get((positive.gender, positive_item.slot), [])
            if item.item_id not in used_ids and item.set_id != positive.set_id
        ]
        if not candidates:
            return None
        chosen = rng.choice(candidates)
        negative.append(chosen)
        used_ids.add(chosen.item_id)

    return tuple(negative)


def open_model_item(item: PolyvoreItem) -> dict:
    image = Image.open(item.image_path).convert("RGB")
    image.load()
    return {
        "id": item.ref,
        "category": item.slot,
        "description": item.description,
        "image": image,
    }


def open_model_outfit(items: Iterable[PolyvoreItem]) -> list[dict]:
    return [open_model_item(item) for item in items]


def ensure_backend(engine: OutfitTransformerEngine, backend: str, allow_lightweight_smoke: bool, need_cir: bool) -> None:
    if backend == BACKEND_LIGHTWEIGHT:
        return

    try:
        engine._ensure_imports()
        engine._get_model("compatibility")
        if need_cir:
            engine._get_model("complementary")
    except Exception as exc:
        if allow_lightweight_smoke:
            print(f"[warn] Outfit Transformer unavailable; lightweight smoke fallback allowed: {exc}")
            return
        raise SystemExit(
            "Outfit Transformer backend is required for quality evaluation but is unavailable. "
            "Set OUTFIT_TRANSFORMER_DIR/checkpoints or rerun with --allow-lightweight-smoke."
        ) from exc


def score_outfits(
    engine: OutfitTransformerEngine,
    outfits: list[tuple[PolyvoreItem, ...]],
    backend: str,
    batch_size: int,
) -> list[float]:
    model_outfits = [open_model_outfit(outfit) for outfit in outfits]
    if backend == BACKEND_LIGHTWEIGHT:
        return engine._score_batch_lightweight(model_outfits)
    return engine._score_batch(model_outfits, chunk=batch_size)


def _mean(values: list[float]) -> float:
    return round(statistics.fmean(values), 6) if values else 0.0


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _image_tag(item: PolyvoreItem) -> str:
    src = item.image_path.resolve().as_uri()
    title = html.escape(f"{item.ref} | {item.category} | {item.description}")
    return (
        f'<figure><img src="{src}" alt="{title}">'
        f"<figcaption>{html.escape(item.slot)}<br>{html.escape(item.description[:42])}</figcaption></figure>"
    )


def _outfit_html(items: Iterable[PolyvoreItem]) -> str:
    return '<div class="outfit">' + "".join(_image_tag(item) for item in items) + "</div>"


def write_compatibility_html(path: Path, rows: list[dict], sample_count: int) -> None:
    hard_failures = sorted(rows, key=lambda row: row["negative_score"] - row["positive_score"], reverse=True)[:sample_count]
    best_positive = sorted(rows, key=lambda row: row["positive_score"], reverse=True)[:sample_count]
    weak_positive = sorted(rows, key=lambda row: row["positive_score"])[:sample_count]

    def section(title: str, selected: list[dict]) -> str:
        cards = []
        for row in selected:
            cards.append(
                "<article>"
                f"<h3>{html.escape(title)} | pair {row['pair_id']} | margin {row['margin']:.4f}</h3>"
                f"<p>positive={row['positive_score']:.4f} negative={row['negative_score']:.4f} "
                f"gender={html.escape(row['gender'])}</p>"
                "<div class=\"comparison\"><section><h4>Positive outfit</h4>"
                + _outfit_html(row["positive_items"])
                + "</section><section><h4>Negative outfit</h4>"
                + _outfit_html(row["negative_items"])
                + "</section></div></article>"
            )
        return f"<h2>{html.escape(title)}</h2>" + "\n".join(cards)

    body = "\n".join([
        section("Hard failures", hard_failures),
        section("Highest positive scores", best_positive),
        section("Lowest positive scores", weak_positive),
    ])
    path.write_text(_html_document("Wardrobe Compatibility Eval", body), encoding="utf-8")


def write_fill_blank_html(path: Path, rows: list[dict], sample_count: int) -> None:
    failures = sorted(rows, key=lambda row: row["rank"], reverse=True)[:sample_count]
    cards = []
    for row in failures:
        ranked = [row["candidate_by_ref"][ref] for ref in row["ranked_refs"] if ref in row["candidate_by_ref"]]
        cards.append(
            "<article>"
            f"<h3>Question {row['question_id']} | rank {row['rank']} | target {html.escape(row['target_slot'])}</h3>"
            "<div class=\"comparison\"><section><h4>Seed outfit</h4>"
            + _outfit_html(row["seed_items"])
            + "</section><section><h4>Ranked answers</h4>"
            + _outfit_html(ranked)
            + "</section></div></article>"
        )
    path.write_text(_html_document("Wardrobe Fill Blank Eval", "\n".join(cards)), encoding="utf-8")


def _html_document(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{html.escape(title)}</title>
  <style>
    body {{ background: #101010; color: #f4f4f4; font-family: Arial, sans-serif; margin: 24px; }}
    article {{ border: 1px solid #333; border-radius: 8px; margin: 18px 0; padding: 16px; }}
    .comparison {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }}
    .outfit {{ display: flex; flex-wrap: wrap; gap: 10px; }}
    figure {{ background: #1b1b1b; border: 1px solid #333; margin: 0; padding: 8px; width: 130px; }}
    img {{ background: white; height: 128px; object-fit: contain; width: 128px; }}
    figcaption {{ color: #cfcfcf; font-size: 12px; line-height: 1.25; overflow-wrap: anywhere; }}
    h1, h2 {{ color: #b669ff; }}
  </style>
</head>
<body>
  <h1>{html.escape(title)}</h1>
  {body}
</body>
</html>
"""


def write_pairs_csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "pair_id",
                "set_id",
                "gender",
                "positive_score",
                "negative_score",
                "margin",
                "positive_refs",
                "negative_refs",
                "positive_slots",
                "negative_slots",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "pair_id": row["pair_id"],
                "set_id": row["set_id"],
                "gender": row["gender"],
                "positive_score": row["positive_score"],
                "negative_score": row["negative_score"],
                "margin": row["margin"],
                "positive_refs": " ".join(item.ref for item in row["positive_items"]),
                "negative_refs": " ".join(item.ref for item in row["negative_items"]),
                "positive_slots": " ".join(item.slot for item in row["positive_items"]),
                "negative_slots": " ".join(item.slot for item in row["negative_items"]),
            })


def write_fill_blank_csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "question_id",
                "correct_ref",
                "rank",
                "reciprocal_rank",
                "target_slot",
                "seed_refs",
                "ranked_refs",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "question_id": row["question_id"],
                "correct_ref": row["correct_ref"],
                "rank": row["rank"],
                "reciprocal_rank": row["reciprocal_rank"],
                "target_slot": row["target_slot"],
                "seed_refs": " ".join(item.ref for item in row["seed_items"]),
                "ranked_refs": " ".join(row["ranked_refs"]),
            })


def run_compatibility_eval(args, engine: OutfitTransformerEngine, out_dir: Path) -> dict:
    rng = random.Random(args.seed)
    polyvore_dir = Path(args.polyvore_dir)
    lookup = load_ref_lookup(polyvore_dir, args.split)
    outfits = load_outfits(polyvore_dir, args.split, args.subset, lookup)
    rng.shuffle(outfits)
    pool = build_negative_pool(lookup)

    positives: list[EvalOutfit] = []
    negatives: list[tuple[PolyvoreItem, ...]] = []
    skipped = 0
    for outfit in outfits:
        negative = make_negative_outfit(outfit, pool, rng)
        if negative is None:
            skipped += 1
            continue
        positives.append(outfit)
        negatives.append(negative)
        if len(positives) >= args.limit:
            break

    if not positives:
        raise SystemExit("No evaluable outfits found. Check Polyvore path and split files.")

    positive_scores = score_outfits(engine, [outfit.items for outfit in positives], args.backend, args.batch)
    negative_scores = score_outfits(engine, negatives, args.backend, args.batch)

    rows = []
    margins = []
    wins = 0
    by_gender = Counter()
    for idx, (positive, negative, positive_score, negative_score) in enumerate(
        zip(positives, negatives, positive_scores, negative_scores, strict=True),
        start=1,
    ):
        margin = float(positive_score) - float(negative_score)
        wins += int(margin > 0)
        margins.append(margin)
        by_gender[positive.gender] += 1
        rows.append({
            "pair_id": idx,
            "set_id": positive.set_id,
            "gender": positive.gender,
            "positive_score": float(positive_score),
            "negative_score": float(negative_score),
            "margin": margin,
            "positive_items": positive.items,
            "negative_items": negative,
        })

    write_pairs_csv(out_dir / "pairs.csv", rows)
    write_compatibility_html(out_dir / "failures.html", rows, args.html_samples)

    summary = {
        "mode": "compatibility",
        "split": args.split,
        "subset": args.subset,
        "backend": args.backend,
        "polyvore_dir": str(polyvore_dir),
        "evaluated_pairs": len(rows),
        "skipped_outfits": skipped,
        "gender_counts": dict(by_gender),
        "metrics": {
            "positive_mean": _mean([row["positive_score"] for row in rows]),
            "negative_mean": _mean([row["negative_score"] for row in rows]),
            "mean_margin": _mean(margins),
            "pairwise_accuracy": round(wins / len(rows), 6),
        },
        "artifacts": {
            "pairs_csv": str(out_dir / "pairs.csv"),
            "failures_html": str(out_dir / "failures.html"),
        },
    }
    _write_json(out_dir / "summary.json", summary)
    return summary


def correct_ref_for_question(question: dict) -> str | None:
    question_refs = question.get("question") or []
    if not question_refs:
        return None
    set_id = str(question_refs[0]).split("_", 1)[0]
    blank_position = question.get("blank_position")
    if blank_position is None:
        return None
    return _item_ref(set_id, blank_position)


def run_fill_blank_eval(args, engine: OutfitTransformerEngine, out_dir: Path) -> dict:
    rng = random.Random(args.seed)
    polyvore_dir = Path(args.polyvore_dir)
    lookup = load_ref_lookup(polyvore_dir, args.split)
    path = polyvore_dir / args.split / f"fill_in_blank_{args.subset}.json"
    questions = _read_json(path)
    rng.shuffle(questions)

    rows = []
    skipped = 0
    gender_leaks = 0
    returned_items = 0

    for question_id, question in enumerate(questions, start=1):
        correct_ref = correct_ref_for_question(question)
        answer_refs = [str(ref) for ref in question.get("answers", [])]
        seed_refs = [str(ref) for ref in question.get("question", [])]
        if not correct_ref or correct_ref not in answer_refs:
            skipped += 1
            continue

        seed_items = [lookup[ref] for ref in seed_refs if ref in lookup]
        candidate_items = [lookup[ref] for ref in answer_refs if ref in lookup]
        correct_item = lookup.get(correct_ref)
        if not correct_item or len(seed_items) < 2 or len(candidate_items) < 2:
            skipped += 1
            continue

        seed_gender = _known_gender([*seed_items, correct_item])
        if seed_gender is None:
            skipped += 1
            continue

        model_seed = open_model_outfit(seed_items)
        model_candidates = [open_model_item(item) for item in candidate_items]
        if args.backend == BACKEND_LIGHTWEIGHT:
            ranked = engine._complete_outfit_lightweight(
                model_seed,
                model_candidates,
                target_category=correct_item.slot,
                top_k=len(model_candidates),
            )
        else:
            ranked = engine.complete_outfit(
                model_seed,
                model_candidates,
                target_category=correct_item.slot,
                top_k=len(model_candidates),
            )

        ranked_refs = [str(result.get("item_id")) for result in ranked]
        if correct_ref in ranked_refs:
            rank = ranked_refs.index(correct_ref) + 1
        else:
            rank = len(candidate_items) + 1

        candidate_by_ref = {item.ref: item for item in candidate_items}
        for ref in ranked_refs:
            item = candidate_by_ref.get(ref)
            if not item:
                continue
            returned_items += 1
            gender_leaks += int(item.gender != seed_gender)

        rows.append({
            "question_id": question_id,
            "correct_ref": correct_ref,
            "rank": rank,
            "reciprocal_rank": 1.0 / rank,
            "target_slot": correct_item.slot,
            "seed_items": tuple(seed_items),
            "candidate_by_ref": candidate_by_ref,
            "ranked_refs": ranked_refs,
        })
        if len(rows) >= args.limit:
            break

    if not rows:
        raise SystemExit("No evaluable fill-in-the-blank questions found.")

    write_fill_blank_csv(out_dir / "fill_blank.csv", rows)
    write_fill_blank_html(out_dir / "failures.html", rows, args.html_samples)

    ranks = [row["rank"] for row in rows]
    summary = {
        "mode": "fill_blank",
        "split": args.split,
        "subset": args.subset,
        "backend": args.backend,
        "polyvore_dir": str(polyvore_dir),
        "evaluated_questions": len(rows),
        "skipped_questions": skipped,
        "metrics": {
            "top1_accuracy": round(sum(rank == 1 for rank in ranks) / len(ranks), 6),
            "top2_accuracy": round(sum(rank <= 2 for rank in ranks) / len(ranks), 6),
            "mrr": _mean([row["reciprocal_rank"] for row in rows]),
            "gender_leak_rate": round(gender_leaks / returned_items, 6) if returned_items else 0.0,
        },
        "artifacts": {
            "fill_blank_csv": str(out_dir / "fill_blank.csv"),
            "failures_html": str(out_dir / "failures.html"),
        },
    }
    _write_json(out_dir / "summary.json", summary)
    return summary


def build_output_dir(base_dir: Path, args) -> Path:
    mode = "fill_blank" if args.fill_blank else "compatibility"
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = base_dir / f"{timestamp}_{mode}_{args.split}_{args.subset}_{args.backend}"
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--polyvore-dir", default=str(default_polyvore_dir()))
    parser.add_argument("--split", choices=SPLITS, default="disjoint")
    parser.add_argument("--subset", choices=SUBSETS, default="valid")
    parser.add_argument("--limit", type=int, default=300)
    parser.add_argument("--backend", choices=[BACKEND_OT, BACKEND_LIGHTWEIGHT], default=BACKEND_OT)
    parser.add_argument("--allow-lightweight-smoke", action="store_true")
    parser.add_argument("--fill-blank", action="store_true")
    parser.add_argument("--seed", type=int, default=442)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--html-samples", type=int, default=20)
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "wardrobe_eval"))
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.limit <= 0:
        raise SystemExit("--limit must be positive")

    engine = OutfitTransformerEngine()
    ensure_backend(
        engine,
        args.backend,
        args.allow_lightweight_smoke,
        need_cir=args.fill_blank,
    )

    out_dir = build_output_dir(Path(args.output_dir), args)
    if args.fill_blank:
        summary = run_fill_blank_eval(args, engine, out_dir)
    else:
        summary = run_compatibility_eval(args, engine, out_dir)

    print(json.dumps(summary["metrics"], indent=2))
    print(f"Wrote eval artifacts to {out_dir}")


if __name__ == "__main__":
    main()
