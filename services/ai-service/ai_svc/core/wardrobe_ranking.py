"""Wardrobe ranking v2 score composition.

This module is intentionally dependency-light so ranking math can be unit-tested
without importing FastAPI routers or auth dependencies.
"""
from __future__ import annotations

import math
from typing import Any, Optional

SLOT_ALIASES = {
    "tops": {"top", "tops", "shirt", "t-shirt", "tee", "blouse", "sweater", "hoodie"},
    "top": {"top", "tops", "shirt", "t-shirt", "tee", "blouse", "sweater", "hoodie"},
    "bottoms": {"pants", "bottom", "bottoms", "trousers", "jeans", "skirt", "shorts"},
    "pants": {"pants", "bottoms", "trousers", "jeans", "skirt", "shorts"},
    "skirt": {"skirt", "bottoms"},
    "shorts": {"shorts", "bottoms"},
    "all-body": {"dress", "all-body", "jumpsuit", "one-piece"},
    "dress": {"dress", "all-body", "jumpsuit", "one-piece"},
    "shoes": {"feet", "shoes", "shoe", "sneakers", "boots", "heels"},
    "feet": {"feet", "shoes", "shoe", "sneakers", "boots", "heels"},
    "bags": {"bag", "bags", "handbag", "backpack"},
    "bag": {"bag", "bags", "handbag", "backpack"},
    "outerwear": {"jacket", "coat", "outerwear", "blazer"},
    "jacket": {"jacket", "coat"},
    "coat": {"coat", "jacket"},
    "accessories": {"hat", "belt", "glasses", "scarf", "jewelry", "jewellery", "watch", "accessory", "accessories"},
}


def clamp_score(value: float) -> float:
    return max(0.0, min(float(value), 1.0))


