#!/usr/bin/env python3
"""Quick smoke test: load OT checkpoint and run CP inference."""
import sys, time
sys.path.insert(0, "outfit-transformer")
from src.models.load import load_model
from src.data.datatypes import FashionItem, FashionCompatibilityQuery
from PIL import Image
import torch

t0 = time.perf_counter()
model = load_model(model_type="clip", checkpoint="outfit-transformer/compatibillity_clip_best.pth")
model.eval()
print(f"Model loaded in {time.perf_counter()-t0:.1f}s on {next(model.parameters()).device}")

items = []
for (r, g, b), cat in [((128, 0, 0), "tops"), ((0, 0, 128), "bottoms"), ((64, 64, 64), "shoes")]:
    img = Image.new("RGB", (224, 224), (r, g, b))
    items.append(FashionItem(image=img, category=cat, description="test item"))

query = FashionCompatibilityQuery(outfit=items)
with torch.inference_mode():
    score = model.predict_score([query])
    print(f"CP score shape: {score.shape}, value: {score.item():.4f}")
print("SUCCESS: Outfit Transformer inference works!")
