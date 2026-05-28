"""Vibe Check inference pipeline.

Takes an image (or video frame) -> FashionSigLIP embedding -> CE MLP classifier
-> vibe prediction with confidence + nearest dataset image.

Usage (CLI demo):
    python -m pipeline.inference.vibe_check --image path/to/outfit.jpg
    python -m pipeline.inference.vibe_check --image path/to/outfit.jpg --top-k 3 --show-similar

Usage (Python):
    from pipeline.inference.vibe_check import VibeChecker
    checker = VibeChecker.from_pretrained("models/vibe_classifier_grouped_fashionsiglip_v1")
    result = checker.check(image_path)
"""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps

# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class VibeResult:
    """Single vibe prediction result."""
    vibe: str
    confidence: float
    rank: int

@dataclass
class SimilarImage:
    """A similar image from the reference dataset."""
    path: str
    vibe: str
    similarity: float

@dataclass
class VibeCheckResult:
    """Full output of a vibe check."""
    top_vibes: list[VibeResult]
    similar_images: list[SimilarImage]
    embedding: np.ndarray | None = field(default=None, repr=False)
    elapsed_ms: float = 0.0

    def to_dict(self) -> dict:
        return {
            "top_vibes": [
                {"vibe": v.vibe, "confidence": round(v.confidence, 4), "rank": v.rank}
                for v in self.top_vibes
            ],
            "similar_images": [
                {"path": s.path, "vibe": s.vibe, "similarity": round(s.similarity, 4)}
                for s in self.similar_images
            ],
            "elapsed_ms": round(self.elapsed_ms, 1),
        }


# ---------------------------------------------------------------------------
# Classifier wrapper (just the MLP head)
# ---------------------------------------------------------------------------

