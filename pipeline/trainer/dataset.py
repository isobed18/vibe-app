"""
Mixed Outfit Dataset
====================
Combines Polyvore academic dataset with brand-scraped data for training.

Supports configurable mixing ratios (e.g., 80/20 polyvore/brand)
and generates triplets (anchor, positive, negative) for the
TypeAwareNet triplet loss training.
"""

import json
import logging
import os
import random
import sys
from pathlib import Path
from typing import Optional

import torch
from PIL import Image
from torch.utils.data import Dataset
from torchvision import transforms

logger = logging.getLogger("pipeline.trainer.dataset")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


class MixedOutfitDataset(Dataset):
    """Mixed dataset: Polyvore + Brand scrape data.

    Each sample is a triplet:
        - anchor: an item from an outfit
        - positive: another item from the SAME outfit (compatible)
        - negative: a random item from a DIFFERENT outfit (incompatible)

    Category IDs are also returned for TypeAwareNet's conditional masks.
    """

    CATEGORY_MAP = {
        "tops": 0, "bottoms": 1, "shoes": 2, "dresses": 3,
        "outerwear": 4, "bags": 5, "accessories": 6, "hats": 7,
        "scarves": 8, "jewelry": 9, "sunglasses": 10,
    }

    def __init__(
        self,
        polyvore_split: str = "nondisjoint",
        brand_data_paths: list[str] | None = None,
        mixing_ratio: str = "80/20",
        split: str = "train",
        image_size: int = 224,
    ):
        self.split = split
        self.image_size = image_size
        self.transform = self._get_transforms()

        # Parse mixing ratio
        parts = mixing_ratio.split("/")
        self.polyvore_ratio = int(parts[0]) / 100
        self.brand_ratio = int(parts[1]) / 100

        # Load Polyvore data
        self.polyvore_outfits = self._load_polyvore(polyvore_split, split)
        self.polyvore_items_flat = self._flatten_items(self.polyvore_outfits)

        # Load brand data
        self.brand_outfits = []
        self.brand_items_flat = []
        if brand_data_paths:
            for path in brand_data_paths:
                brand_data = self._load_brand_pairs(path)
                self.brand_outfits.extend(brand_data)
            self.brand_items_flat = self._flatten_items(self.brand_outfits)

        # Compute effective sizes
        polyvore_size = len(self.polyvore_outfits)
        brand_size = len(self.brand_outfits)
        total = polyvore_size + brand_size

        logger.info(
            f"Dataset [{split}]: {polyvore_size} polyvore outfits, "
            f"{brand_size} brand outfits, {total} total"
        )

    def _get_transforms(self):
        if self.split == "train":
            return transforms.Compose([
                transforms.Resize((self.image_size + 20, self.image_size + 20)),
                transforms.RandomCrop(self.image_size),
                transforms.RandomHorizontalFlip(),
                transforms.ColorJitter(brightness=0.1, contrast=0.1, saturation=0.1),
                transforms.ToTensor(),
                transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
            ])
        else:
            return transforms.Compose([
                transforms.Resize((self.image_size, self.image_size)),
                transforms.ToTensor(),
                transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
            ])

    def _load_polyvore(self, split_name: str, split: str) -> list[dict]:
        """Load Polyvore outfit data."""
        data_root = PROJECT_ROOT / "data" / "polyvore_outfits"
        split_file = data_root / split_name / f"{split}.json"

        if not split_file.exists():
            logger.warning(f"Polyvore split not found: {split_file}")
            return []

        with open(split_file, "r") as f:
            outfits = json.load(f)

        logger.info(f"Loaded {len(outfits)} Polyvore outfits from {split_file.name}")
        return outfits

    def _load_brand_pairs(self, pairs_path: str) -> list[dict]:
        """Load mined compatibility pairs as pseudo-outfits."""
        full_path = PROJECT_ROOT / pairs_path
        if not full_path.exists():
            logger.warning(f"Brand pairs not found: {full_path}")
            return []

        with open(full_path, "r") as f:
            data = json.load(f)

        # Convert pairs to outfit format: [{items: [{item_id, ...}, ...]}]
        outfits = []
        for pair in data.get("pairs", []):
            outfit = {
                "items": [
                    {
                        "item_id": pair["item_a"].get("id", ""),
                        "category": pair["item_a"].get("category", "accessories"),
                        "image_path": pair["item_a"].get("image"),
                    },
                    {
                        "item_id": pair["item_b"].get("id", ""),
                        "category": pair["item_b"].get("category", "accessories"),
                        "image_path": pair["item_b"].get("image"),
                    },
                ],
                "source": "brand_scrape",
            }
            outfits.append(outfit)

        logger.info(f"Loaded {len(outfits)} brand pair-outfits from {pairs_path}")
        return outfits

    def _flatten_items(self, outfits: list[dict]) -> list[dict]:
        """Flatten outfit items for negative sampling."""
        items = []
        for outfit in outfits:
            for item in outfit.get("items", []):
                items.append(item)
        return items

    def _load_image(self, item: dict) -> Optional[torch.Tensor]:
        """Load and transform an image from various sources."""
        # Try explicit image_path first (brand data)
        if item.get("image_path"):
            path = PROJECT_ROOT / item["image_path"]
            if path.exists():
                return self._read_and_transform(str(path))

        # Polyvore: images/{item_id}.jpg
        item_id = item.get("item_id", "")
        polyvore_path = PROJECT_ROOT / "data" / "polyvore_outfits" / "images" / f"{item_id}.jpg"
        if polyvore_path.exists():
            return self._read_and_transform(str(polyvore_path))

        # Fallback: blank image
        blank = Image.new("RGB", (self.image_size, self.image_size), (128, 128, 128))
        return self.transform(blank)

    def _read_and_transform(self, path: str) -> torch.Tensor:
        try:
            img = Image.open(path).convert("RGB")
            return self.transform(img)
        except Exception as e:
            logger.debug(f"Error loading image {path}: {e}")
            blank = Image.new("RGB", (self.image_size, self.image_size), (128, 128, 128))
            return self.transform(blank)

    def _get_category_id(self, item: dict) -> int:
        """Map category string to integer ID."""
        cat = item.get("category", "accessories")
        if isinstance(cat, str):
            cat = cat.lower().strip()
        return self.CATEGORY_MAP.get(cat, 6)  # Default to accessories

    def __len__(self):
        return len(self.polyvore_outfits) + len(self.brand_outfits)

    def __getitem__(self, idx):
        """Return a triplet: (anchor, positive, negative) with category IDs."""
        all_outfits = self.polyvore_outfits + self.brand_outfits
        outfit = all_outfits[idx]
        items = outfit.get("items", [])

        if len(items) < 2:
            # Fallback: return dummy tensors
            dummy = torch.zeros(3, self.image_size, self.image_size)
            return {
                "anchor": dummy, "positive": dummy, "negative": dummy,
                "anchor_type": torch.tensor(0), "pos_type": torch.tensor(0),
                "neg_type": torch.tensor(0),
            }

        # Pick anchor and positive from the same outfit
        anchor_item, pos_item = random.sample(items, 2)

        # Pick negative from a different outfit
        all_items = self.polyvore_items_flat + self.brand_items_flat
        neg_item = random.choice(all_items)
        # Ensure negative is from a different outfit (best-effort)
        attempts = 0
        while neg_item.get("item_id") in [i.get("item_id") for i in items] and attempts < 10:
            neg_item = random.choice(all_items)
            attempts += 1

        anchor_img = self._load_image(anchor_item)
        pos_img = self._load_image(pos_item)
        neg_img = self._load_image(neg_item)

        return {
            "anchor": anchor_img,
            "positive": pos_img,
            "negative": neg_img,
            "anchor_type": torch.tensor(self._get_category_id(anchor_item)),
            "pos_type": torch.tensor(self._get_category_id(pos_item)),
            "neg_type": torch.tensor(self._get_category_id(neg_item)),
        }
