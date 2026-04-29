"""
Compatibility Miner
===================
Extracts outfit-compatible item pairs from multiple data sources:

1. **Complete the Look** — Brand websites' "styled with" / "complete the look"
   sections already pair items together → automatic positive pairs.

2. **Same Outfit Page** — Items on the same lookbook/outfit page are pairwise
   compatible (co-occurrence signal).

3. **User Swipe Data** — Items that users superlike or consistently like together
   provide implicit compatibility signals.

4. **VLM Validation** — Use Ollama to validate uncertain pairs (expensive, optional).

Output: compatibility_pairs.json with structure:
    [{"item_a": {...}, "item_b": {...}, "source": "...", "confidence": 0.0-1.0}]
"""

import json
import logging
import os
from pathlib import Path
from itertools import combinations
from typing import Optional

logger = logging.getLogger("pipeline.compatibility_miner")

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class CompatibilityMiner:
    """Mines outfit-compatible item pairs for training data."""

    def __init__(self, min_confidence: float = 0.7):
        self.min_confidence = min_confidence

    # ── Strategy 1: Complete the Look ──────────────────────────────────
    def _mine_complete_the_look(self, scrape_dir: str) -> list[dict]:
        """Extract pairs from scraper's 'compatibility_pairs.json'
        (populated by Zara/HM scrapers from 'styled with' sections).
        """
        pairs_file = os.path.join(scrape_dir, "compatibility_pairs.json")
        if not os.path.exists(pairs_file):
            logger.debug(f"  No compatibility_pairs.json in {scrape_dir}")
            return []

        with open(pairs_file, "r") as f:
            data = json.load(f)

        pairs = []
        for pair in data.get("pairs", []):
            pairs.append({
                "item_a": pair.get("anchor", {}),
                "item_b": pair.get("complement", {}),
                "source": "complete_the_look",
                "confidence": 0.95,  # High — brand-curated
            })

        return pairs

    # ── Strategy 2: Same Outfit Co-occurrence ──────────────────────────
    def _mine_same_outfit(self, scrape_dir: str) -> list[dict]:
        """Items from the same outfit page are pairwise compatible."""
        labeled_file = os.path.join(scrape_dir, "labeled_products.json")
        if not os.path.exists(labeled_file):
            labeled_file = os.path.join(scrape_dir, "raw_products.json")
            if not os.path.exists(labeled_file):
                return []

        with open(labeled_file, "r") as f:
            data = json.load(f)

        items = data.get("items", [])

        # Group by outfit/lookbook if available
        outfits: dict[str, list] = {}
        for item in items:
            outfit_id = item.get("outfit_id") or item.get("lookbook_id")
            if outfit_id:
                outfits.setdefault(outfit_id, []).append(item)

        pairs = []
        for outfit_id, outfit_items in outfits.items():
            if len(outfit_items) < 2:
                continue
            for a, b in combinations(outfit_items, 2):
                # Skip if same category (e.g., two tops)
                cat_a = a.get("label", {}).get("category") or a.get("category", "")
                cat_b = b.get("label", {}).get("category") or b.get("category", "")
                if cat_a and cat_b and cat_a == cat_b:
                    continue

                pairs.append({
                    "item_a": {
                        "id": a.get("id", ""),
                        "name": a.get("name", ""),
                        "category": cat_a,
                        "image": (a.get("images", {}).get("product", [None]) or [None])[0],
                    },
                    "item_b": {
                        "id": b.get("id", ""),
                        "name": b.get("name", ""),
                        "category": cat_b,
                        "image": (b.get("images", {}).get("product", [None]) or [None])[0],
                    },
                    "source": "same_outfit",
                    "confidence": 0.85,
                })

        return pairs

    # ── Strategy 3: Category Cross-matching ────────────────────────────
    def _mine_category_cross(self, scrape_dir: str) -> list[dict]:
        """Cross-match items from different categories within the same brand
        based on matching style tags and season.
        """
        labeled_file = os.path.join(scrape_dir, "labeled_products.json")
        if not os.path.exists(labeled_file):
            return []

        with open(labeled_file, "r") as f:
            data = json.load(f)

        items = data.get("items", [])

        # Group by category
        by_category: dict[str, list] = {}
        for item in items:
            label = item.get("label", {})
            cat = label.get("category", "unknown")
            by_category.setdefault(cat, []).append(item)

        pairs = []
        categories = list(by_category.keys())

        for i, cat_a in enumerate(categories):
            for cat_b in categories[i + 1:]:
                for item_a in by_category[cat_a]:
                    for item_b in by_category[cat_b]:
                        # Check style compatibility
                        confidence = self._compute_style_match(
                            item_a.get("label", {}),
                            item_b.get("label", {}),
                        )
                        if confidence >= self.min_confidence:
                            pairs.append({
                                "item_a": {
                                    "id": item_a.get("id", ""),
                                    "name": item_a.get("name", ""),
                                    "category": cat_a,
                                },
                                "item_b": {
                                    "id": item_b.get("id", ""),
                                    "name": item_b.get("name", ""),
                                    "category": cat_b,
                                },
                                "source": "category_cross",
                                "confidence": confidence,
                            })

        return pairs

    def _compute_style_match(self, label_a: dict, label_b: dict) -> float:
        """Heuristic compatibility score based on VLM labels."""
        score = 0.0

        # Same style tags overlap
        tags_a = set(label_a.get("style_tags", []))
        tags_b = set(label_b.get("style_tags", []))
        if tags_a and tags_b:
            overlap = len(tags_a & tags_b) / max(len(tags_a | tags_b), 1)
            score += overlap * 0.4

        # Same season
        if label_a.get("season") and label_a["season"] == label_b.get("season"):
            score += 0.2

        # Compatible formality (within 1 level)
        form_a = label_a.get("formality", 3)
        form_b = label_b.get("formality", 3)
        if abs(form_a - form_b) <= 1:
            score += 0.2

        # Color compatibility (simple — not clashing)
        colors_a = set(label_a.get("colors", []))
        colors_b = set(label_b.get("colors", []))
        if colors_a and colors_b:
            # Same color family = good, completely different = neutral
            if colors_a & colors_b:
                score += 0.1
            elif len(colors_a | colors_b) <= 3:
                score += 0.1

        # High VLM confidence in both labels
        conf_a = label_a.get("confidence", 0.5)
        conf_b = label_b.get("confidence", 0.5)
        score += min(conf_a, conf_b) * 0.1

        return min(score, 1.0)

    # ── Strategy 4: User Swipe Data ────────────────────────────────────
    def mine_from_swipe_actions(self, db_session) -> list[dict]:
        """Mine implicit compatibility from user swipe patterns.

        Logic: If a user superlikes items from different categories,
        those items are implicitly compatible (user aesthetic coherence).
        """
        from vibe_api.models.swipe import SwipeAction, SwipeItem

        # Get all superlikes grouped by user
        superlikes = (
            db_session.query(SwipeAction)
            .filter(SwipeAction.action.in_(["superlike", "like"]))
            .all()
        )

        # Group by user
        user_likes: dict[str, list] = {}
        for action in superlikes:
            user_likes.setdefault(action.user_id, []).append(action.item_id)

        pairs = []
        for user_id, item_ids in user_likes.items():
            if len(item_ids) < 2:
                continue

            # Get items with categories
            items = (
                db_session.query(SwipeItem)
                .filter(SwipeItem.id.in_(item_ids))
                .all()
            )

            for a, b in combinations(items, 2):
                if a.category and b.category and a.category != b.category:
                    pairs.append({
                        "item_a": {"id": a.id, "name": a.name, "category": a.category},
                        "item_b": {"id": b.id, "name": b.name, "category": b.category},
                        "source": "user_swipe",
                        "confidence": 0.6,  # Lower — implicit signal
                        "user_id": user_id,
                    })

        return pairs

    # ── Main Entry ─────────────────────────────────────────────────────
    def mine_from_brand_data(self, scrape_dir: str) -> list[dict]:
        """Run all applicable mining strategies on a brand scrape directory."""
        all_pairs = []

        # Strategy 1
        ctk_pairs = self._mine_complete_the_look(scrape_dir)
        logger.info(f"  Complete-the-Look: {len(ctk_pairs)} pairs")
        all_pairs.extend(ctk_pairs)

        # Strategy 2
        outfit_pairs = self._mine_same_outfit(scrape_dir)
        logger.info(f"  Same-Outfit: {len(outfit_pairs)} pairs")
        all_pairs.extend(outfit_pairs)

        # Strategy 3
        cross_pairs = self._mine_category_cross(scrape_dir)
        logger.info(f"  Category-Cross: {len(cross_pairs)} pairs")
        all_pairs.extend(cross_pairs)

        # Save
        output_path = os.path.join(scrape_dir, "mined_compatibility_pairs.json")
        with open(output_path, "w") as f:
            json.dump({
                "pairs": all_pairs,
                "metadata": {
                    "total_pairs": len(all_pairs),
                    "strategies": {
                        "complete_the_look": len(ctk_pairs),
                        "same_outfit": len(outfit_pairs),
                        "category_cross": len(cross_pairs),
                    },
                    "min_confidence": self.min_confidence,
                },
            }, f, indent=2)

        logger.info(f"  Total: {len(all_pairs)} pairs → {output_path}")
        return all_pairs
