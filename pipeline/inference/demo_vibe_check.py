"""Demo: Two-version Vibe Check test.

Version 1 (Quick): Image -> FashionSigLIP -> CE MLP -> vibe + similar image (~400ms)
Version 2 (Full):  Image -> FashionSigLIP -> CE MLP -> vibe + similar image + VLM scoring (~3-5s)

Runs on multiple test images from different vibes to show accuracy.

Usage:
    python -m pipeline.inference.demo_vibe_check
    python -m pipeline.inference.demo_vibe_check --vlm openai
    python -m pipeline.inference.demo_vibe_check --vlm gemini --num-per-vibe 2
"""
from __future__ import annotations

import argparse
import json
import os
import random
import time
from pathlib import Path

from pipeline.inference.vibe_check import VibeChecker


# Map raw folder names to expected group predictions
VIBE_TO_GROUP = {
    "streetwear": "streetwear",
    "mens_streetwear": "streetwear",
    "gorpcore": "gorpcore_and_techwear",
    "techwear": "gorpcore_and_techwear",
    "old_money": "high_end_classy",
    "parisian_chic": "high_end_classy",
    "dark_academia": "academia_and_preppy",
    "preppy": "academia_and_preppy",
    "minimalist": "clean_minimalist",
    "normcore": "clean_minimalist",
    "grunge": "grunge_and_biker",
    "biker": "grunge_and_biker",
    "resort_wear": "coastal_and_resort",
    "coastal_grandmother": "coastal_and_resort",
    "coquette": "soft_coquette",
    "balletcore": "soft_coquette",
    "western": "retro_americana",
    "bohemian": "boho_artistic",
    "athleisure": "athleisure",
    "clubwear": "clubwear_maximalist",
    "hijabi_style": "modest_hijabi",
    "archive_fashion": "archive_fashion",
}


def pick_test_images(raw_dir: Path, num_per_vibe: int = 1) -> list[dict]:
    """Pick random test images from different vibe folders."""
    test_images = []
    for vibe_folder, expected_group in VIBE_TO_GROUP.items():
        vibe_path = raw_dir / vibe_folder
        if not vibe_path.exists():
            continue
        images = [f for f in vibe_path.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
        if not images:
            continue
        picks = random.sample(images, min(num_per_vibe, len(images)))
        for p in picks:
            test_images.append({
                "path": str(p),
                "source_vibe": vibe_folder,
                "expected_group": expected_group,
            })
    return test_images


def run_demo(
    checker: VibeChecker,
    test_images: list[dict],
    vlm_scorer=None,
) -> dict:
    """Run demo on test images and collect results."""
    results = []
    correct = 0

    for i, item in enumerate(test_images, 1):
        # Quick vibe check
        result = checker.check(
            item["path"],
            top_k_vibes=5,
            top_k_similar=1,
        )

        predicted = result.top_vibes[0].vibe if result.top_vibes else "unknown"
        confidence = result.top_vibes[0].confidence if result.top_vibes else 0.0
        is_correct = predicted == item["expected_group"]
        if is_correct:
            correct += 1

        entry = {
            "source_vibe": item["source_vibe"],
            "expected": item["expected_group"],
            "predicted": predicted,
            "confidence": round(confidence, 3),
            "correct": is_correct,
            "inference_ms": round(result.elapsed_ms, 1),
        }

        # Top-3 predictions
        entry["top3"] = [
            {"vibe": v.vibe, "confidence": round(v.confidence, 3)}
            for v in result.top_vibes[:3]
        ]

        # Similar image
        if result.similar_images:
            entry["similar"] = result.similar_images[0].path

        # VLM scoring (Version 2)
        if vlm_scorer:
            try:
                from pipeline.inference.vlm_scorer import VLMScorer
                top_vibes_dicts = [
                    {"vibe": v.vibe, "confidence": v.confidence}
                    for v in result.top_vibes
                ]
                feedback = vlm_scorer.score(
                    item["path"],
                    vibe=predicted,
                    confidence=confidence,
                    top_vibes=top_vibes_dicts,
                )
                entry["vlm"] = feedback.to_dict()
            except Exception as exc:
                entry["vlm_error"] = str(exc)

        results.append(entry)

        # Progress
        mark = "OK" if is_correct else "MISS"
        print(f"  [{i}/{len(test_images)}] {mark} {item['source_vibe']:<25s} -> {predicted:<30s} ({confidence:.0%}) {result.elapsed_ms:.0f}ms")

    accuracy = correct / len(test_images) if test_images else 0
    return {
        "total": len(test_images),
        "correct": correct,
        "accuracy": round(accuracy, 3),
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Vibe Check Demo - Two Versions")
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--model-dir", type=Path, default=Path("models/vibe_classifier_grouped_fashionsiglip_v1"))
    parser.add_argument("--embedding-dir", type=Path, default=Path("data/embeddings/fashionsiglip_v1"))
    parser.add_argument("--num-per-vibe", type=int, default=1)
    parser.add_argument("--vlm", type=str, default=None, choices=["ollama", "openai", "gemini"])
    parser.add_argument("--vlm-model", type=str, default=None)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    random.seed(args.seed)

    # Pick test images
    test_images = pick_test_images(args.raw_dir, args.num_per_vibe)
    print(f"Selected {len(test_images)} test images from {len(VIBE_TO_GROUP)} vibes")

    # Load model
    print("\nLoading VibeChecker...")
    t0 = time.perf_counter()
    checker = VibeChecker.from_pretrained(
        model_dir=args.model_dir,
        embedding_dir=args.embedding_dir,
        load_gallery=True,
    )
    print(f"Loaded in {time.perf_counter()-t0:.1f}s (gallery: {len(checker.ref_paths)} images)")

    # Version 1: Quick mode
    print("\n" + "=" * 70)
    print("VERSION 1: QUICK VIBE CHECK (classification + nearest neighbor)")
    print("=" * 70)
    v1_results = run_demo(checker, test_images)
    print(f"\nAccuracy: {v1_results['correct']}/{v1_results['total']} ({v1_results['accuracy']:.0%})")

    # Version 2: With VLM (if provider given)
    v2_results = None
    if args.vlm:
        print("\n" + "=" * 70)
        print(f"VERSION 2: FULL VIBE CHECK (+ VLM scoring via {args.vlm})")
        print("=" * 70)
        from pipeline.inference.vlm_scorer import VLMScorer
        vlm_scorer = VLMScorer(provider=args.vlm, model=args.vlm_model)
        v2_results = run_demo(checker, test_images, vlm_scorer=vlm_scorer)
        print(f"\nAccuracy: {v2_results['correct']}/{v2_results['total']} ({v2_results['accuracy']:.0%})")

    # Summary
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"  Version 1 (Quick): {v1_results['accuracy']:.0%} accuracy, ~{sum(r['inference_ms'] for r in v1_results['results'])/len(v1_results['results']):.0f}ms avg")
    if v2_results:
        print(f"  Version 2 (Full):  {v2_results['accuracy']:.0%} accuracy + VLM feedback")

    # Save results
    output = {
        "version1_quick": v1_results,
        "version2_full": v2_results,
    }
    output_path = Path("models/vibe_classifier_grouped_fashionsiglip_v1/demo_results.json")
    output_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nResults saved to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
