"""
Pluggable Virtual Try-On backends.

One small interface — `VTONBackend.run(person, garment, category) -> PIL.Image` —
with three implementations so the model can be swapped via the VTON_MODEL env
var (see scripts/switch_vton.py):

    fashn   → fashn-vton (the current model; fully wired)
    fitdit  → BoyuanJiang/FitDiT   (external_models/FitDiT + weights)
    leffa   → franciszzj/Leffa     (external_models/Leffa  + weights)

`category` is the app's vocabulary ("tops" | "bottoms" | "one-pieces") and each
backend maps it to its own labels.

Only fashn is verified end-to-end here. fitdit/leffa load lazily from their repo
+ weights dirs and raise a clear, actionable error if those aren't present yet —
so switching to them is a config flip once the weights are downloaded.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Optional

from PIL import Image

logger = logging.getLogger("ml.vton")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = PROJECT_ROOT / "external_models"

# app category → backend-specific label
_FITDIT_CAT = {"tops": "Upper-body", "bottoms": "Lower-body", "one-pieces": "Dresses"}
_LEFFA_CAT = {"tops": "upper_body", "bottoms": "lower_body", "one-pieces": "dresses"}


class VTONBackend:
    name = "base"

    def available(self) -> bool:
        raise NotImplementedError

    def run(self, person: Image.Image, garment: Image.Image, category: str) -> Image.Image:
        raise NotImplementedError


# ── FASHN (current, working) ─────────────────────────────────────────────────
class FashnBackend(VTONBackend):
    name = "fashn"

    def __init__(self):
        self._pipe = None

    def _weights_dir(self) -> Path:
        return Path(os.getenv("FASHN_WEIGHTS_DIR", str(PROJECT_ROOT / "fashn-vton" / "weights")))

    def available(self) -> bool:
        return (self._weights_dir() / "model.safetensors").exists()

    def _load(self):
        if self._pipe is None:
            sys.path.insert(0, str(PROJECT_ROOT / "fashn-vton" / "src"))
            from fashn_vton import TryOnPipeline
            self._pipe = TryOnPipeline(weights_dir=str(self._weights_dir()))
            logger.info("FASHN VTON loaded")
        return self._pipe

    def run(self, person, garment, category):
        res = self._load()(person_image=person, garment_image=garment, category=category)
        return res.images[0]


# ── FitDiT (BoyuanJiang/FitDiT) ──────────────────────────────────────────────
class FitDiTBackend(VTONBackend):
    name = "fitdit"

    def __init__(self):
        self._gen = None
        self.repo = Path(os.getenv("FITDIT_DIR", str(EXTERNAL / "FitDiT")))
        # model_root holds the downloaded weights (transformer_*, pose_guider, ...).
        self.model_root = Path(os.getenv("FITDIT_MODEL_ROOT", str(self.repo / "weights")))

    def available(self) -> bool:
        return self.repo.exists() and self.model_root.exists() and any(self.model_root.iterdir())

    def _load(self):
        if self._gen is None:
            if not self.available():
                raise RuntimeError(
                    f"FitDiT weights not found at {self.model_root}. Download with: "
                    "python scripts/download_vton_models.py --model fitdit"
                )
            sys.path.insert(0, str(self.repo))
            from gradio_sd3 import FitDiTGenerator  # type: ignore
            self._gen = FitDiTGenerator(model_root=str(self.model_root),
                                        device=os.getenv("VTON_DEVICE", "cuda:0"))
            logger.info("FitDiT loaded from %s", self.model_root)
        return self._gen

    def run(self, person, garment, category):
        gen = self._load()
        cat = _FITDIT_CAT.get(category, "Upper-body")
        mask, pose = gen.generate_mask(person, cat, 0, 0, 0, 0)
        out = gen.process(person, garment, mask, pose, n_steps=20, image_scale=2.0,
                          seed=42, num_images_per_prompt=1, resolution="768x1024")
        return out[0] if isinstance(out, (list, tuple)) else out


# ── Leffa (franciszzj/Leffa) ─────────────────────────────────────────────────
class LeffaBackend(VTONBackend):
    name = "leffa"

    def __init__(self):
        self._model = None
        # Leffa inference code lives in the GitHub repo; the HF repo holds weights.
        self.code_dir = Path(os.getenv("LEFFA_DIR", str(EXTERNAL / "Leffa")))
        self.ckpts = Path(os.getenv("LEFFA_CKPTS", str(self.code_dir / "ckpts")))

    def available(self) -> bool:
        return (self.code_dir / "leffa").exists() and self.ckpts.exists()

    def _load(self):
        if self._model is None:
            if not self.available():
                raise RuntimeError(
                    "Leffa not set up. Clone the code repo and weights: "
                    "python scripts/download_vton_models.py --model leffa"
                )
            sys.path.insert(0, str(self.code_dir))
            from leffa.inference import LeffaInference  # type: ignore
            from leffa.model import LeffaModel  # type: ignore
            model = LeffaModel(
                pretrained_model_name_or_path=str(self.ckpts / "stable-diffusion-inpainting"),
                pretrained_model=str(self.ckpts / "virtual_tryon.pth"),
            )
            self._model = LeffaInference(model=model)
            logger.info("Leffa loaded")
        return self._model

    def run(self, person, garment, category):
        infer = self._load()
        # Leffa expects preprocessed (mask/densepose) inputs; this calls its
        # high-level inference with the source person + reference garment.
        data = {"src_image": [person], "ref_image": [garment]}
        out = infer(data)
        imgs = out.get("generated_image") if isinstance(out, dict) else out
        return imgs[0]


_BACKENDS = {"fashn": FashnBackend, "fitdit": FitDiTBackend, "leffa": LeffaBackend}


def _model_from_env_file() -> Optional[str]:
    """Read VTON_MODEL from the repo .env so manual helper launches respect the
    switch even without the var exported."""
    env = PROJECT_ROOT / ".env"
    if not env.exists():
        return None
    try:
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("VTON_MODEL="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        pass
    return None


def get_backend(name: Optional[str] = None) -> VTONBackend:
    name = (name or os.getenv("VTON_MODEL") or _model_from_env_file() or "fashn").strip().lower()
    cls = _BACKENDS.get(name, FashnBackend)
    return cls()

