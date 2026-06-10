"""Wardrobe AI engine — embedding, FAISS index, outfit suggestion.

Manages per-user FAISS flat indices for fast item retrieval and uses
the trained ItemSetStyleFit models for outfit scoring.
"""
from __future__ import annotations

import itertools
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore[assignment]
try:
    import torch
except ImportError:
    torch = None  # type: ignore[assignment]
from PIL import Image  # noqa: F401 — used in type annotations inside methods

logger = logging.getLogger("vibe.ai.wardrobe")

# Conditional decorator — no-op if torch not available
_inference_mode = (torch.inference_mode() if torch is not None else lambda f: f)

# ── Outfit templates: slot combinations to try ────────────────────────────────
OUTFIT_TEMPLATES = [
    ["top", "pants", "feet"],
    ["top", "pants", "feet", "bag"],
    ["top", "skirt", "feet"],
    ["top", "skirt", "feet", "bag"],
    ["dress", "feet"],
    ["dress", "feet", "bag"],
    ["top", "pants", "jacket", "feet"],
    ["top", "pants", "coat", "feet"],
    ["top", "shorts", "feet"],
]

# Labels that map to each slot
SLOT_ALIASES = {
    "top": {"top"},
    "pants": {"pants"},
    "skirt": {"skirt"},
    "dress": {"dress"},
    "feet": {"feet"},
    "bag": {"bag"},
    "jacket": {"jacket", "coat"},
    "coat": {"coat", "jacket"},
    "shorts": {"shorts"},
    "hat": {"hat"},
    "belt": {"belt"},
    "glasses": {"glasses"},
    "scarf": {"scarf"},
    "jewelry": {"jewelry"},
}


@dataclass
class WardrobeItemInfo:
    id: str
    label: str
    name: str
    embedding: np.ndarray  # (768,)
    image_url: str
    display_image_url: str = ""
    style_tags: list[str] = None
    dominant_colors: list[dict] = None


@dataclass
class OutfitSuggestion:
    items: list[WardrobeItemInfo]
    template: list[str]
    style_match_score: float
    integrity_score: float
    combined_score: float


def embedding_to_bytes(emb: np.ndarray) -> bytes:
    """Pack float32 array to bytes for DB storage."""
    return emb.astype(np.float32).tobytes()


def bytes_to_embedding(raw: bytes, dim: int = 768) -> np.ndarray:
    """Unpack bytes to float32 array."""
    return np.frombuffer(raw, dtype=np.float32).copy()


