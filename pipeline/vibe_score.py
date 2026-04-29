import os
import numpy as np
from pipeline.embedder import FashionEmbedder

# Global/Singleton Embedder to avoid reloading the huge model on each request
_SCORING_EMBEDDER = None

def get_embedder() -> FashionEmbedder:
    """Lazy load the FashionCLIP embedder singleton."""
    global _SCORING_EMBEDDER
    if _SCORING_EMBEDDER is None:
        _SCORING_EMBEDDER = FashionEmbedder()
    return _SCORING_EMBEDDER

def calculate_cosine_similarity(emb1: np.ndarray, emb2: np.ndarray) -> float:
    """Calculate cosine similarity of two L2 normalized vectors."""
    # Since they are L2 normalized in FashionEmbedder, dot product is cosine similarity
    return float(np.dot(emb1.flatten(), emb2.flatten()))

def evaluate_vibe(img_path_1: str, img_path_2: str) -> int:
    """
    AI Handoff Protocol (Task A3.2):
    Evaluate the 'Vibe Score' between two fashion items.
    
    Rules for Vibe:
    - High similarity (>0.90): Exact matches or identical items. Penalty applied (too matchy).
    - Moderate similarity (0.60 - 0.85): Well coordinated, harmonious styles. High Vibe Score.
    - Low similarity (<0.40): Clashing or totally unrelated items. Low Vibe Score.
    
    Returns:
    - An integer from 0 to 100.
    """
    embedder = get_embedder()
    
    # 1. Generate embeddings
    emb1 = embedder.get_image_embedding(img_path_1)
    emb2 = embedder.get_image_embedding(img_path_2)
    
    if emb1 is None or emb2 is None:
        print(f"Failed to generate embedding for one of the images.")
        return 0
        
    # 2. Calculate cosine similarity
    sim = calculate_cosine_similarity(emb1, emb2)
    
    # 3. Apply Vibe Score Rules
    # Base mapping: similarity [-1, 1] to base score [0, 100]. But similarity is usually > 0 for images.
    base_score = int(sim * 100)
    
    if sim >= 0.90:
        # Penalize for being basically identical (too matchy / boring)
        vibe_score = 60 - int((sim - 0.90) * 100) # Drops down to 50ish
    elif 0.60 <= sim < 0.90:
        # Boost for cohesive "vibe" without being identical
        # Max score around 0.75
        dist_from_optimal = abs(sim - 0.75)
        vibe_score = 100 - int(dist_from_optimal * 100)
    elif 0.40 <= sim < 0.60:
        # Decent contrast, risky but could be street-style
        vibe_score = 70 + int((sim - 0.40) * 100)
    else:
        # sim < 0.40 implies low compatibility, clashing
        # But some bold fits might be cool, let's keep it relatively low
        vibe_score = max(0, int(sim * 100) + 20)
        
    return min(100, max(0, vibe_score))

if __name__ == "__main__":
    pass
