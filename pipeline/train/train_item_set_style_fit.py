"""Train item-set style compatibility models.

This is a binary, target-conditioned task:

- positive: clothing item regions from one outfit fit that outfit's style group
- cross-style negative: the same item set is asked to fit a different style group
- optional intrusion negative: one clothing item is swapped with an item from a
  different group, then the set is asked to fit the original style group

The model uses only clothing/accessory item-region embeddings. Face, hair,
hands, arms, legs, torso, and other body labels are excluded during the embedding
export step and are not used for training.
"""
from __future__ import annotations

import argparse
import json
import random
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import average_precision_score, balanced_accuracy_score, f1_score, roc_auc_score
from torch import nn
from torch.utils.data import DataLoader, Dataset

from pipeline.train.train_vibe_triplet_grouped import load_group_mapping


@dataclass
class OutfitRecord:
    outfit_index: int
    group_idx: int
    group: str
    item_indices: list[int]
    source_image_path: str


def load_item_split(path: Path, mapping: dict[str, str], min_items: int) -> dict:
    data = torch.load(path, map_location="cpu", weights_only=False)
    group_names = sorted(set(mapping.values()))
    group_to_idx = {group: idx for idx, group in enumerate(group_names)}

    outfits: list[OutfitRecord] = []
    for outfit in data["outfits"]:
        vibe = outfit["vibe"]
        group = mapping.get(vibe)
        if group is None:
            continue
        item_indices = list(outfit.get("item_indices", []))
        if len(item_indices) < min_items:
            continue
        outfits.append(
            OutfitRecord(
                outfit_index=int(outfit["outfit_index"]),
                group_idx=group_to_idx[group],
                group=group,
                item_indices=item_indices,
                source_image_path=str(outfit.get("source_image_path", "")),
            )
        )

    by_group: dict[int, list[int]] = {idx: [] for idx in group_to_idx.values()}
    group_item_indices: dict[int, list[int]] = {idx: [] for idx in group_to_idx.values()}
    for local_idx, outfit in enumerate(outfits):
        by_group[outfit.group_idx].append(local_idx)
        group_item_indices[outfit.group_idx].extend(outfit.item_indices)

    return {
        "item_embeddings": data["item_embeddings"].float(),
        "item_rows": data["item_rows"],
        "outfits": outfits,
        "by_group": by_group,
        "group_item_indices": group_item_indices,
        "group_to_idx": group_to_idx,
        "idx_to_group": {idx: group for group, idx in group_to_idx.items()},
        "embedding_dim": int(data["embedding_dim"]),
    }


def mean_pool(item_embeddings: torch.Tensor, item_indices: list[int]) -> torch.Tensor:
    embs = item_embeddings[item_indices]
    pooled = embs.mean(dim=0)
    return pooled / pooled.norm().clamp_min(1e-8)


class ItemSetFitDataset(Dataset):
    def __init__(
        self,
        split: dict,
        negatives_per_positive: int,
        intrusion_negatives: bool,
        intrusion_per_positive: int,
        seed: int,
    ) -> None:
        self.split = split
        self.negatives_per_positive = negatives_per_positive
        self.intrusion_negatives = intrusion_negatives
        self.intrusion_per_positive = intrusion_per_positive
        self.rng = random.Random(seed)
        self.group_ids = sorted(split["idx_to_group"].keys())
        self.samples = self._build_samples()

    def _different_group(self, group_idx: int) -> int:
        candidates = [idx for idx in self.group_ids if idx != group_idx and self.split["by_group"].get(idx)]
        return self.rng.choice(candidates)

    def _build_samples(self) -> list[dict]:
        samples = []
        for outfit_idx, outfit in enumerate(self.split["outfits"]):
            samples.append({"kind": "positive", "outfit_idx": outfit_idx, "target_group": outfit.group_idx, "label": 1.0})
            for _ in range(self.negatives_per_positive):
                samples.append(
                    {
                        "kind": "cross_style_negative",
                        "outfit_idx": outfit_idx,
                        "target_group": self._different_group(outfit.group_idx),
                        "label": 0.0,
                    }
                )
            if self.intrusion_negatives:
                for _ in range(self.intrusion_per_positive):
                    donor_group = self._different_group(outfit.group_idx)
                    donor_items = self.split["group_item_indices"].get(donor_group, [])
                    if donor_items and len(outfit.item_indices) >= 2:
                        samples.append(
                            {
                                "kind": "intrusion_negative",
                                "outfit_idx": outfit_idx,
                                "target_group": outfit.group_idx,
                                "donor_item": self.rng.choice(donor_items),
                                "replace_pos": self.rng.randrange(len(outfit.item_indices)),
                                "label": 0.0,
                            }
                        )
        self.rng.shuffle(samples)
        return samples

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, index: int):
        sample = self.samples[index]
        outfit = self.split["outfits"][sample["outfit_idx"]]
        item_indices = list(outfit.item_indices)
        if sample["kind"] == "intrusion_negative":
            item_indices[int(sample["replace_pos"])] = int(sample["donor_item"])
        pooled = mean_pool(self.split["item_embeddings"], item_indices)
        return pooled, torch.tensor(sample["target_group"], dtype=torch.long), torch.tensor(sample["label"], dtype=torch.float32), sample["kind"]


