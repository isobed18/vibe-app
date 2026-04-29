"""
Vibe Trainer
============
Pipeline-compatible training runner for the outfit compatibility model.

Supports:
- YAML experiment configuration
- Mixed datasets (Polyvore + brand scrape data)
- Checkpoint management
- Metrics logging (JSON + markdown)
- Model registry integration

Usage (from orchestrator or standalone):
    from pipeline.trainer.trainer import VibeTrainer
    trainer = VibeTrainer(experiment_config)
    metrics = trainer.train()
"""

import json
import logging
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Optional

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader

logger = logging.getLogger("pipeline.trainer")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


class VibeTrainer:
    """Unified trainer for TypeAwareNet and future model architectures."""

    def __init__(self, experiment_config: dict):
        self.config = experiment_config
        self.run_id = f"vibe_{time.strftime('%Y%m%d_%H%M')}_{uuid.uuid4().hex[:6]}"
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

        # Training params
        train_cfg = self.config.get("training", {})
        self.batch_size = train_cfg.get("batch_size", 128)
        self.lr = train_cfg.get("learning_rate", 5e-5)
        self.epochs = train_cfg.get("epochs", 15)
        self.margin = train_cfg.get("margin", 0.2)
        self.lambda_l1 = train_cfg.get("lambda_l1", 5e-4)

        # Model config
        model_cfg = self.config.get("base_model", {})
        self.model_path = model_cfg.get("path")
        self.architecture = model_cfg.get("architecture", "TypeAwareNet")
        self.embedding_dim = model_cfg.get("embedding_dim", 64)
        self.num_categories = model_cfg.get("num_categories", 11)

        # Output
        output_cfg = self.config.get("output", {})
        self.checkpoint_dir = PROJECT_ROOT / output_cfg.get("checkpoint_dir", "models")
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)

        logger.info(f"Trainer initialized: {self.run_id}")
        logger.info(f"  Device: {self.device}")
        logger.info(f"  Architecture: {self.architecture}")
        logger.info(f"  Epochs: {self.epochs}, BS: {self.batch_size}, LR: {self.lr}")

    def _build_model(self) -> nn.Module:
        """Build or load the model."""
        if self.architecture == "TypeAwareNet":
            from recommender.model import TypeAwareNet

            model = TypeAwareNet(
                embedding_dim=self.embedding_dim,
                num_categories=self.num_categories,
                pretrained=True,
            )

            # Load pretrained weights if available
            if self.model_path:
                full_path = PROJECT_ROOT / self.model_path
                if full_path.exists():
                    logger.info(f"Loading base model from {full_path}")
                    checkpoint = torch.load(str(full_path), map_location=self.device)
                    state_dict = checkpoint.get("model_state_dict", checkpoint)
                    model.load_state_dict(state_dict, strict=False)
                else:
                    logger.warning(f"Base model not found at {full_path}, training from scratch")

        else:
            raise ValueError(f"Unknown architecture: {self.architecture}")

        return model.to(self.device)

    def _build_datasets(self):
        """Build training and validation datasets."""
        from pipeline.trainer.dataset import MixedOutfitDataset

        data_cfg = self.config.get("data", {})
        polyvore_split = data_cfg.get("polyvore_split", "nondisjoint")
        brand_data_paths = data_cfg.get("brand_data_paths", [])
        mixing_ratio = data_cfg.get("mixing_ratio", "80/20")

        train_dataset = MixedOutfitDataset(
            polyvore_split=polyvore_split,
            brand_data_paths=brand_data_paths,
            mixing_ratio=mixing_ratio,
            split="train",
        )

        val_dataset = MixedOutfitDataset(
            polyvore_split=polyvore_split,
            brand_data_paths=brand_data_paths,
            mixing_ratio=mixing_ratio,
            split="valid",
        )

        return train_dataset, val_dataset

    def _compute_loss(self, model_output, margin: float, lambda_l1: float) -> torch.Tensor:
        """Compute triplet loss with mask sparsity regularization."""
        proj_anchor_p, proj_pos, proj_anchor_n, proj_neg, emb_a, emb_p, emb_n = model_output

        # Triplet loss: d(anchor, positive) - d(anchor, negative) + margin
        dist_pos = F.pairwise_distance(proj_anchor_p, proj_pos, p=2)
        dist_neg = F.pairwise_distance(proj_anchor_n, proj_neg, p=2)

        triplet_loss = torch.clamp(dist_pos - dist_neg + margin, min=0.0).mean()

        return triplet_loss

    def train(self) -> dict:
        """Run the full training loop. Returns metrics dict."""
        logger.info(f"Starting training: {self.run_id}")

        model = self._build_model()

        try:
            train_dataset, val_dataset = self._build_datasets()
        except Exception as e:
            logger.error(f"Failed to build datasets: {e}")
            return {"status": "failed", "error": str(e)}

        train_loader = DataLoader(
            train_dataset,
            batch_size=self.batch_size,
            shuffle=True,
            num_workers=0,  # Safe default for Windows
            pin_memory=torch.cuda.is_available(),
        )

        val_loader = DataLoader(
            val_dataset,
            batch_size=self.batch_size,
            shuffle=False,
            num_workers=0,
        )

        optimizer = torch.optim.Adam(model.parameters(), lr=self.lr)

        # Training loop
        best_val_loss = float("inf")
        history = {"train_loss": [], "val_loss": []}

        for epoch in range(1, self.epochs + 1):
            # ── Train ──
            model.train()
            epoch_loss = 0.0
            num_batches = 0

            for batch in train_loader:
                anchor_img, pos_img, neg_img = batch["anchor"], batch["positive"], batch["negative"]
                anchor_type, pos_type, neg_type = batch["anchor_type"], batch["pos_type"], batch["neg_type"]

                anchor_img = anchor_img.to(self.device)
                pos_img = pos_img.to(self.device)
                neg_img = neg_img.to(self.device)
                anchor_type = anchor_type.to(self.device)
                pos_type = pos_type.to(self.device)
                neg_type = neg_type.to(self.device)

                optimizer.zero_grad()
                output = model(anchor_img, pos_img, neg_img, anchor_type, pos_type, neg_type)
                loss = self._compute_loss(output, self.margin, self.lambda_l1)
                loss.backward()
                optimizer.step()

                epoch_loss += loss.item()
                num_batches += 1

            avg_train_loss = epoch_loss / max(num_batches, 1)
            history["train_loss"].append(avg_train_loss)

            # ── Validate ──
            model.eval()
            val_loss = 0.0
            val_batches = 0

            with torch.no_grad():
                for batch in val_loader:
                    anchor_img = batch["anchor"].to(self.device)
                    pos_img = batch["positive"].to(self.device)
                    neg_img = batch["negative"].to(self.device)
                    anchor_type = batch["anchor_type"].to(self.device)
                    pos_type = batch["pos_type"].to(self.device)
                    neg_type = batch["neg_type"].to(self.device)

                    output = model(anchor_img, pos_img, neg_img, anchor_type, pos_type, neg_type)
                    loss = self._compute_loss(output, self.margin, self.lambda_l1)
                    val_loss += loss.item()
                    val_batches += 1

            avg_val_loss = val_loss / max(val_batches, 1)
            history["val_loss"].append(avg_val_loss)

            logger.info(
                f"  Epoch {epoch}/{self.epochs} — "
                f"Train Loss: {avg_train_loss:.4f}, Val Loss: {avg_val_loss:.4f}"
            )

            # Checkpoint best
            if avg_val_loss < best_val_loss:
                best_val_loss = avg_val_loss
                best_path = self.checkpoint_dir / f"{self.run_id}_best.pth"
                torch.save({
                    "model_state_dict": model.state_dict(),
                    "epoch": epoch,
                    "val_loss": avg_val_loss,
                    "config": self.config,
                    "run_id": self.run_id,
                }, str(best_path))
                logger.info(f"  → Best model saved: {best_path.name}")

        # Final checkpoint
        final_path = self.checkpoint_dir / f"{self.run_id}_final.pth"
        torch.save({
            "model_state_dict": model.state_dict(),
            "epoch": self.epochs,
            "config": self.config,
            "run_id": self.run_id,
        }, str(final_path))

        metrics = {
            "status": "completed",
            "run_id": self.run_id,
            "epochs_trained": self.epochs,
            "best_val_loss": best_val_loss,
            "final_train_loss": history["train_loss"][-1] if history["train_loss"] else None,
            "model_path": str(final_path.relative_to(PROJECT_ROOT)),
            "best_model_path": str((self.checkpoint_dir / f"{self.run_id}_best.pth").relative_to(PROJECT_ROOT)),
            "history": history,
        }

        logger.info(f"Training complete. Best val loss: {best_val_loss:.4f}")
        return metrics
