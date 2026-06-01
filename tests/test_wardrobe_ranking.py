"""Unit tests for wardrobe ranking v2 score composition."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parents[1]
AI_SERVICE = PROJECT_ROOT / "services" / "ai-service"
if str(AI_SERVICE) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE))

from ai_svc.core.wardrobe_ranking import catalog_ranking_v2, label_matches_slot, ranking_v2_breakdown  # noqa: E402


def item(label: str, tags: list[str] | None = None, colors: list[str] | None = None):
    return SimpleNamespace(
        id=label,
        label=label,
        name=label,
        image_url=f"http://example.com/{label}.jpg",
        style_tags=tags or [],
        dominant_colors=colors or [],
    )


def test_ranking_v2_combines_ot_slot_style_gender_and_color():
    combo = [
        item("top", ["clean_minimalist", "male"], ["#1f2937"]),
        item("pants", ["clean_minimalist", "male"], ["#111827"]),
        item("feet", ["streetwear", "male"], ["#f9fafb"]),
    ]

    result = ranking_v2_breakdown(
        combo,
        ot_score=0.9,
        target_style="clean_minimalist",
        user_gender="male",
    )

    assert result["ranking_version"] == "v2"
    assert result["ot_score"] == 0.9
    assert result["slot_score"] >= 0.85
    assert result["style_score"] > 0.7
    assert result["gender_score"] == 1.0
    assert result["confidence"] == "high"
    assert 0.0 <= result["score"] <= 1.0


def test_ranking_v2_penalizes_explicit_gender_conflict():
    combo = [
        item("top", ["female"], ["#000000"]),
        item("pants", ["female"], ["#202020"]),
        item("feet", ["female"], ["#404040"]),
    ]

    result = ranking_v2_breakdown(combo, ot_score=0.8, user_gender="male")

    assert result["gender_score"] == 0.0
    assert result["score"] < 0.8


def test_catalog_ranking_keeps_raw_model_score_as_ot_score():
    result = catalog_ranking_v2(raw_score=0.7, category="shoes", target_slot="feet")

    assert result["ranking_version"] == "v2"
    assert result["ot_score"] == 0.7
    assert result["slot_score"] == 1.0
    assert result["confidence"] == "high"
    assert result["score"] > result["ot_score"]


def test_bottom_slot_accepts_pants_skirt_and_shorts():
    assert label_matches_slot("pants", "pants")
    assert label_matches_slot("skirt", "pants")
    assert label_matches_slot("shorts", "pants")