class ItemSetStyleFitModel(nn.Module):
    def __init__(self, input_dim: int, num_groups: int, group_dim: int, hidden_dim: int, dropout: float) -> None:
        super().__init__()
        self.group_embedding = nn.Embedding(num_groups, group_dim)
        self.net = nn.Sequential(
            nn.LayerNorm(input_dim + group_dim),
            nn.Linear(input_dim + group_dim, hidden_dim),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim // 2, 1),
        )

    def forward(self, item_set_embedding: torch.Tensor, target_group: torch.Tensor) -> torch.Tensor:
        group_emb = self.group_embedding(target_group)
        return self.net(torch.cat([item_set_embedding, group_emb], dim=1)).squeeze(1)


@torch.inference_mode()
def evaluate(model: nn.Module, dataset: ItemSetFitDataset, device: str, batch_size: int) -> dict:
    model.eval()
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=False, num_workers=0)
    labels = []
    probs = []
    kinds = []
    for emb, target, label, kind in loader:
        logits = model(emb.to(device), target.to(device))
        prob = torch.sigmoid(logits).cpu().numpy()
        probs.extend(prob.tolist())
        labels.extend(label.numpy().tolist())
        kinds.extend(kind)

    y_true = np.array(labels, dtype=np.float32)
    y_score = np.array(probs, dtype=np.float32)
    y_pred = (y_score >= 0.5).astype(np.float32)
    metrics = {
        "roc_auc": round(float(roc_auc_score(y_true, y_score)), 4) if len(set(labels)) > 1 else 0.0,
        "average_precision": round(float(average_precision_score(y_true, y_score)), 4) if len(set(labels)) > 1 else 0.0,
        "f1_at_0_5": round(float(f1_score(y_true, y_pred)), 4),
        "balanced_accuracy_at_0_5": round(float(balanced_accuracy_score(y_true, y_pred)), 4),
        "samples": len(labels),
    }
    by_kind = {}
    for kind_name in sorted(set(kinds)):
        idx = np.array([kind == kind_name for kind in kinds])
        if idx.any():
            by_kind[kind_name] = {
                "count": int(idx.sum()),
                "mean_score": round(float(y_score[idx].mean()), 4),
                "accuracy_at_0_5": round(float((y_pred[idx] == y_true[idx]).mean()), 4),
            }
    metrics["by_kind"] = by_kind
    return metrics


