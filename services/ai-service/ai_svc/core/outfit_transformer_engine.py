"""
OutfitTransformerEngine — fashion-recommendation engine backed by the
Outfit Transformer (CLIP variant), trained on Polyvore.

It wraps the model from the `outfit-transformer/` repo and exposes three
operations the app needs:

  • score_outfit(items)                 → compatibility score in [0, 1]
  • recommend_combinations(items, ...)  → best outfits assembled from a user's
                                          OWN wardrobe items (ranked by CP score)
  • complete_outfit(seed, cands, ...)   → rank candidate items by how well they
                                          complement a partial outfit (CIR)

Design notes
------------
- Two checkpoints ship with the repo: a Compatibility (CP) checkpoint and a
  Complementary (CIR) checkpoint. We lazily load each for its task; if only one
  is available we reuse it for both (the demo does this with a single ckpt).
- We pass PIL images straight to the model (use_precomputed_embedding=False),
  exactly like outfit-transformer/src/demo/3_run.py.
- A user's wardrobe is small, so complementary retrieval is brute-force cosine
  over the candidate items (no FAISS needed). FAISS is only worth it for the
  big Polyvore index, which is a later step.

This module imports torch and the outfit-transformer package lazily so the rest
of ai-service can import it without those heavy deps present. It is meant to run
inside the GPU model helper (scripts/ml_backend.py).
"""
from __future__ import annotations

import itertools
import logging
import os
from pathlib import Path
from typing import Dict, List, Optional, Sequence

logger = logging.getLogger("ai.outfit_transformer")

# Default repo location: <project_root>/outfit-transformer
# __file__ = <root>/services/ai-service/ai_svc/core/outfit_transformer_engine.py
# parents: 0=core 1=ai_svc 2=ai-service 3=services 4=<root>
# Inside the Docker container the file lives at /app/ai_svc/core/... (only 3
# parents), so guard the lookup — there the module is only used for its
# category taxonomy helpers, never for loading the model.
def _default_repo() -> Path:
    parents = Path(__file__).resolve().parents
    if len(parents) > 4:
        return parents[4] / "outfit-transformer"
    return Path("/app/outfit-transformer")


_DEFAULT_REPO = _default_repo()
_BACKEND_OT = "outfit_transformer"
_BACKEND_LIGHTWEIGHT = "lightweight"

# Checkpoint filenames as shipped in the repo (note the repo's spelling).
_CP_CKPT_NAMES = ["compatibility_clip_best.pth", "compatibillity_clip_best.pth"]
_CIR_CKPT_NAMES = ["complementary_clip_best.pth", "complementary_clip_best.pt"]

# Major slots used to assemble whole outfits from a wardrobe. One item per slot.
# Categories are normalized into these buckets.
OUTFIT_SLOTS = ["tops", "bottoms", "outerwear", "shoes", "bags", "accessories"]
_INDEX_SLOTS = ["tops", "bottoms", "outerwear", "shoes", "bags", "accessories", "all-body"]
_LIGHTWEIGHT_DIM = 14
# An "all-body" item (dress/jumpsuit) replaces tops+bottoms.
_CATEGORY_BUCKETS = {
    "tops": "tops", "top": "tops", "shirt": "tops", "t-shirt": "tops", "tee": "tops",
    "blouse": "tops", "sweater": "tops", "knit": "tops", "hoodie": "tops",
    "bottoms": "bottoms", "bottom": "bottoms", "pants": "bottoms", "trousers": "bottoms",
    "jeans": "bottoms", "skirt": "bottoms", "shorts": "bottoms",
    "outerwear": "outerwear", "jacket": "outerwear", "coat": "outerwear", "blazer": "outerwear",
    "shoes": "shoes", "shoe": "shoes", "sneakers": "shoes", "boots": "shoes", "heels": "shoes",
    "feet": "shoes",  # wardrobe label for footwear
    "bags": "bags", "bag": "bags", "handbag": "bags", "backpack": "bags",
    "accessories": "accessories", "accessory": "accessories", "hat": "accessories",
    "scarf": "accessories", "sunglasses": "accessories", "jewellery": "accessories",
    "jewelry": "accessories", "belt": "accessories", "watch": "accessories",
    "all-body": "all-body", "dress": "all-body", "jumpsuit": "all-body", "one-pieces": "all-body",
    "one-piece": "all-body",
}


