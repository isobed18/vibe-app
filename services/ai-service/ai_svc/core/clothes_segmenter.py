"""
Clothes segmentation / background removal using mattmdjaga/segformer_b2_clothes.

Given a user's photo, keep only the garment pixels (and accessories) and paint
everything else — background, skin, hair, face, limbs — a clean white. This
matches the isolated-garment look the Outfit Transformer (and the wardrobe
embedder) were trained on, so user-uploaded items recommend well.

Runs in the GPU model helper (lazy-loaded). Heavy deps (torch/transformers)
imported lazily so the rest of ai-service can import this module freely.
"""
from __future__ import annotations

import logging
from typing import Optional

from PIL import Image

logger = logging.getLogger("ai.clothes_seg")

# segformer_b2_clothes label ids → which to KEEP as garment/accessory.
# 0 Background,1 Hat,2 Hair,3 Sunglasses,4 Upper-clothes,5 Skirt,6 Pants,7 Dress,
# 8 Belt,9 Left-shoe,10 Right-shoe,11 Face,12 Left-leg,13 Right-leg,14 Left-arm,
# 15 Right-arm,16 Bag,17 Scarf
KEEP_LABELS = {1, 4, 5, 6, 7, 8, 9, 10, 16, 17}

MODEL_ID = "mattmdjaga/segformer_b2_clothes"


class ClothesSegmenter:
    def __init__(self, device: Optional[str] = None):
        self._model = None
        self._processor = None
        self._device = device
        self._torch = None

    def _load(self):
        if self._model is not None:
            return
        import torch
        from transformers import SegformerForSemanticSegmentation, SegformerImageProcessor
        self._torch = torch
        if self._device is None:
            self._device = "cuda" if torch.cuda.is_available() else "cpu"
        self._processor = SegformerImageProcessor.from_pretrained(MODEL_ID)
        self._model = SegformerForSemanticSegmentation.from_pretrained(MODEL_ID).to(self._device).eval()
        logger.info("segformer_b2_clothes loaded on %s", self._device)

    def segment_mask(self, image: Image.Image):
        """Return an (H,W) numpy array of label ids for the image."""
        import numpy as np
        self._load()
        torch = self._torch
        inputs = self._processor(images=image, return_tensors="pt").to(self._device)
        with torch.no_grad():
            logits = self._model(**inputs).logits  # [1, C, h, w]
        upsampled = torch.nn.functional.interpolate(
            logits, size=image.size[::-1], mode="bilinear", align_corners=False
        )
        return upsampled.argmax(dim=1)[0].detach().cpu().numpy().astype("int32")

    def remove_background(
        self, image: Image.Image, bg=(255, 255, 255), crop: bool = True, pad: int = 16,
    ) -> Image.Image:
        """
        Keep garment/accessory pixels, paint everything else `bg`, and optionally
        crop to the garment's bounding box (with padding). Returns RGB.
        """
        import numpy as np
        image = image.convert("RGB")
        labels = self.segment_mask(image)
        keep = np.isin(labels, list(KEEP_LABELS))
        if not keep.any():
            return image  # nothing recognized → return original untouched

        arr = np.array(image)
        out = np.full_like(arr, fill_value=np.array(bg, dtype=arr.dtype))
        out[keep] = arr[keep]
        result = Image.fromarray(out)

        if crop:
            ys, xs = np.where(keep)
            y0, y1 = max(0, ys.min() - pad), min(arr.shape[0], ys.max() + pad)
            x0, x1 = max(0, xs.min() - pad), min(arr.shape[1], xs.max() + pad)
            result = result.crop((x0, y0, x1, y1))
        return result
