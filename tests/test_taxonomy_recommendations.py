"""Unit tests for taxonomy-aware Polyvore retrieval and multi-seed pinning.

These run offline (lightweight embedding backend, monkeypatched index/scoring)
— no Docker services, torch checkpoints, or Polyvore index needed.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
AI_SERVICE = PROJECT_ROOT / "services" / "ai-service"
if str(AI_SERVICE) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE))

from ai_svc.core.outfit_transformer_engine import (  # noqa: E402
    OutfitTransformerEngine,
    normalize_category,
)


def make_item(item_id: str, category: str, color=(128, 64, 32)):
    return {"id": item_id, "category": category, "image": Image.new("RGB", (32, 32), color)}


def build_catalog(engine: OutfitTransformerEngine):
    """Synthetic lightweight Polyvore index: 3 items per slot."""
    slots = ["tops", "bottoms", "outerwear", "shoes", "bags", "accessories", "all-body"]
    items, manifest = [], []
    for si, slot in enumerate(slots):
        for j in range(3):
            iid = f"{slot}-{j}"
            items.append(make_item(iid, slot, color=(40 * si % 255, 60 * j % 255, 90)))
            manifest.append({"item_id": iid, "slot": slot, "category": slot, "image": None})
    emb = engine.embed_items_lightweight(items)
    return emb, manifest, {"backend": "lightweight"}


@pytest.fixture()
def engine(monkeypatch):
    eng = OutfitTransformerEngine(repo_dir="/nonexistent")
    catalog = build_catalog(eng)
    monkeypatch.setattr(eng, "_load_polyvore_index", lambda index_dir, gender: catalog)
    return eng


class TestNormalizeCategory:
    def test_wardrobe_labels_map_to_slots(self):
        assert normalize_category("top") == "tops"
        assert normalize_category("pants") == "bottoms"
        assert normalize_category("feet") == "shoes"
        assert normalize_category("dress") == "all-body"
        assert normalize_category("bag") == "bags"


class TestPerSlotPolyvore:
    def test_seed_slot_excluded_and_all_others_present(self, engine):
        seed = [make_item("my-top", "top")]
        out = engine.complete_from_polyvore_per_slot(
            seed, gender="female", index_dir="ignored", top_k_per_slot=2,
        )
        assert "tops" not in out, "seed's own class must be excluded"
        assert "all-body" not in out, "a top seed makes a dress suggestion redundant"
        for slot in ["bottoms", "outerwear", "shoes", "bags", "accessories"]:
            assert slot in out, f"missing shelf for {slot}"
            assert 1 <= len(out[slot]) <= 2
            for r in out[slot]:
                assert normalize_category(r["category"]) == slot

    def test_all_body_seed_excludes_top_and_bottom(self, engine):
        seed = [make_item("my-dress", "dress")]
        out = engine.complete_from_polyvore_per_slot(seed, gender="female", index_dir="ignored")
        for blocked in ("all-body", "tops", "bottoms"):
            assert blocked not in out

    def test_multi_seed_excludes_all_seed_slots(self, engine):
        seed = [make_item("my-top", "top"), make_item("my-shoes", "feet")]
        out = engine.complete_from_polyvore_per_slot(seed, gender="female", index_dir="ignored")
        assert "tops" not in out and "shoes" not in out
        assert "bottoms" in out and "bags" in out

    def test_explicit_exclude_slots_respected(self, engine):
        seed = [make_item("my-top", "top")]
        out = engine.complete_from_polyvore_per_slot(
            seed, gender="female", index_dir="ignored", exclude_slots=["bags"],
        )
        assert "bags" not in out


class TestMultiSeedPinning:
    def _wardrobe(self):
        return [
            make_item("t1", "top"), make_item("t2", "top"),
            make_item("b1", "pants"), make_item("b2", "pants"),
            make_item("s1", "feet"), make_item("g1", "bag"),
        ]

    def test_all_pinned_items_in_every_outfit(self, monkeypatch):
        eng = OutfitTransformerEngine(repo_dir="/nonexistent")
        monkeypatch.setattr(eng, "_score_batch", lambda outfits: [0.5] * len(outfits))
        results = eng.recommend_combinations(
            self._wardrobe(), top_k=10, fixed_item_ids=["t1", "s1"],
        )
        assert results, "expected at least one outfit"
        for r in results:
            assert "t1" in r["item_ids"]
            assert "s1" in r["item_ids"]
            assert "t2" not in r["item_ids"], "pinned slot must contain only the pinned item"

    def test_single_fixed_item_id_still_works(self, monkeypatch):
        eng = OutfitTransformerEngine(repo_dir="/nonexistent")
        monkeypatch.setattr(eng, "_score_batch", lambda outfits: [0.5] * len(outfits))
        results = eng.recommend_combinations(self._wardrobe(), top_k=10, fixed_item_id="b1")
        assert results
        for r in results:
            assert "b1" in r["item_ids"]


class TestCoveredSlots:
    def test_covered_slots_helper(self):
        pytest.importorskip("sqlalchemy")
        pytest.importorskip("fastapi")
        from ai_svc.routers.wardrobe import _covered_slots

        assert _covered_slots({"all-body"}) == {"all-body", "tops", "bottoms"}
        assert "all-body" in _covered_slots({"tops"})
        assert _covered_slots({"shoes"}) == {"shoes"}