class WardrobeEngine:
    """Singleton engine managing FashionSigLIP + style fit models."""

    def __init__(self) -> None:
        self._clip_model = None
        self._clip_preprocess = None
        self._style_match_model = None
        self._integrity_model = None
        self._outfit_transformer = None
        self._group_to_idx: dict[str, int] = {}
        self._idx_to_group: dict[int, str] = {}
        self._device = "cuda" if (torch is not None and torch.cuda.is_available()) else "cpu"
        self._groups_loaded = False  # fit models + group mapping
        self._loaded = False         # also includes FashionSigLIP (open_clip)

    def _ensure_groups_loaded(self) -> None:
        """Load style group mapping + fit models only. No open_clip needed."""
        if self._groups_loaded:
            return
        t0 = time.perf_counter()
        import os
        from ai_svc.config import PROJECT_ROOT

        if torch is None:
            logger.warning("torch not available — using fallback style groups only")
        else:
            # Search for models/ dir: env override → Docker mount → PROJECT_ROOT
            models_dir: Optional[Path] = None
            for candidate in [
                os.getenv("MODELS_DIR"),
                "/models",
                str(PROJECT_ROOT / "models"),
            ]:
                if candidate and Path(candidate).exists():
                    models_dir = Path(candidate)
                    logger.info("Using models dir: %s", models_dir)
                    break

            if models_dir is None:
                logger.warning("models/ directory not found — using fallback style groups")
            else:
                try:
                    sm_path = models_dir / "item_set_style_fit_cross_negative_v1" / "best_model.pt"
                    if sm_path.exists():
                        self._style_match_model = self._load_fit_model(sm_path)
                        logger.info("Style match model loaded from %s", sm_path)

                    int_path = models_dir / "item_fit_experiments_v2" / "exp03_intrusion_pw2_itemcount" / "best_model.pt"
                    if not int_path.exists():
                        int_path = models_dir / "item_set_style_fit_intrusion_negative_v1" / "best_model.pt"
                    if int_path.exists():
                        self._integrity_model = self._load_fit_model(int_path)
                        logger.info("Integrity model loaded from %s", int_path)
                except Exception as exc:
                    logger.warning("Could not load fit models: %s", exc)

            # Load Outfit Transformer
            try:
                import sys
                import importlib
                ot_root = Path(os.getenv("OUTFIT_TRANSFORMER_DIR") or PROJECT_ROOT / "outfit-transformer")
                ot_dir = str(ot_root)
                ot_src = str(ot_root / "src")

                # Save original sys.path
                orig_sys_path = list(sys.path)

                # Temporarily add to sys.path
                if ot_dir not in sys.path:
                    sys.path.insert(0, ot_dir)
                if ot_src not in sys.path:
                    sys.path.insert(0, ot_src)

                checkpoint_path = next(
                    (
                        path for path in [
                            ot_root / "compatibility_clip_best.pth",
                            ot_root / "compatibillity_clip_best.pth",
                        ]
                        if path.exists()
                    ),
                    ot_root / "compatibility_clip_best.pth",
                )
                if checkpoint_path.exists():
                    # Import dynamically
                    load_module = importlib.import_module("models.load")
                    load_model = getattr(load_module, "load_model")

                    self._outfit_transformer = load_model(model_type='clip', checkpoint=str(checkpoint_path))
                    self._outfit_transformer.eval().to(self._device)
                    logger.info("OutfitCLIPTransformer loaded from %s", checkpoint_path)

                    # Import datatypes and store on self
                    datatypes_module = importlib.import_module("data.datatypes")
                    self._FashionItem = getattr(datatypes_module, "FashionItem")
                    self._FashionCompatibilityQuery = getattr(datatypes_module, "FashionCompatibilityQuery")
                else:
                    logger.warning("OutfitCLIPTransformer checkpoint not found at %s", checkpoint_path)

                # Restore sys.path
                sys.path = orig_sys_path
            except Exception as exc:
                logger.warning("Could not load OutfitCLIPTransformer: %s", exc)
                # Ensure sys.path is restored even on exception
                if 'orig_sys_path' in locals():
                    sys.path = orig_sys_path

        # Fallback: if no model found, build groups from our known vibe list
        if not self._group_to_idx:
            fallback_groups = [
                "streetwear",
                "gorpcore_and_techwear",
                "high_end_classy",
                "academia_and_preppy",
                "clean_minimalist",
                "grunge_and_biker",
                "coastal_and_resort",
                "soft_coquette",
                "retro_americana",
                "boho_artistic",
                "athleisure",
                "clubwear_maximalist",
                "modest_hijabi",
                "archive_fashion",
            ]
            self._group_to_idx = {g: i for i, g in enumerate(fallback_groups)}
            self._idx_to_group = {i: g for i, g in enumerate(fallback_groups)}
            logger.info("Using fallback style groups")

        self._groups_loaded = True
        logger.info("WardrobeEngine groups ready in %.2fs", time.perf_counter() - t0)

    def _ensure_loaded(self) -> None:
        """Full load: groups + FashionSigLIP (open_clip). Only needed for embed_image."""
        self._ensure_groups_loaded()
        if self._loaded:
            return
        t0 = time.perf_counter()
        import open_clip
        model, _, preprocess = open_clip.create_model_and_transforms(
            "hf-hub:Marqo/marqo-fashionSigLIP"
        )
        self._clip_model = model.to(self._device).eval()
        self._clip_preprocess = preprocess
        self._loaded = True
        logger.info("FashionSigLIP loaded on %s in %.1fs", self._device, time.perf_counter() - t0)

    def _load_fit_model(self, path: Path) -> dict:
        """Load a style fit checkpoint and return model + metadata."""
        import sys
        from ai_svc.config import PROJECT_ROOT
        # Ensure pipeline module is importable — Docker mounts it at /pipeline,
        # local dev has it at PROJECT_ROOT/pipeline
        for pipeline_root in ["/", str(PROJECT_ROOT), "/app"]:
            if pipeline_root not in sys.path:
                sys.path.insert(0, pipeline_root)
        from pipeline.train.train_item_set_style_fit import ItemSetStyleFitModel

        ckpt = torch.load(path, map_location=self._device, weights_only=False)
        config = ckpt["config"]
        model = ItemSetStyleFitModel(
            input_dim=config["input_dim"],
            num_groups=config["num_groups"],
            group_dim=config.get("group_dim", 96),
            hidden_dim=config.get("hidden_dim", 512),
            dropout=0.0,  # inference — no dropout
            use_item_count=config.get("use_item_count", False),
        ).to(self._device)
        model.load_state_dict(ckpt["model_state_dict"])
        model.eval()

        group_to_idx = ckpt["group_to_idx"]
        idx_to_group = ckpt["idx_to_group"]

        # Cache group mapping globally
        if not self._group_to_idx:
            self._group_to_idx = group_to_idx
            self._idx_to_group = {int(k): v for k, v in idx_to_group.items()}

        return {
            "model": model,
            "config": config,
            "group_to_idx": group_to_idx,
            "idx_to_group": idx_to_group,
        }

    @_inference_mode
    def embed_image(self, image):
        """Embed a single image using FashionSigLIP. Returns (768,) float32."""
        self._ensure_loaded()
        img_tensor = self._clip_preprocess(image).unsqueeze(0).to(self._device)
        features = self._clip_model.encode_image(img_tensor, normalize=True)
        return features.cpu().float().numpy().squeeze(0)

    @_inference_mode
    def score_outfit(
        self,
        item_embeddings: list[np.ndarray],
        target_group: str,
    ) -> dict[str, float]:
        """Score an item set against a target style group.

        Returns dict with style_match_score, integrity_score, combined_score.
        Falls back to cosine-similarity heuristic when torch is not available.
        """
        self._ensure_groups_loaded()  # no open_clip needed for scoring
        if not item_embeddings:
            return {"style_match_score": 0.0, "integrity_score": 0.0, "combined_score": 0.0}

        # Mean pool (numpy only)
        stacked = np.stack(item_embeddings, axis=0)
        pooled = stacked.mean(axis=0)
        pooled = pooled / max(float(np.linalg.norm(pooled)), 1e-8)

        style_score = 0.5
        integrity_score = 0.5

        if torch is not None and (self._style_match_model or self._integrity_model):
            pooled_t = torch.tensor(pooled, dtype=torch.float32).unsqueeze(0).to(self._device)
            group_idx = self._group_to_idx.get(target_group, 0)
            target_t = torch.tensor([group_idx], dtype=torch.long).to(self._device)
            count_t = torch.tensor([len(item_embeddings)], dtype=torch.float32).to(self._device)

            if self._style_match_model:
                logit = self._style_match_model["model"](pooled_t, target_t, count_t)
                style_score = float(torch.sigmoid(logit).item())

            if self._integrity_model:
                logit = self._integrity_model["model"](pooled_t, target_t, count_t)
                integrity_score = float(torch.sigmoid(logit).item())
        else:
            # Heuristic: score by pairwise cosine similarity between items
            if len(stacked) > 1:
                norms = np.linalg.norm(stacked, axis=1, keepdims=True)
                normed = stacked / np.maximum(norms, 1e-8)
                sim_matrix = normed @ normed.T
                n = len(stacked)
                # Mean off-diagonal similarity → integrity proxy
                off_diag = (sim_matrix.sum() - np.trace(sim_matrix)) / max(n * (n - 1), 1)
                integrity_score = float(np.clip((off_diag + 1) / 2, 0.0, 1.0))
                style_score = integrity_score  # no style model, use same proxy

        combined = style_score * 0.6 + integrity_score * 0.4
        return {
            "style_match_score": round(style_score, 4),
            "integrity_score": round(integrity_score, 4),
            "combined_score": round(combined, 4),
        }

    def score_outfits_batch(self, combos: list[list[WardrobeItemInfo]], user_id: str = "") -> list[float]:
        """Score a list of outfit combinations using OutfitCLIPTransformer."""
        self._ensure_groups_loaded()
        if not combos:
            return []

        if not self._outfit_transformer or not hasattr(self, "_FashionItem") or not hasattr(self, "_FashionCompatibilityQuery"):
            return self.score_outfits_batch_fallback(combos)

        # Extract user_id if not provided
        if not user_id and combos and combos[0]:
            try:
                parts = combos[0][0].image_url.split("/")
                if len(parts) > 3:
                    user_id = parts[3]
            except Exception:
                pass

        # Collect all unique wardrobe items in the combos
        unique_items_map = {}
        for combo in combos:
            for item in combo:
                if item.id not in unique_items_map:
                    unique_items_map[item.id] = item

        # Resolve user_id's wardrobe uploads directory
        from ai_svc.config import PROJECT_ROOT

        # Loader for item images
        pil_images = {}
        for item_id, item in unique_items_map.items():
            img_name = item.image_url.split("/")[-1] if item.image_url else f"{item_id}.jpg"
            img_path = None
            for base_dir in [PROJECT_ROOT / "data" / "wardrobe_uploads", Path("/app/data/wardrobe_uploads"), Path("data/wardrobe_uploads")]:
                p = base_dir / user_id / img_name
                if p.exists():
                    img_path = p
                    break

            # If not found, try without user_id directory
            if img_path is None:
                for base_dir in [PROJECT_ROOT / "data" / "wardrobe_uploads", Path("/app/data/wardrobe_uploads"), Path("data/wardrobe_uploads")]:
                    p = base_dir / img_name
                    if p.exists():
                        img_path = p
                        break

            if img_path and img_path.exists():
                try:
                    pil_images[item_id] = Image.open(img_path).convert("RGB")
                except Exception as exc:
                    logger.warning("Failed to open image for item %s: %s", item_id, exc)

            if item_id not in pil_images:
                pil_images[item_id] = Image.new("RGB", (224, 224), color=0)

        # Prepare FashionItems for precomputing
        fashion_items = []
        for item_id, item in unique_items_map.items():
            f_item = self._FashionItem(
                item_id=hash(item_id) % 10000000,
                category=item.label,
                image=pil_images[item_id],
                description=item.name or item.label,
            )
            fashion_items.append(f_item)

        # Batch precompute embeddings
        try:
            embeddings_np = self._outfit_transformer.precompute_clip_embedding(fashion_items)
        except Exception as exc:
            logger.error("Failed to precompute CLIP embeddings: %s", exc)
            return self.score_outfits_batch_fallback(combos)

        # Store computed embeddings
        item_embs = {}
        for i, item_id in enumerate(unique_items_map.keys()):
            item_embs[item_id] = embeddings_np[i]

        # Build queries
        queries = []
        for combo in combos:
            outfit_items = []
            for item in combo:
                f_item = self._FashionItem(
                    item_id=hash(item.id) % 10000000,
                    category=item.label,
                    description=item.name or item.label,
                    embedding=item_embs[item.id]
                )
                outfit_items.append(f_item)
            queries.append(self._FashionCompatibilityQuery(outfit=outfit_items))

        try:
            with torch.inference_mode():
                scores_tensor = self._outfit_transformer.predict_score(queries, use_precomputed_embedding=True)
                if scores_tensor.dim() == 2 and scores_tensor.shape[1] == 1:
                    scores = scores_tensor.squeeze(1).cpu().tolist()
                else:
                    scores = scores_tensor.cpu().tolist()
                if isinstance(scores, float):
                    scores = [scores]
                return [float(s) for s in scores]
        except Exception as exc:
            logger.error("Failed to predict scores using outfit transformer: %s", exc)
            return self.score_outfits_batch_fallback(combos)

    def score_outfits_batch_fallback(self, combos: list[list[WardrobeItemInfo]]) -> list[float]:
        scores = []
        for combo in combos:
            embeddings = [item.embedding for item in combo]
            if not embeddings:
                scores.append(0.0)
                continue
            stacked = np.stack(embeddings, axis=0)
            if len(stacked) > 1:
                norms = np.linalg.norm(stacked, axis=1, keepdims=True)
                normed = stacked / np.maximum(norms, 1e-8)
                sim_matrix = normed @ normed.T
                n = len(stacked)
                off_diag = (sim_matrix.sum() - np.trace(sim_matrix)) / max(n * (n - 1), 1)
                integrity_score = float(np.clip((off_diag + 1) / 2, 0.0, 1.0))
            else:
                integrity_score = 0.5
            scores.append(integrity_score)
        return scores

    def suggest_outfits(
        self,
        items: list[WardrobeItemInfo],
        target_group: str,
        max_combos: int = 50,
        top_k: int = 5,
    ) -> list[OutfitSuggestion]:
        """Generate outfit suggestions from wardrobe items for a target style.

        Enumerates outfit templates, picks items per slot, scores with both models.
        """
        self._ensure_groups_loaded()  # no open_clip needed for scoring
        if not items:
            return []

        # Group items by label
        by_label: dict[str, list[WardrobeItemInfo]] = {}
        for item in items:
            by_label.setdefault(item.label, []).append(item)

        all_candidate_combos = []

        for template in OUTFIT_TEMPLATES:
            # Check if user has items for all slots in this template
            slot_items: list[list[WardrobeItemInfo]] = []
            valid = True
            for slot in template:
                aliases = SLOT_ALIASES.get(slot, {slot})
                candidates = []
                for alias in aliases:
                    candidates.extend(by_label.get(alias, []))
                if not candidates:
                    valid = False
                    break
                slot_items.append(candidates)

            if not valid:
                continue

            # Generate combinations (cap per template to avoid explosion)
            max_per_template = max(1, max_combos // len(OUTFIT_TEMPLATES))
            combos = list(itertools.islice(itertools.product(*slot_items), max_per_template * 10))

            # Deduplicate (same item IDs)
            seen = set()
            unique_combos = []
            for combo in combos:
                key = tuple(sorted(item.id for item in combo))
                if key not in seen and len(set(item.id for item in combo)) == len(combo):
                    seen.add(key)
                    unique_combos.append(combo)
                if len(unique_combos) >= max_per_template:
                    break

            for combo in unique_combos:
                all_candidate_combos.append((list(combo), template))

        if not all_candidate_combos:
            return []

        # Batch score compatibility using score_outfits_batch
        combos_only = [c[0] for c in all_candidate_combos]
        user_id = ""
        try:
            parts = combos_only[0][0].image_url.split("/")
            if len(parts) > 3:
                user_id = parts[3]
        except Exception:
            pass

        integrity_scores = self.score_outfits_batch(combos_only, user_id=user_id)

        # Style score and construct OutfitSuggestion
        suggestions = []
        for i, (combo, template) in enumerate(all_candidate_combos):
            style_score = 0.5
            if torch is not None and self._style_match_model:
                embeddings = [item.embedding for item in combo]
                stacked = np.stack(embeddings, axis=0)
                pooled = stacked.mean(axis=0)
                pooled = pooled / max(float(np.linalg.norm(pooled)), 1e-8)
                pooled_t = torch.tensor(pooled, dtype=torch.float32).unsqueeze(0).to(self._device)
                group_idx = self._group_to_idx.get(target_group, 0)
                target_t = torch.tensor([group_idx], dtype=torch.long).to(self._device)
                count_t = torch.tensor([len(combo)], dtype=torch.float32).to(self._device)
                with torch.inference_mode():
                    logit = self._style_match_model["model"](pooled_t, target_t, count_t)
                    style_score = float(torch.sigmoid(logit).item())
            else:
                style_score = integrity_scores[i]

            integrity_score = integrity_scores[i]
            combined = style_score * 0.6 + integrity_score * 0.4

            suggestions.append(OutfitSuggestion(
                items=combo,
                template=template,
                style_match_score=round(style_score, 4),
                integrity_score=round(integrity_score, 4),
                combined_score=round(combined, 4),
            ))

        suggestions.sort(key=lambda s: s.combined_score, reverse=True)
        return suggestions[:top_k]

    def find_best_style(self, embeddings: list[np.ndarray]) -> dict:
        """Score combo across all styles, return the best match."""
        best_style = "unknown"
        best_scores = {"style_match_score": 0.0, "integrity_score": 0.0, "combined_score": 0.0}
        for style in self.get_style_groups():
            scores = self.score_outfit(embeddings, style)
            if scores["combined_score"] > best_scores["combined_score"]:
                best_scores = scores
                best_style = style
        return {"style": best_style, "scores": best_scores}

    def suggest_random_outfits(
        self,
        items: list[WardrobeItemInfo],
        max_combos: int = 100,
        top_k_per_style: int = 2,
        fixed_item_id: Optional[str] = None,
    ) -> list[OutfitSuggestion]:
        """Generate random combos, infer best style for each, return diverse top outfits."""
        self._ensure_groups_loaded()
        if not items:
            return []

        by_label: dict[str, list[WardrobeItemInfo]] = {}
        item_by_id = {}
        for item in items:
            by_label.setdefault(item.label, []).append(item)
            item_by_id[item.id] = item

        # Verify fixed item
        fixed_item = None
        if fixed_item_id and fixed_item_id in item_by_id:
            fixed_item = item_by_id[fixed_item_id]

        all_combos = []
        for template in OUTFIT_TEMPLATES:
            # If a fixed item is given, skip templates that don't match its label
            if fixed_item:
                # Find valid slots for fixed_item
                matched_slot = None
                for slot in template:
                    aliases = SLOT_ALIASES.get(slot, {slot})
                    if fixed_item.label in aliases:
                        matched_slot = slot
                        break
                if not matched_slot:
                    continue

            slot_items: list[list[WardrobeItemInfo]] = []
            valid = True
            for slot in template:
                aliases = SLOT_ALIASES.get(slot, {slot})
                candidates = []
                for alias in aliases:
                    candidates.extend(by_label.get(alias, []))

                # If this slot matches the fixed item, ONLY use the fixed item for this slot
                if fixed_item and fixed_item.label in aliases:
                    candidates = [fixed_item]

                if not candidates:
                    valid = False
                    break
                slot_items.append(candidates)

            if not valid:
                continue

            # Randomize order of items to produce random combinations when taking a slice
            import random
            for slot_list in slot_items:
                if len(slot_list) > 1:
                    random.shuffle(slot_list)

            # Cap combos to avoid explosion
            max_per_template = max(1, max_combos // len(OUTFIT_TEMPLATES))
            combos = list(itertools.islice(itertools.product(*slot_items), max_per_template * 10))

            seen = set()
            for combo in combos:
                key = tuple(sorted(item.id for item in combo))
                if key not in seen and len(set(item.id for item in combo)) == len(combo):
                    seen.add(key)
                    all_combos.append({"items": list(combo), "template": template})

        # Score them
        import random
        random.shuffle(all_combos)
        all_combos = all_combos[:max_combos]

        if not all_combos:
            return []

        # Batch score compatibility using score_outfits_batch
        combos_only = [c["items"] for c in all_combos]
        user_id = ""
        try:
            parts = combos_only[0][0].image_url.split("/")
            if len(parts) > 3:
                user_id = parts[3]
        except Exception:
            pass

        integrity_scores = self.score_outfits_batch(combos_only, user_id=user_id)

        suggestions_by_style: dict[str, list[OutfitSuggestion]] = {}

        for i, c in enumerate(all_combos):
            combo_items = c["items"]
            integrity_score = integrity_scores[i]

            best_style = "unknown"
            best_style_score = 0.0

            if torch is not None and self._style_match_model:
                embeddings = [item.embedding for item in combo_items]
                stacked = np.stack(embeddings, axis=0)
                pooled = stacked.mean(axis=0)
                pooled = pooled / max(float(np.linalg.norm(pooled)), 1e-8)
                pooled_t = torch.tensor(pooled, dtype=torch.float32).unsqueeze(0).to(self._device)
                count_t = torch.tensor([len(combo_items)], dtype=torch.float32).to(self._device)

                best_style_score = -1.0
                for style in self.get_style_groups():
                    group_idx = self._group_to_idx.get(style, 0)
                    target_t = torch.tensor([group_idx], dtype=torch.long).to(self._device)
                    with torch.inference_mode():
                        logit = self._style_match_model["model"](pooled_t, target_t, count_t)
                        style_score = float(torch.sigmoid(logit).item())
                    if style_score > best_style_score:
                        best_style_score = style_score
                        best_style = style
            else:
                best_style_score = integrity_score
                best_style = "unknown" if not self.get_style_groups() else self.get_style_groups()[0]

            combined = best_style_score * 0.6 + integrity_score * 0.4

            sug = OutfitSuggestion(
                items=combo_items,
                template=c["template"],
                style_match_score=round(best_style_score, 4),
                integrity_score=round(integrity_score, 4),
                combined_score=round(combined, 4),
            )
            sug.best_style = best_style

            suggestions_by_style.setdefault(sug.best_style, []).append(sug)

        # Pick top K per style
        final_suggestions = []
        for style, sugs in suggestions_by_style.items():
            sugs.sort(key=lambda x: x.combined_score, reverse=True)
            final_suggestions.extend(sugs[:top_k_per_style])

        # Overall sort
        final_suggestions.sort(key=lambda x: x.combined_score, reverse=True)
        return final_suggestions

    def get_style_groups(self) -> list[str]:
        """Return available style group names. No open_clip needed."""
        self._ensure_groups_loaded()
        return sorted(self._group_to_idx.keys())


# Module-level singleton
_engine: Optional[WardrobeEngine] = None


def get_wardrobe_engine() -> WardrobeEngine:
    global _engine
    if _engine is None:
        _engine = WardrobeEngine()
    return _engine