def train(args: argparse.Namespace) -> dict:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    mapping = load_group_mapping(args.groups_yaml)
    train_split = load_item_split(args.embedding_dir / "train.pt", mapping, args.min_items)
    val_split = load_item_split(args.embedding_dir / "val.pt", mapping, args.min_items)
    test_split = load_item_split(args.embedding_dir / "test.pt", mapping, args.min_items)

    train_ds = ItemSetFitDataset(
        train_split,
        negatives_per_positive=args.negatives_per_positive,
        intrusion_negatives=args.intrusion_negatives,
        intrusion_per_positive=args.intrusion_per_positive,
        seed=args.seed,
    )
    val_ds = ItemSetFitDataset(
        val_split,
        negatives_per_positive=args.negatives_per_positive,
        intrusion_negatives=args.intrusion_negatives,
        intrusion_per_positive=args.intrusion_per_positive,
        seed=args.seed + 1,
    )
    test_ds = ItemSetFitDataset(
        test_split,
        negatives_per_positive=args.negatives_per_positive,
        intrusion_negatives=args.intrusion_negatives,
        intrusion_per_positive=args.intrusion_per_positive,
        seed=args.seed + 2,
    )

    print(f"Device: {device}")
    print(f"Groups: {len(train_split['group_to_idx'])}")
    print(f"Train outfits={len(train_split['outfits'])} samples={len(train_ds)}")
    print(f"Val outfits={len(val_split['outfits'])} samples={len(val_ds)}")
    print(f"Test outfits={len(test_split['outfits'])} samples={len(test_ds)}")
    print(f"Intrusion negatives: {args.intrusion_negatives}")

    model = ItemSetStyleFitModel(
        input_dim=train_split["embedding_dim"],
        num_groups=len(train_split["group_to_idx"]),
        group_dim=args.group_dim,
        hidden_dim=args.hidden_dim,
        dropout=args.dropout,
    ).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    criterion = nn.BCEWithLogitsLoss()
    loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True, num_workers=0)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    best_val_auc = -1.0
    patience_left = args.patience
    history = []
    for epoch in range(1, args.epochs + 1):
        model.train()
        total_loss = 0.0
        total = 0
        for emb, target, label, _kind in loader:
            emb = emb.to(device)
            target = target.to(device)
            label = label.to(device)
            loss = criterion(model(emb, target), label)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            total_loss += float(loss.item()) * len(label)
            total += len(label)

        train_loss = total_loss / max(total, 1)
        val_metrics = evaluate(model, val_ds, device, args.batch_size)
        entry = {"epoch": epoch, "train_loss": round(train_loss, 6), "val": val_metrics}
        history.append(entry)
        print(
            f"Epoch {epoch:03d} loss={train_loss:.4f} "
            f"val_auc={val_metrics['roc_auc']:.4f} val_ap={val_metrics['average_precision']:.4f} "
            f"val_bal_acc={val_metrics['balanced_accuracy_at_0_5']:.4f}"
        )

        if val_metrics["roc_auc"] > best_val_auc:
            best_val_auc = val_metrics["roc_auc"]
            patience_left = args.patience
            torch.save(
                {
                    "model_state_dict": model.state_dict(),
                    "config": {
                        "input_dim": train_split["embedding_dim"],
                        "num_groups": len(train_split["group_to_idx"]),
                        "group_dim": args.group_dim,
                        "hidden_dim": args.hidden_dim,
                        "dropout": args.dropout,
                        "intrusion_negatives": args.intrusion_negatives,
                        "negatives_per_positive": args.negatives_per_positive,
                        "intrusion_per_positive": args.intrusion_per_positive,
                        "min_items": args.min_items,
                    },
                    "group_to_idx": train_split["group_to_idx"],
                    "idx_to_group": train_split["idx_to_group"],
                    "epoch": epoch,
                    "val_metrics": val_metrics,
                },
                args.output_dir / "best_model.pt",
            )
        else:
            patience_left -= 1
            if patience_left <= 0:
                print(f"Early stopping at epoch {epoch}")
                break

    best = torch.load(args.output_dir / "best_model.pt", map_location=device, weights_only=False)
    model.load_state_dict(best["model_state_dict"])
    val_metrics = evaluate(model, val_ds, device, args.batch_size)
    test_metrics = evaluate(model, test_ds, device, args.batch_size)
    report = {
        "best_epoch": best["epoch"],
        "mode": "with_intrusion_negatives" if args.intrusion_negatives else "cross_style_negatives_only",
        "val": val_metrics,
        "test": test_metrics,
        "history": history,
        "groups": train_split["idx_to_group"],
    }
    (args.output_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"mode": report["mode"], "best_epoch": report["best_epoch"], "test": test_metrics}, indent=2))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Train item-set style fit classifier.")
    parser.add_argument("--embedding-dir", type=Path, default=Path("data/embeddings/fashionsiglip_item_regions_v1"))
    parser.add_argument("--groups-yaml", type=Path, default=Path("pipeline/taxonomy/vibe_groups_v2.yaml"))
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--patience", type=int, default=8)
    parser.add_argument("--batch-size", type=int, default=1024)
    parser.add_argument("--hidden-dim", type=int, default=512)
    parser.add_argument("--group-dim", type=int, default=96)
    parser.add_argument("--dropout", type=float, default=0.2)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--min-items", type=int, default=2)
    parser.add_argument("--negatives-per-positive", type=int, default=1)
    parser.add_argument("--intrusion-negatives", action="store_true")
    parser.add_argument("--intrusion-per-positive", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    torch.manual_seed(args.seed)
    random.seed(args.seed)
    np.random.seed(args.seed)
    train(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
