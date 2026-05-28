"""Full Vibe Check: classification + nearest neighbor + VLM feedback.

Combines the vibe classifier and VLM scorer into one pipeline.
Two modes:
  1. Quick (no VLM): just vibe prediction + similar images (~400ms)
  2. Full (with VLM): prediction + similar images + VLM scoring/suggestions (~3-5s)

Usage:
    python -m pipeline.inference.full_vibe_check --image outfit.jpg
    python -m pipeline.inference.full_vibe_check --image outfit.jpg --vlm openai
    python -m pipeline.inference.full_vibe_check --video outfit.mp4 --vlm gemini
"""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from pipeline.inference.vibe_check import VibeChecker, VibeCheckResult, extract_video_frames


@dataclass
class FullVibeCheckResult:
    """Complete vibe check with optional VLM feedback."""
    vibe_result: VibeCheckResult
    vlm_feedback: dict | None = None
    total_elapsed_ms: float = 0.0

    def to_dict(self) -> dict:
        out = self.vibe_result.to_dict()
        if self.vlm_feedback:
            out["vlm_feedback"] = self.vlm_feedback
        out["total_elapsed_ms"] = round(self.total_elapsed_ms, 1)
        return out


class FullVibeChecker:
    """Full pipeline: classify + nearest neighbor + optional VLM."""

    def __init__(
        self,
        checker: VibeChecker,
        vlm_scorer=None,
    ):
        self.checker = checker
        self.vlm_scorer = vlm_scorer

    @classmethod
    def from_pretrained(
        cls,
        model_dir: str | Path = "models/vibe_classifier_grouped_fashionsiglip_v1",
        embedding_dir: str | Path = "data/embeddings/fashionsiglip_v1",
        vlm_provider: str | None = None,
        vlm_model: str | None = None,
        device: str | None = None,
        load_gallery: bool = True,
    ) -> "FullVibeChecker":
        checker = VibeChecker.from_pretrained(
            model_dir=model_dir,
            embedding_dir=embedding_dir,
            device=device,
            load_gallery=load_gallery,
        )

        vlm_scorer = None
        if vlm_provider:
            from pipeline.inference.vlm_scorer import VLMScorer
            vlm_scorer = VLMScorer(provider=vlm_provider, model=vlm_model)

        return cls(checker=checker, vlm_scorer=vlm_scorer)

    def check_image(
        self,
        image: Image.Image | str | Path,
        top_k_vibes: int = 5,
        top_k_similar: int = 3,
        use_vlm: bool = True,
    ) -> FullVibeCheckResult:
        t0 = time.perf_counter()

        # Load image once
        if isinstance(image, (str, Path)):
            pil_image = ImageOps.exif_transpose(Image.open(image)).convert("RGB")
        else:
            pil_image = image

        # 1) Vibe classification + nearest neighbor
        vibe_result = self.checker.check(
            pil_image,
            top_k_vibes=top_k_vibes,
            top_k_similar=top_k_similar,
        )

        # 2) VLM scoring (optional)
        vlm_feedback = None
        if use_vlm and self.vlm_scorer and vibe_result.top_vibes:
            primary = vibe_result.top_vibes[0]
            top_vibes_dicts = [
                {"vibe": v.vibe, "confidence": v.confidence}
                for v in vibe_result.top_vibes
            ]
            feedback = self.vlm_scorer.score(
                pil_image,
                vibe=primary.vibe,
                confidence=primary.confidence,
                top_vibes=top_vibes_dicts,
            )
            vlm_feedback = feedback.to_dict()

        total_elapsed = (time.perf_counter() - t0) * 1000

        return FullVibeCheckResult(
            vibe_result=vibe_result,
            vlm_feedback=vlm_feedback,
            total_elapsed_ms=total_elapsed,
        )

    def check_video(
        self,
        video_path: str | Path,
        max_frames: int = 5,
        top_k_vibes: int = 5,
        top_k_similar: int = 3,
        use_vlm: bool = True,
    ) -> FullVibeCheckResult:
        t0 = time.perf_counter()

        frames = extract_video_frames(video_path, max_frames=max_frames)
        if not frames:
            raise ValueError(f"No frames extracted from {video_path}")

        # Use middle frame for VLM (most representative)
        middle_frame = frames[len(frames) // 2]

        # Aggregate classification across frames
        vibe_result = self.checker.check_and_aggregate(
            frames,
            top_k_vibes=top_k_vibes,
            top_k_similar=top_k_similar,
        )

        # VLM on the middle frame
        vlm_feedback = None
        if use_vlm and self.vlm_scorer and vibe_result.top_vibes:
            primary = vibe_result.top_vibes[0]
            top_vibes_dicts = [
                {"vibe": v.vibe, "confidence": v.confidence}
                for v in vibe_result.top_vibes
            ]
            feedback = self.vlm_scorer.score(
                middle_frame,
                vibe=primary.vibe,
                confidence=primary.confidence,
                top_vibes=top_vibes_dicts,
            )
            vlm_feedback = feedback.to_dict()

        total_elapsed = (time.perf_counter() - t0) * 1000

        return FullVibeCheckResult(
            vibe_result=vibe_result,
            vlm_feedback=vlm_feedback,
            total_elapsed_ms=total_elapsed,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Full Vibe Check Pipeline")
    parser.add_argument("--image", type=str, help="Path to outfit image")
    parser.add_argument("--video", type=str, help="Path to outfit video")
    parser.add_argument("--model-dir", type=Path, default=Path("models/vibe_classifier_grouped_fashionsiglip_v1"))
    parser.add_argument("--embedding-dir", type=Path, default=Path("data/embeddings/fashionsiglip_v1"))
    parser.add_argument("--vlm", type=str, default=None, choices=["ollama", "openai", "gemini"],
                        help="VLM provider for scoring (omit for quick mode, default: ollama)")
    parser.add_argument("--vlm-model", type=str, default=None)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--similar", type=int, default=3)
    parser.add_argument("--no-gallery", action="store_true")
    args = parser.parse_args()

    if not args.image and not args.video:
        parser.error("Provide --image or --video")

    print("Loading Full VibeChecker...")
    t0 = time.perf_counter()
    pipeline = FullVibeChecker.from_pretrained(
        model_dir=args.model_dir,
        embedding_dir=args.embedding_dir,
        vlm_provider=args.vlm,
        vlm_model=args.vlm_model,
        load_gallery=not args.no_gallery,
    )
    print(f"Loaded in {time.perf_counter() - t0:.1f}s")

    if args.image:
        result = pipeline.check_image(
            args.image,
            top_k_vibes=args.top_k,
            top_k_similar=args.similar,
            use_vlm=args.vlm is not None,
        )
    else:
        result = pipeline.check_video(
            args.video,
            top_k_vibes=args.top_k,
            top_k_similar=args.similar,
            use_vlm=args.vlm is not None,
        )

    # Pretty print
    print("\n" + "=" * 60)
    print("FULL VIBE CHECK")
    print("=" * 60)
    for v in result.vibe_result.top_vibes:
        bar = "#" * int(v.confidence * 40)
        print(f"  #{v.rank} {v.vibe:<30s} {v.confidence:6.1%} {bar}")

    if result.vibe_result.similar_images:
        print("\nSimilar Outfits:")
        for i, s in enumerate(result.vibe_result.similar_images, 1):
            print(f"  {i}. [{s.vibe}] sim={s.similarity:.3f} -> {s.path}")

    if result.vlm_feedback:
        fb = result.vlm_feedback
        print(f"\nVLM Score: {fb['vibe_score']}/10")
        print(f"Summary: {fb['summary']}")
        print("Strengths:")
        for s in fb["strengths"]:
            print(f"  + {s}")
        print("Weaknesses:")
        for w in fb["weaknesses"]:
            print(f"  - {w}")
        print("Suggestions:")
        for s in fb["suggestions"]:
            print(f"  -> {s}")

    print(f"\nTotal: {result.total_elapsed_ms:.0f}ms")
    print("\nJSON output:")
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
