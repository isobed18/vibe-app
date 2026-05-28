from __future__ import annotations

import torch
from torch import nn


class VibeCompatibilityHead(nn.Module):
    """Small trainable head on top of frozen fashion image/text embeddings."""

    def __init__(self, embedding_dim: int = 512, hidden_dim: int = 256, dropout: float = 0.15):
        super().__init__()
        input_dim = embedding_dim * 4
        self.net = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim // 2, 3),
        )

    def forward(self, image_embedding: torch.Tensor, vibe_embedding: torch.Tensor) -> torch.Tensor:
        features = torch.cat(
            [
                image_embedding,
                vibe_embedding,
                torch.abs(image_embedding - vibe_embedding),
                image_embedding * vibe_embedding,
            ],
            dim=-1,
        )
        return self.net(features)

