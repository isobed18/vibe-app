from __future__ import annotations

from pathlib import Path


IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})

DATA_ROOT = Path("data")
RAW_ROOT = DATA_ROOT / "raw"
DB_PATH = DATA_ROOT / "scraper.db"
SEGMENTATION_ROOT = DATA_ROOT / "item_pipeline" / "segmentation"
ITEM_PIPELINE_ROOT = DATA_ROOT / "item_pipeline"
SPLITS_ROOT = DATA_ROOT / "splits" / "vibe_full_image_v1"
MASK_PREVIEW_ROOT = DATA_ROOT / "mask_preview"
LOG_ROOT = Path("logs")
TAXONOMY_PATH = Path("pipeline/taxonomy/vibes.yaml")


def collect_images(
    root: Path,
    vibes: list[str] | None = None,
    extensions: frozenset[str] = IMAGE_EXTENSIONS,
) -> list[tuple[str, Path]]:
    """Collect (vibe, image_path) pairs from vibe subdirectories."""
    vibe_dirs = (
        [root / v for v in vibes]
        if vibes
        else sorted(p for p in root.iterdir() if p.is_dir())
    )
    items: list[tuple[str, Path]] = []
    for vibe_dir in vibe_dirs:
        if not vibe_dir.exists():
            continue
        images = [p for p in vibe_dir.rglob("*") if p.suffix.lower() in extensions]
        items.extend((vibe_dir.name, p) for p in images)
    return items