def normalize_category(raw: Optional[str]) -> str:
    """Map a free-form label to an OUTFIT_SLOTS bucket (or 'accessories')."""
    if not raw:
        return "accessories"
    key = str(raw).strip().lower()
    if key in _CATEGORY_BUCKETS:
        return _CATEGORY_BUCKETS[key]
    for token, bucket in _CATEGORY_BUCKETS.items():
        if token in key:
            return bucket
    return "accessories"


class OutfitTransformerEngine:
    def __init__(self, repo_dir: Optional[str] = None, device: Optional[str] = None):
        self.repo_dir = Path(repo_dir or os.environ.get("OUTFIT_TRANSFORMER_DIR") or _DEFAULT_REPO)
        self._device = device
        self._models: Dict[str, object] = {}  # task -> model
        self._datatypes = None
        self._torch = None
        self._last_embedding_backend = "unknown"
        self._last_operation_backend = "unknown"

    @property
    def last_embedding_backend(self) -> str:
        return self._last_embedding_backend

    @property
    def last_operation_backend(self) -> str:
        return self._last_operation_backend

    @property
    def lightweight_embedding_dim(self) -> int:
        return _LIGHTWEIGHT_DIM

    # ── lazy infra ────────────────────────────────────────────────────────
    def _ensure_imports(self):
        if self._torch is not None:
            return
        import sys
        repo = str(self.repo_dir)
        if repo not in sys.path:
            sys.path.insert(0, repo)
        import torch  # noqa
        from src.data import datatypes  # type: ignore
        self._torch = torch
        self._datatypes = datatypes
        if self._device is None:
            self._device = "cuda" if torch.cuda.is_available() else "cpu"

    def _find_ckpt(self, names: Sequence[str]) -> Optional[Path]:
        for n in names:
            p = self.repo_dir / n
            if p.exists():
                return p
        # fall back to any *.pth in the repo root
        for p in self.repo_dir.glob("*.pth"):
            return p
        return None

    def _get_model(self, task: str):
        """task ∈ {'compatibility', 'complementary'}; reuses a single ckpt if only one exists."""
        if task in self._models:
            return self._models[task]
        self._ensure_imports()
        from src.models.load import load_model  # type: ignore

        names = _CP_CKPT_NAMES if task == "compatibility" else _CIR_CKPT_NAMES
        ckpt = self._find_ckpt(names)
        if ckpt is None:
            raise FileNotFoundError(
                f"No Outfit Transformer checkpoint for task '{task}' under {self.repo_dir}"
            )
        logger.info("Loading Outfit Transformer (%s) from %s on %s", task, ckpt.name, self._device)
        model = load_model(model_type="clip", checkpoint=str(ckpt))
        model.eval()
        self._models[task] = model
        return model

    def _to_items(self, items: List[dict]):
        """Build FashionItem objects from {id, category, image(PIL), description?}."""
        FashionItem = self._datatypes.FashionItem
        out = []
        for it in items:
            out.append(FashionItem(
                image=it["image"],
                description=it.get("description") or it.get("category") or "",
                category=normalize_category(it.get("category")),
                metadata={"id": str(it.get("id"))},
            ))
        return out

    def _lightweight_item_embedding(self, item: dict):
        """Small deterministic fallback embedding for smoke tests and local demos.

        It is not a trained fashion model. It lets gender-filtered Polyvore
        retrieval and own-wardrobe flows keep working until torch/checkpoints
        are installed for the real Outfit Transformer backend.
        """
        import numpy as np

        image = item.get("image")
        if image is not None:
            try:
                img = image.convert("RGB").resize((64, 64))
                arr = np.asarray(img, dtype=np.float32) / 255.0
                flat = arr.reshape(-1, 3)
                color_mean = flat.mean(axis=0)
                color_std = flat.std(axis=0)
                brightness = np.array([flat.mean()], dtype=np.float32)
            except Exception:
                color_mean = np.zeros(3, dtype=np.float32)
                color_std = np.zeros(3, dtype=np.float32)
                brightness = np.zeros(1, dtype=np.float32)
        else:
            color_mean = np.zeros(3, dtype=np.float32)
            color_std = np.zeros(3, dtype=np.float32)
            brightness = np.zeros(1, dtype=np.float32)

        slot = normalize_category(item.get("category"))
        slot_vec = np.zeros(len(_INDEX_SLOTS), dtype=np.float32)
        if slot in _INDEX_SLOTS:
            slot_vec[_INDEX_SLOTS.index(slot)] = 1.0

        vec = np.concatenate([color_mean, color_std, brightness, slot_vec]).astype("float32")
        norm = float(np.linalg.norm(vec))
        return vec / max(norm, 1e-8)

    def _embed_items_lightweight(self, items: List[dict]):
        import numpy as np

        if not items:
            return np.zeros((0, _LIGHTWEIGHT_DIM), dtype="float32")
        return np.stack([self._lightweight_item_embedding(item) for item in items], axis=0).astype("float32")

    def embed_items_lightweight(self, items: List[dict]):
        """Public smoke-test embedding path used when OT checkpoints are not installed."""
        self._last_embedding_backend = _BACKEND_LIGHTWEIGHT
        return self._embed_items_lightweight(items)

    def _score_batch_lightweight(self, outfits: List[List[dict]]) -> List[float]:
        import numpy as np

        scores = []
        for outfit in outfits:
            if len(outfit) < 2:
                scores.append(0.0)
                continue
            emb = self._embed_items_lightweight(outfit)
            sim = emb @ emb.T
            n = len(outfit)
            off_diag = (float(sim.sum()) - float(np.trace(sim))) / max(n * (n - 1), 1)
            scores.append(float(np.clip((off_diag + 1.0) / 2.0, 0.0, 1.0)))
        return scores

    def _complete_outfit_lightweight(
        self, seed_items: List[dict], candidate_items: List[dict],
        target_category: str = "", top_k: int = 5,
    ) -> List[dict]:
        import numpy as np

        tgt = normalize_category(target_category) if target_category else None
        candidates = candidate_items
        if tgt:
            candidates = [it for it in candidate_items if normalize_category(it.get("category")) == tgt]
            if not candidates:
                # Never leak other classes into an explicitly requested slot.
                return []

        seed_emb = self._embed_items_lightweight(seed_items)
        cand_emb = self._embed_items_lightweight(candidates)
        if seed_emb.shape[0] == 0 or cand_emb.shape[0] == 0:
            return []

        q = seed_emb.mean(axis=0)
        q = q / max(float(np.linalg.norm(q)), 1e-8)
        sims = cand_emb @ q
        order = np.argsort(-sims)[:top_k]
        self._last_operation_backend = _BACKEND_LIGHTWEIGHT
        return [
            {
                "item_id": str(candidates[int(i)].get("id")),
                "category": normalize_category(candidates[int(i)].get("category")),
                "score": round(float(sims[int(i)]), 4),
                "backend": _BACKEND_LIGHTWEIGHT,
            }
            for i in order
        ]

    def _complete_from_polyvore_lightweight(
        self, seed_items: List[dict], emb, manifest: list[dict],
        target_category: str = "", top_k: int = 8,
    ) -> List[dict]:
        import numpy as np

        if emb.shape[1] != _LIGHTWEIGHT_DIM:
            raise RuntimeError(
                "Polyvore index was built for Outfit Transformer embeddings, "
                "but the Outfit Transformer backend is not available."
            )

        tgt = normalize_category(target_category) if target_category else None
        idxs = list(range(len(manifest)))
        if tgt:
            idxs = [i for i in idxs if normalize_category(manifest[i].get("slot")) == tgt]
            if not idxs:
                # Never leak other classes into an explicitly requested slot.
                return []

        seed_emb = self._embed_items_lightweight(seed_items)
        if seed_emb.shape[0] == 0:
            return []
        q = seed_emb.mean(axis=0)
        q = q / max(float(np.linalg.norm(q)), 1e-8)

        cand = emb[idxs]
        sims = cand @ q
        order = np.argsort(-sims)[:top_k]
        out = []
        for o in order:
            mi = manifest[idxs[int(o)]]
            out.append({
                "item_id": mi.get("item_id"),
                "score": round(float(sims[int(o)]), 4),
                "image": mi.get("image"),
                "category": mi.get("category") or mi.get("slot"),
                "backend": _BACKEND_LIGHTWEIGHT,
            })
        self._last_operation_backend = _BACKEND_LIGHTWEIGHT
        return out

    def embed_items(self, items: List[dict], chunk: int = 32):
        """
        Return an (N, D) float32 numpy array of per-item embeddings (the same
        space embed_query produces, so dot-product = compatibility). Used to
        precompute the Polyvore index and to embed wardrobe items.
        """
        import numpy as np
        try:
            self._ensure_imports()
            torch = self._torch
            model = self._get_model("complementary")
            out = []
            with torch.no_grad():
                for i in range(0, len(items), chunk):
                    fitems = self._to_items(items[i:i + chunk])
                    emb = model.embed_item(fitems, use_precomputed_embedding=False)
                    out.append(emb.detach().cpu().numpy())
                    logger.info("[OT embed] %d/%d items embedded", min(i + chunk, len(items)), len(items))
            self._last_embedding_backend = _BACKEND_OT
            return np.concatenate(out, axis=0).astype("float32") if out else np.zeros((0, 128), "float32")
        except Exception as exc:
            logger.warning("Outfit Transformer embed unavailable; using lightweight fallback: %s", exc)
            self._last_embedding_backend = _BACKEND_LIGHTWEIGHT
            return self._embed_items_lightweight(items)

    # ── operations ────────────────────────────────────────────────────────
    def score_outfit(self, items: List[dict]) -> float:
        """Compatibility score in [0,1] for a set of items worn together."""
        if len(items) < 2:
            return 0.0
        try:
            self._ensure_imports()
            torch = self._torch
            model = self._get_model("compatibility")
            fitems = self._to_items(items)
            Query = self._datatypes.FashionCompatibilityQuery
            with torch.no_grad():
                s = model.predict_score([Query(outfit=fitems)], use_precomputed_embedding=False)[0]
            self._last_operation_backend = _BACKEND_OT
            return float(s.detach().cpu())
        except Exception as exc:
            logger.warning("Outfit Transformer scoring unavailable; using lightweight fallback: %s", exc)
            self._last_operation_backend = _BACKEND_LIGHTWEIGHT
            return self._score_batch_lightweight([items])[0]

    def _score_batch(self, outfits: List[List[dict]], chunk: int = 32) -> List[float]:
        try:
            self._ensure_imports()
            torch = self._torch
            model = self._get_model("compatibility")
            Query = self._datatypes.FashionCompatibilityQuery
            scores: List[float] = []
            with torch.no_grad():
                n_chunks = (len(outfits) + chunk - 1) // chunk
                for ci, i in enumerate(range(0, len(outfits), chunk)):
                    batch = outfits[i:i + chunk]
                    queries = [Query(outfit=self._to_items(o)) for o in batch]
                    out = model.predict_score(queries, use_precomputed_embedding=False)
                    scores.extend([float(x) for x in out.detach().cpu().flatten().tolist()])
                    logger.info("[OT CP] scored chunk %d/%d (%d outfits)", ci + 1, n_chunks, len(batch))
            self._last_operation_backend = _BACKEND_OT
            return scores
        except Exception as exc:
            logger.warning("Outfit Transformer batch scoring unavailable; using lightweight fallback: %s", exc)
            self._last_operation_backend = _BACKEND_LIGHTWEIGHT
            return self._score_batch_lightweight(outfits)

    def recommend_combinations(
        self, items: List[dict], top_k: int = 5, max_candidates: int = 200,
        fixed_item_id: Optional[str] = None,
        fixed_item_ids: Optional[Sequence[str]] = None,
    ) -> List[dict]:
        """
        Assemble whole outfits from the user's OWN wardrobe and rank by CP score.

        Strategy: bucket items by slot, then take the cartesian product across
        the present slots (one item per slot), requiring at least a top+bottom
        OR an all-body item. Cap the candidate set (sampled) to bound compute.

        If `fixed_item_id`/`fixed_item_ids` are given, every assembled outfit is
        forced to INCLUDE those items (their slots are pinned to just that item)
        — i.e. "best outfits that contain these pieces".
        """
        import random

        by_slot: Dict[str, List[dict]] = {}
        for it in items:
            by_slot.setdefault(normalize_category(it.get("category")), []).append(it)

        # Pin every fixed item's slot to only that item so it appears in every outfit.
        pinned = [str(x) for x in (fixed_item_ids or [])]
        if fixed_item_id and str(fixed_item_id) not in pinned:
            pinned.append(str(fixed_item_id))
        fixed_slots = []
        for pid in pinned:
            fixed_item = next((it for it in items if str(it.get("id")) == pid), None)
            if fixed_item is not None:
                slot = normalize_category(fixed_item.get("category"))
                by_slot[slot] = [fixed_item]
                fixed_slots.append(slot)
        logger.info("[OT mode1 recommend] wardrobe=%d items, slots=%s, fixed=%s(%s)",
                    len(items), {k: len(v) for k, v in by_slot.items()}, pinned, fixed_slots)

        candidates: List[List[dict]] = []

        def add_products(slot_lists: List[List[dict]]):
            for combo in itertools.product(*slot_lists):
                candidates.append(list(combo))
                if len(candidates) >= max_candidates * 4:
                    return

        # Outfits built around top+bottom (+ optional outerwear/shoes/bag/acc)
        if by_slot.get("tops") and by_slot.get("bottoms"):
            optional = [by_slot[s] for s in ["outerwear", "shoes", "bags", "accessories"] if by_slot.get(s)]
            add_products([by_slot["tops"], by_slot["bottoms"], *optional])
        # Outfits built around an all-body item (+ optional layers/extras)
        if by_slot.get("all-body"):
            optional = [by_slot[s] for s in ["outerwear", "shoes", "bags", "accessories"] if by_slot.get(s)]
            add_products([by_slot["all-body"], *optional])

        # Drop combos that miss any pinned item (e.g. the all-body branch cannot
        # contain a pinned bottoms item).
        if pinned:
            pinned_set = set(pinned)
            candidates = [
                combo for combo in candidates
                if pinned_set <= {str(it.get("id")) for it in combo}
            ]

        if not candidates:
            logger.warning("[OT mode1 recommend] no candidate outfits — need top+bottom or all-body")
            return []
        logger.info("[OT mode1 recommend] generated %d candidate outfits", len(candidates))

        # Sample down if we generated too many.
        if len(candidates) > max_candidates:
            candidates = random.sample(candidates, max_candidates)
            logger.info("[OT mode1 recommend] sampled down to %d for scoring", len(candidates))

        scores = self._score_batch(candidates)
        ranked = sorted(zip(candidates, scores), key=lambda x: x[1], reverse=True)[:top_k]
        logger.info("[OT mode1 recommend] CP scoring done; top score=%.4f, returning %d",
                    ranked[0][1] if ranked else -1, len(ranked))
        return [
            {
                "item_ids": [str(it.get("id")) for it in combo],
                "categories": [normalize_category(it.get("category")) for it in combo],
                "score": round(score, 4),
            }
            for combo, score in ranked
        ]

    # Cache of loaded Polyvore indices: {(index_dir, gender): (emb, manifest, meta)}
    _poly_cache: Dict[tuple, tuple] = {}

    def _load_polyvore_index(self, index_dir: str, gender: str):
        import json
        import numpy as np
        key = (index_dir, gender)
        if key in self._poly_cache:
            return self._poly_cache[key]
        d = Path(index_dir)
        emb_path = d / f"polyvore_{gender}_embeddings.npy"
        man_path = d / f"polyvore_{gender}_manifest.json"
        if not emb_path.exists() or not man_path.exists():
            raise FileNotFoundError(
                f"Polyvore index for '{gender}' not found in {index_dir}. "
                "Build it with scripts/polyvore_ingest.py"
            )
        meta_path = d / f"polyvore_{gender}_meta.json"
        emb = np.load(str(emb_path)).astype("float32")
        manifest = json.loads(man_path.read_text(encoding="utf-8"))
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        self._poly_cache[key] = (emb, manifest, meta)
        return emb, manifest, meta

    def complete_from_polyvore(
        self, seed_items: List[dict], gender: str, index_dir: str,
        target_category: str = "", top_k: int = 8,
    ) -> List[dict]:
        """
        CIR over the FULL Polyvore catalog (the model's headline capability):
        build the target-item embedding from the seed outfit (+ target category)
        and KNN-search it against the pre-embedded, gender-filtered catalog.

        Returns [{item_id, score, image, category, name}] where `image` is the
        source path from the manifest (the caller serves/copies it).
        """
        if not seed_items:
            return []
        import numpy as np

        emb, manifest, meta = self._load_polyvore_index(index_dir, gender)
        logger.info("[OT mode3 polyvore-CIR] seed=%d items, gender=%s, catalog=%d items",
                    len(seed_items), gender, emb.shape[0])
        if emb.shape[0] == 0:
            return []

        backend = meta.get("backend")
        if backend == _BACKEND_LIGHTWEIGHT:
            self._last_operation_backend = _BACKEND_LIGHTWEIGHT
            return self._complete_from_polyvore_lightweight(
                seed_items, emb, manifest, target_category=target_category, top_k=top_k
            )

        try:
            self._ensure_imports()
            torch = self._torch
            model = self._get_model("complementary")
            ComplQuery = self._datatypes.FashionComplementaryQuery
        except Exception as exc:
            logger.warning("Outfit Transformer Polyvore query unavailable: %s", exc)
            self._last_operation_backend = _BACKEND_LIGHTWEIGHT
            return self._complete_from_polyvore_lightweight(
                seed_items, emb, manifest, target_category=target_category, top_k=top_k
            )

        # Optionally restrict candidates to the target slot. Strict: if the
        # catalog has no items in that slot we return nothing — recommending a
        # shoe for the "bag" slot is worse than recommending nothing.
        tgt = normalize_category(target_category) if target_category else None
        idxs = list(range(len(manifest)))
        if tgt:
            filtered = [i for i in idxs if normalize_category(manifest[i].get("slot")) == tgt]
            logger.info("[OT mode3 polyvore-CIR] target slot=%s → %d/%d catalog candidates",
                        tgt, len(filtered), len(idxs))
            if not filtered:
                self._last_operation_backend = _BACKEND_OT
                return []
            idxs = filtered

        seed = self._to_items(seed_items)
        with torch.no_grad():
            logger.info("[OT mode3 polyvore-CIR] building CIR target embedding...")
            q = model.embed_query(
                [ComplQuery(outfit=seed, category=tgt or "Unknown")],
                use_precomputed_embedding=False,
            ).squeeze(0).detach().cpu().numpy()  # [D]

        cand = emb[idxs]                          # [N, D]
        sims = cand @ q                           # cosine (both L2-normalized)
        order = np.argsort(-sims)[:top_k]
        logger.info("[OT mode3 polyvore-CIR] KNN done over %d candidates; top score=%.4f",
                    len(idxs), float(sims[order[0]]) if len(order) else -1)
        out = []
        for o in order:
            mi = manifest[idxs[int(o)]]
            out.append({
                "item_id": mi.get("item_id"),
                "score": round(float(sims[int(o)]), 4),
                "image": mi.get("image"),
                "category": mi.get("category") or mi.get("slot"),
                "backend": _BACKEND_OT,
            })
        self._last_operation_backend = _BACKEND_OT
        return out

    def complete_from_polyvore_per_slot(
        self, seed_items: List[dict], gender: str, index_dir: str,
        exclude_slots: Optional[Sequence[str]] = None, top_k_per_slot: int = 3,
    ) -> Dict[str, List[dict]]:
        """
        Taxonomy-aware CIR over the Polyvore catalog: for EVERY taxonomy slot
        (tops, bottoms, outerwear, shoes, bags, accessories, all-body) except the
        seed items' own slots, retrieve the best-matching catalog items.

        Returns {slot: [{item_id, score, image, category, backend}, ...]} so the
        caller can present one ranked shelf per missing class instead of a single
        globally ranked list that one dominant class can monopolize.
        """
        if not seed_items:
            return {}
        excluded = {normalize_category(s) for s in (exclude_slots or [])}
        # The seed's own classes are always excluded — we recommend what's missing.
        excluded |= {normalize_category(it.get("category")) for it in seed_items}
        # An all-body seed (dress) covers both tops and bottoms; conversely a
        # top or bottom seed makes an extra dress suggestion redundant.
        if "all-body" in excluded:
            excluded |= {"tops", "bottoms"}
        if excluded & {"tops", "bottoms"}:
            excluded.add("all-body")
        target_slots = [s for s in _INDEX_SLOTS if s not in excluded]

        out: Dict[str, List[dict]] = {}
        for slot in target_slots:
            try:
                results = self.complete_from_polyvore(
                    seed_items, gender=gender, index_dir=index_dir,
                    target_category=slot, top_k=top_k_per_slot,
                )
            except FileNotFoundError:
                raise
            except Exception as exc:
                logger.warning("[OT per-slot polyvore] slot=%s failed: %s", slot, exc)
                results = []
            # Keep only true slot matches: complete_from_polyvore falls back to the
            # whole catalog when a slot has no candidates, which would leak other
            # classes into this shelf.
            results = [r for r in results if normalize_category(r.get("category")) == slot]
            if results:
                out[slot] = results
        logger.info("[OT per-slot polyvore] seed_slots_excluded=%s → slots=%s",
                    sorted(excluded), {k: len(v) for k, v in out.items()})
        return out

    def complete_outfit(
        self, seed_items: List[dict], candidate_items: List[dict],
        target_category: str = "", top_k: int = 5,
    ) -> List[dict]:
        """
        Rank `candidate_items` by how well each complements the `seed_items`
        partial outfit (Complementary Item Retrieval). Brute-force cosine since
        a wardrobe is small.
        """
        if not seed_items or not candidate_items:
            return []
        try:
            self._ensure_imports()
            torch = self._torch
            model = self._get_model("complementary")
            ComplQuery = self._datatypes.FashionComplementaryQuery
        except Exception as exc:
            logger.warning("Outfit Transformer complementary retrieval unavailable; using lightweight fallback: %s", exc)
            self._last_operation_backend = _BACKEND_LIGHTWEIGHT
            return self._complete_outfit_lightweight(
                seed_items, candidate_items, target_category=target_category, top_k=top_k
            )

        tgt = normalize_category(target_category) if target_category else "Unknown"
        logger.info("[OT mode2 complete-own] seed=%d items (%s), candidates=%d, target=%s",
                    len(seed_items), [normalize_category(s.get("category")) for s in seed_items],
                    len(candidate_items), tgt)
        seed = self._to_items(seed_items)
        cands = self._to_items(candidate_items)
        with torch.no_grad():
            logger.info("[OT mode2 complete-own] building CIR target embedding from seed...")
            q = model.embed_query(
                [ComplQuery(outfit=seed, category=tgt)],
                use_precomputed_embedding=False,
            )  # [1, D], normalized
            logger.info("[OT mode2 complete-own] embedding %d candidate items...", len(cands))
            cand_emb = model.embed_item(cands, use_precomputed_embedding=False)  # [N, D]
            sims = torch.matmul(cand_emb, q.squeeze(0))  # [N]
            sims = sims.detach().cpu().tolist()

        ranked = sorted(zip(candidate_items, sims), key=lambda x: x[1], reverse=True)[:top_k]
        logger.info("[OT mode2 complete-own] ranked; top=%s score=%.4f",
                    normalize_category(ranked[0][0].get("category")) if ranked else "-",
                    ranked[0][1] if ranked else -1)
        self._last_operation_backend = _BACKEND_OT
        return [
            {
                "item_id": str(it.get("id")),
                "category": normalize_category(it.get("category")),
                "score": round(float(score), 4),
                "backend": _BACKEND_OT,
            }
            for it, score in ranked
        ]