def normalize_ot_score(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    raw = float(value)
    if not math.isfinite(raw):
        return None
    if 0.0 <= raw <= 1.0:
        return raw
    if -1.0 <= raw < 0.0:
        return (raw + 1.0) / 2.0
    raw = max(-20.0, min(raw, 20.0))
    return 1.0 / (1.0 + math.exp(-raw))


def label_matches_slot(label: str, slot: str) -> bool:
    return (label or "").strip().lower() in SLOT_ALIASES.get(slot, {slot})


def _item_label(item: Any) -> str:
    return str(getattr(item, "label", "") or "").strip().lower()


def _clean_tags(value: Any, limit: int = 8) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        text = str(item).strip().lower().replace(" ", "_")
        if text and text not in out:
            out.append(text)
        if len(out) >= limit:
            break
    return out


def _item_style_tags(item: Any) -> list[str]:
    return _clean_tags(getattr(item, "style_tags", []), limit=8)


def slot_score(combo: list[Any], target_slot: Optional[str] = None) -> float:
    labels = {_item_label(item) for item in combo}
    bottom_labels = {"pants", "skirt", "shorts"}
    layer_labels = {"jacket", "coat"}
    accessory_labels = {"bag", "belt", "hat", "glasses", "scarf", "jewelry"}

    has_top_bottom = "top" in labels and bool(labels.intersection(bottom_labels))
    has_all_body = "dress" in labels
    has_feet = "feet" in labels

    score = 0.0
    if has_top_bottom or has_all_body:
        score += 0.62
    elif labels.intersection({"top", "dress", *bottom_labels}):
        score += 0.34

    if has_feet:
        score += 0.24
    if labels.intersection(layer_labels):
        score += 0.07
    if labels.intersection(accessory_labels):
        score += 0.07

    if target_slot and any(label_matches_slot(_item_label(item), target_slot) for item in combo):
        score = max(score, 0.82)

    return round(clamp_score(score), 4)


def style_score(combo: list[Any], target_style: Optional[str] = None) -> float:
    tag_lists = [_item_style_tags(item) for item in combo]
    tags = [tag for tag_list in tag_lists for tag in tag_list if tag not in {"polyvore", "male", "female"}]
    if not tags:
        return 0.5

    if target_style:
        exact_hits = sum(1 for tag_list in tag_lists if target_style in tag_list)
        target_words = {part for part in target_style.split("_") if part}
        soft_hits = sum(
            1 for tag in tags
            if tag != target_style and target_words.intersection(tag.split("_"))
        )
        return round(clamp_score(0.38 + exact_hits * 0.18 + soft_hits * 0.04), 4)

    counts = {}
    for tag in tags:
        counts[tag] = counts.get(tag, 0) + 1
    strongest = max(counts.values()) if counts else 0
    return round(clamp_score(0.52 + min(0.36, strongest * 0.12)), 4)


def gender_score(combo: list[Any], user_gender: Optional[str] = None) -> float:
    gender = (user_gender or "").strip().lower()
    if gender not in {"male", "female"}:
        return 1.0

    conflicting = 0
    explicit = 0
    for item in combo:
        tags = set(_item_style_tags(item))
        if "male" in tags or "female" in tags:
            explicit += 1
        if gender == "male" and "female" in tags and "male" not in tags:
            conflicting += 1
        if gender == "female" and "male" in tags and "female" not in tags:
            conflicting += 1

    if explicit == 0:
        return 1.0
    return round(clamp_score(1.0 - conflicting / max(explicit, 1)), 4)


def _hex_to_rgb(value: Any) -> Optional[tuple[int, int, int]]:
    if isinstance(value, dict):
        value = value.get("hex") or value.get("color") or value.get("value")
    if not isinstance(value, str):
        return None
    raw = value.strip().lstrip("#")
    if len(raw) != 6:
        return None
    try:
        return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
    except ValueError:
        return None


def color_score(combo: list[Any]) -> float:
    colors = []
    for item in combo:
        for color in getattr(item, "dominant_colors", []) or []:
            rgb = _hex_to_rgb(color)
            if rgb:
                colors.append(rgb)
                break

    if len(colors) < 2:
        return 0.5

    distances = []
    for idx, (r1, g1, b1) in enumerate(colors):
        for r2, g2, b2 in colors[idx + 1:]:
            dist = (((r1 - r2) / 255) ** 2 + ((g1 - g2) / 255) ** 2 + ((b1 - b2) / 255) ** 2) ** 0.5
            distances.append(dist / (3 ** 0.5))

    avg_dist = sum(distances) / max(len(distances), 1)
    # Gentle preference for related-but-not-identical colors. This is only a 5% signal.
    harmony = 1.0 - min(abs(avg_dist - 0.28) / 0.42, 1.0)
    return round(clamp_score(0.35 + harmony * 0.55), 4)


def _confidence_from_breakdown(ot_score: Optional[float], current_slot_score: float, backend: str) -> str:
    if ot_score is None:
        return "low"
    if backend == "tag_heuristic_fallback":
        return "medium" if current_slot_score >= 0.75 else "low"
    return "high" if current_slot_score >= 0.75 else "medium"


def ranking_v2_breakdown(
    combo: list[Any],
    ot_score: Optional[float],
    target_style: Optional[str] = None,
    user_gender: Optional[str] = None,
    target_slot: Optional[str] = None,
    backend: str = "outfit_transformer",
) -> dict:
    current_slot_score = slot_score(combo, target_slot)
    current_style_score = style_score(combo, target_style)
    current_gender_score = gender_score(combo, user_gender)
    current_color_score = color_score(combo)
    normalized_ot = normalize_ot_score(ot_score)
    normalized_ot = clamp_score(normalized_ot if normalized_ot is not None else 0.5)
    final_score = (
        normalized_ot * 0.55
        + current_slot_score * 0.20
        + current_style_score * 0.15
        + current_gender_score * 0.05
        + current_color_score * 0.05
    )
    return {
        "score": round(clamp_score(final_score), 4),
        "ot_score": round(normalized_ot, 4),
        "slot_score": current_slot_score,
        "style_score": current_style_score,
        "gender_score": current_gender_score,
        "color_score": current_color_score,
        "confidence": _confidence_from_breakdown(ot_score, current_slot_score, backend),
        "ranking_version": "v2",
    }


def merge_ranking_v2(
    payload: dict,
    combo: list[Any],
    ot_score: Optional[float],
    target_style: Optional[str] = None,
    user_gender: Optional[str] = None,
    target_slot: Optional[str] = None,
    backend: str = "outfit_transformer",
) -> dict:
    return {
        **payload,
        **ranking_v2_breakdown(
            combo,
            ot_score=ot_score,
            target_style=target_style,
            user_gender=user_gender,
            target_slot=target_slot,
            backend=backend,
        ),
    }


def catalog_ranking_v2(raw_score: Optional[float], category: str, target_slot: Optional[str]) -> dict:
    normalized = normalize_ot_score(raw_score)
    ot_score = clamp_score(normalized if normalized is not None else 0.5)
    current_slot_score = 1.0 if (not target_slot or label_matches_slot(category, target_slot)) else 0.55
    current_style_score = 0.5
    current_gender_score = 1.0
    current_color_score = 0.5
    final_score = (
        ot_score * 0.55
        + current_slot_score * 0.20
        + current_style_score * 0.15
        + current_gender_score * 0.05
        + current_color_score * 0.05
    )
    return {
        "score": round(clamp_score(final_score), 4),
        "ot_score": round(ot_score, 4),
        "slot_score": round(current_slot_score, 4),
        "style_score": current_style_score,
        "gender_score": current_gender_score,
        "color_score": current_color_score,
        "confidence": "high" if current_slot_score >= 0.75 else "medium",
        "ranking_version": "v2",
    }