class VibeClassifierHead(torch.nn.Module):
    def __init__(self, input_dim: int, num_classes: int, hidden_dim: int, dropout: float):
        super().__init__()
        self.net = torch.nn.Sequential(
            torch.nn.LayerNorm(input_dim),
            torch.nn.Linear(input_dim, hidden_dim),
            torch.nn.GELU(),
            torch.nn.Dropout(dropout),
            torch.nn.Linear(hidden_dim, num_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


# ---------------------------------------------------------------------------
# Main pipeline class
# ---------------------------------------------------------------------------

class VibeChecker:
    """End-to-end vibe check: image -> embedding -> classify -> nearest neighbor."""

    def __init__(
        self,
        clip_model,
        clip_preprocess,
        classifier: VibeClassifierHead,
        idx_to_vibe: dict[int, str],
        ref_embeddings: torch.Tensor | None = None,
        ref_paths: list[str] | None = None,
        ref_vibes: list[str] | None = None,
        device: str = "cuda",
    ):
        self.device = device
        self.clip_model = clip_model
        self.clip_preprocess = clip_preprocess
        self.classifier = classifier.to(device).eval()
        self.idx_to_vibe = idx_to_vibe
        self.vibe_to_idx = {v: k for k, v in idx_to_vibe.items()}

        # Reference gallery for nearest-neighbor lookup
        if ref_embeddings is not None:
            self.ref_embeddings = ref_embeddings.float().to(device)
            self.ref_embeddings = self.ref_embeddings / self.ref_embeddings.norm(dim=1, keepdim=True)
        else:
            self.ref_embeddings = None
        self.ref_paths = ref_paths or []
        self.ref_vibes = ref_vibes or []

    @classmethod
    def from_pretrained(
        cls,
        model_dir: str | Path,
        embedding_dir: str | Path = "data/embeddings/fashionsiglip_v1",
        clip_model_name: str = "hf-hub:Marqo/marqo-fashionSigLIP",
        device: str | None = None,
        load_gallery: bool = True,
    ) -> "VibeChecker":
        """Load everything from saved artifacts."""
        model_dir = Path(model_dir)
        embedding_dir = Path(embedding_dir)

        if device is None:
            device = "cuda" if torch.cuda.is_available() else "cpu"

        # 1) Load CLIP backbone
        import open_clip
        clip_model, _, clip_preprocess = open_clip.create_model_and_transforms(clip_model_name)
        clip_model = clip_model.to(device).eval()

        # 2) Load classifier head
        ckpt = torch.load(model_dir / "best_model.pt", map_location="cpu", weights_only=False)
        cfg = ckpt["config"]
        classifier = VibeClassifierHead(
            input_dim=cfg["input_dim"],
            num_classes=cfg["num_classes"],
            hidden_dim=cfg["hidden_dim"],
            dropout=0.0,  # no dropout at inference
        )
        classifier.load_state_dict(ckpt["model_state_dict"])
        idx_to_vibe = {int(k): v for k, v in enumerate(ckpt["vibe_to_idx"].keys())}

        # 3) Load reference gallery for nearest-neighbor
        ref_embeddings = None
        ref_paths = []
        ref_vibes = []
        if load_gallery:
            # Load group mapping for vibe->group remapping
            group_mapping = ckpt.get("group_mapping", {})
            for split_name in ["train", "val"]:
                pt_path = embedding_dir / f"{split_name}.pt"
                if pt_path.exists():
                    data = torch.load(pt_path, map_location="cpu", weights_only=False)
                    embs = data["embeddings"].float()
                    paths = data["paths"]
                    vibes = data["vibes"]
                    if ref_embeddings is None:
                        ref_embeddings = embs
                    else:
                        ref_embeddings = torch.cat([ref_embeddings, embs], dim=0)
                    ref_paths.extend(paths)
                    # Remap vibes to groups
                    ref_vibes.extend(group_mapping.get(v, v) for v in vibes)

        return cls(
            clip_model=clip_model,
            clip_preprocess=clip_preprocess,
            classifier=classifier,
            idx_to_vibe=idx_to_vibe,
            ref_embeddings=ref_embeddings,
            ref_paths=ref_paths,
            ref_vibes=ref_vibes,
            device=device,
        )

    @torch.inference_mode()
    def embed_image(self, image: Image.Image) -> torch.Tensor:
        """Extract FashionSigLIP embedding for a single image."""
        pixel_values = self.clip_preprocess(image).unsqueeze(0).to(self.device)
        with torch.autocast(device_type="cuda", dtype=torch.float16, enabled=self.device == "cuda"):
            features = self.clip_model.encode_image(pixel_values)
        features = features.float()
        features = features / features.norm(dim=1, keepdim=True)
        return features.squeeze(0)  # (768,)

    @torch.inference_mode()
    def classify(self, embedding: torch.Tensor, top_k: int = 5) -> list[VibeResult]:
        """Run classifier head on an embedding."""
        logits = self.classifier(embedding.unsqueeze(0).to(self.device))
        probs = torch.softmax(logits, dim=1).squeeze(0).cpu()
        top_k = min(top_k, len(self.idx_to_vibe))
        values, indices = probs.topk(top_k)
        results = []
        for rank, (conf, idx) in enumerate(zip(values.tolist(), indices.tolist()), start=1):
            results.append(VibeResult(
                vibe=self.idx_to_vibe[idx],
                confidence=conf,
                rank=rank,
            ))
        return results

    @torch.inference_mode()
    def find_similar(
        self,
        embedding: torch.Tensor,
        predicted_vibe: str | None = None,
        top_k: int = 5,
        same_vibe_only: bool = True,
    ) -> list[SimilarImage]:
        """Find nearest neighbors in the reference gallery."""
        if self.ref_embeddings is None:
            return []

        query = embedding.float().to(self.device)
        query = query / query.norm()

        # Cosine similarity (embeddings are already normalized)
        sims = torch.mv(self.ref_embeddings, query)  # (N,)

        if same_vibe_only and predicted_vibe:
            # Mask to only same-vibe images
            mask = torch.tensor(
                [1.0 if v == predicted_vibe else 0.0 for v in self.ref_vibes],
                device=self.device,
            )
            sims = sims * mask + (1 - mask) * (-1.0)

        top_k = min(top_k, len(self.ref_paths))
        values, indices = sims.topk(top_k)

        results = []
        for sim, idx in zip(values.tolist(), indices.tolist()):
            results.append(SimilarImage(
                path=self.ref_paths[idx],
                vibe=self.ref_vibes[idx],
                similarity=sim,
            ))
        return results

    def check(
        self,
        image: Image.Image | str | Path,
        top_k_vibes: int = 5,
        top_k_similar: int = 3,
        same_vibe_similar: bool = True,
        return_embedding: bool = False,
    ) -> VibeCheckResult:
        """Full vibe check pipeline."""
        t0 = time.perf_counter()

        # Load image if path
        if isinstance(image, (str, Path)):
            image = ImageOps.exif_transpose(Image.open(image)).convert("RGB")

        # 1) Embed
        embedding = self.embed_image(image)

        # 2) Classify
        vibes = self.classify(embedding, top_k=top_k_vibes)

        # 3) Find similar
        primary_vibe = vibes[0].vibe if vibes else None
        similar = self.find_similar(
            embedding,
            predicted_vibe=primary_vibe,
            top_k=top_k_similar,
            same_vibe_only=same_vibe_similar,
        )

        elapsed = (time.perf_counter() - t0) * 1000

        return VibeCheckResult(
            top_vibes=vibes,
            similar_images=similar,
            embedding=embedding.cpu().numpy() if return_embedding else None,
            elapsed_ms=elapsed,
        )

    def check_batch(
        self,
        images: list[Image.Image],
        top_k_vibes: int = 5,
        top_k_similar: int = 3,
    ) -> list[VibeCheckResult]:
        """Batch vibe check for multiple images (e.g. video frames)."""
        return [
            self.check(img, top_k_vibes=top_k_vibes, top_k_similar=top_k_similar)
            for img in images
        ]

    def check_and_aggregate(
        self,
        images: list[Image.Image],
        top_k_vibes: int = 5,
        top_k_similar: int = 3,
    ) -> VibeCheckResult:
        """Check multiple frames and aggregate (e.g. video)."""
        t0 = time.perf_counter()

        # Embed all
        embeddings = torch.stack([self.embed_image(img) for img in images])
        mean_embedding = embeddings.mean(dim=0)
        mean_embedding = mean_embedding / mean_embedding.norm()

        # Classify on mean
        vibes = self.classify(mean_embedding, top_k=top_k_vibes)
        primary_vibe = vibes[0].vibe if vibes else None
        similar = self.find_similar(mean_embedding, primary_vibe, top_k=top_k_similar)

        elapsed = (time.perf_counter() - t0) * 1000
        return VibeCheckResult(
            top_vibes=vibes,
            similar_images=similar,
            elapsed_ms=elapsed,
        )


# ---------------------------------------------------------------------------
# Video frame extraction
# ---------------------------------------------------------------------------

def extract_video_frames(
    video_path: str | Path,
    max_frames: int = 5,
    skip_start_pct: float = 0.1,
    skip_end_pct: float = 0.1,
) -> list[Image.Image]:
    """Extract evenly-spaced frames from a video file."""
    import cv2
    cap = cv2.VideoCapture(str(video_path))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total_frames <= 0:
        raise ValueError(f"Could not read video: {video_path}")

    start = int(total_frames * skip_start_pct)
    end = int(total_frames * (1 - skip_end_pct))
    indices = np.linspace(start, end, max_frames, dtype=int)

    frames = []
    for idx in indices:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ret, frame = cap.read()
        if ret:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            frames.append(Image.fromarray(rgb))
    cap.release()
    return frames


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Vibe Check - predict outfit style")
    parser.add_argument("--image", type=str, help="Path to outfit image")
    parser.add_argument("--video", type=str, help="Path to outfit video")
    parser.add_argument("--model-dir", type=Path, default=Path("models/vibe_classifier_grouped_fashionsiglip_v1"))
    parser.add_argument("--embedding-dir", type=Path, default=Path("data/embeddings/fashionsiglip_v1"))
    parser.add_argument("--top-k", type=int, default=5, help="Number of top vibe predictions")
    parser.add_argument("--similar", type=int, default=3, help="Number of similar images")
    parser.add_argument("--max-frames", type=int, default=5, help="Max frames for video")
    parser.add_argument("--no-gallery", action="store_true", help="Skip loading reference gallery")
    args = parser.parse_args()

    if not args.image and not args.video:
        parser.error("Provide --image or --video")

    print("Loading VibeChecker...")
    t0 = time.perf_counter()
    checker = VibeChecker.from_pretrained(
        model_dir=args.model_dir,
        embedding_dir=args.embedding_dir,
        load_gallery=not args.no_gallery,
    )
    load_time = time.perf_counter() - t0
    print(f"Loaded in {load_time:.1f}s (gallery: {len(checker.ref_paths)} images)")

    if args.image:
        result = checker.check(
            args.image,
            top_k_vibes=args.top_k,
            top_k_similar=args.similar,
        )
    else:
        frames = extract_video_frames(args.video, max_frames=args.max_frames)
        print(f"Extracted {len(frames)} frames from video")
        result = checker.check_and_aggregate(
            frames,
            top_k_vibes=args.top_k,
            top_k_similar=args.similar,
        )

    # Pretty print
    print("\n" + "=" * 60)
    print("VIBE CHECK RESULT")
    print("=" * 60)
    for v in result.top_vibes:
        bar = "#" * int(v.confidence * 40)
        print(f"  #{v.rank} {v.vibe:<30s} {v.confidence:6.1%} {bar}")

    if result.similar_images:
        print("\nMost Similar Outfits:")
        for i, s in enumerate(result.similar_images, 1):
            print(f"  {i}. [{s.vibe}] sim={s.similarity:.3f} -> {s.path}")

    print(f"\nInference: {result.elapsed_ms:.0f}ms")
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
