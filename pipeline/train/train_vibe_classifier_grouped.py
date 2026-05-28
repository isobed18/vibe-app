"""Train a supervised grouped vibe classifier on frozen image embeddings.

This treats group names as ordinary class labels. It does not use triplet loss,
k-NN, vibe text, VLM descriptions, or semantic prompt embeddings.

Usage:
    python -m pipeline.train.train_vibe_classifier_grouped \
        --embedding-dir data/embeddings/fashionsiglip_v1 \
        --groups-yaml pipeline/taxonomy/vibe_groups_v2.yaml \
        --output-dir models/vibe_classifier_grouped_fashionsiglip_v1
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
from torch import nn
from torch.utils.data import DataLoader, Dataset

from pipeline.train.train_vibe_triplet_grouped import load_group_mapping, remap_dataset


class GroupedEmbeddingDataset(Dataset):
    def __init__(self, data: dict):
        self.embeddings = data["embeddings"].float()
        self.labels = data["vibe_indices"].long()
        self.vibe_to_idx = data["vibe_to_idx"]
        self.idx_to_vibe = data["idx_to_vibe"]
        self.num_classes = data["num_vibes"]

    def __len__(self) -> int:
        return len(self.embeddings)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor]:
        return self.embeddings[index], self.labels[index]


class VibeClassifier(nn.Module):
    def __init__(self, input_dim: int, num_classes: int, hidden_dim: int, dropout: float, kind: str):
        super().__init__()
        if kind == "linear":
            self.net = nn.Linear(input_dim, num_classes)
        elif kind == "mlp":
            self.net = nn.Sequential(
                nn.LayerNorm(input_dim),
                nn.Linear(input_dim, hidden_dim),
                nn.GELU(),
                nn.Dropout(dropout),
                nn.Linear(hidden_dim, num_classes),
            )
        else:
            raise ValueError(f"Unknown classifier kind: {kind}")

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


def class_weights(labels: torch.Tensor, num_classes: int) -> torch.Tensor:
    counts = torch.bincount(labels, minlength=num_classes).float().clamp_min(1.0)
    weights = counts.sum() / (num_classes * counts)
    return weights / weights.mean()


@torch.inference_mode()
def evaluate(model: nn.Module, dataset: GroupedEmbeddingDataset, device: str, top_k: int) -> dict:
    model.eval()
    loader = DataLoader(dataset, batch_size=1024, shuffle=False)
    correct_1 = 0
    correct_k = 0
    total = 0
    num_classes = dataset.num_classes
    confusion = torch.zeros((num_classes, num_classes), dtype=torch.long)

    for emb, labels in loader:
        logits = model(emb.to(device)).cpu()
        preds = logits.argmax(dim=1)
        k = min(top_k, num_classes)
        topk = logits.topk(k, dim=1).indices

        correct_1 += int((preds == labels).sum().item())
        correct_k += int((topk == labels[:, None]).any(dim=1).sum().item())
        total += len(labels)
        for truth, pred in zip(labels.tolist(), preds.tolist(), strict=False):
            confusion[truth, pred] += 1

    per_group = {}
    recalls = []
    for idx in range(num_classes):
        name = dataset.idx_to_vibe[idx]
        group_total = int(confusion[idx].sum().item())
        group_correct = int(confusion[idx, idx].item())
        recall = group_correct / group_total if group_total else 0.0
        recalls.append(recall)
        per_group[name] = {
            "correct": group_correct,
            "total": group_total,
            "recall": round(recall, 4),
        }

    return {
        "top1_accuracy": round(correct_1 / total, 4) if total else 0.0,
        f"top{top_k}_accuracy": round(correct_k / total, 4) if total else 0.0,
        "macro_recall": round(sum(recalls) / len(recalls), 4) if recalls else 0.0,
        "total_samples": total,
        "per_group": per_group,
        "confusion_matrix": confusion.tolist(),
    }


def train(
    embedding_dir: Path,
    groups_yaml: Path,
    output_dir: Path,
    kind: str,
    hidden_dim: int,
    dropout: float,
    lr: float,
    weight_decay: float,
    epochs: int,
    patience: int,
    batch_size: int,
    top_k: int,
    use_class_weights: bool,
) -> dict:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Device: {device}")

    mapping = load_group_mapping(groups_yaml)
    train_data = remap_dataset(embedding_dir / "train.pt", mapping)
    val_data = remap_dataset(embedding_dir / "val.pt", mapping)
    test_data = remap_dataset(embedding_dir / "test.pt", mapping)

    train_ds = GroupedEmbeddingDataset(train_data)
    val_ds = GroupedEmbeddingDataset(val_data)
    test_ds = GroupedEmbeddingDataset(test_data)

    input_dim = train_data["embedding_dim"]
    print(f"Input dim: {input_dim}, Groups: {train_ds.num_classes}, Train: {len(train_ds)}, Val: {len(val_ds)}, Test: {len(test_ds)}")
    print(f"Groups: {sorted(train_ds.vibe_to_idx.keys())}")
    print(f"Dropped unmapped samples: train={train_data['dropped_samples']}, val={val_data['dropped_samples']}, test={test_data['dropped_samples']}")

    model = VibeClassifier(input_dim, train_ds.num_classes, hidden_dim, dropout, kind).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
    weights = class_weights(train_ds.labels, train_ds.num_classes).to(device) if use_class_weights else None
    criterion = nn.CrossEntropyLoss(weight=weights)

    loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=0)
    output_dir.mkdir(parents=True, exist_ok=True)

    best_val_loss = float("inf")
    best_epoch = 0
    epochs_without_improvement = 0
    history = []

    for epoch in range(1, epochs + 1):
        model.train()
        train_loss = 0.0
        train_correct = 0
        train_total = 0

        for emb, labels in loader:
            emb = emb.to(device)
            labels = labels.to(device)
            logits = model(emb)
            loss = criterion(logits, labels)

            optimizer.zero_grad()
            loss.backward()
            optimizer.step()

            train_loss += float(loss.item()) * len(labels)
            train_correct += int((logits.argmax(dim=1) == labels).sum().item())
            train_total += len(labels)

        scheduler.step()

        model.eval()
        val_loss = 0.0
        val_total = 0
        with torch.inference_mode():
            for emb, labels in val_loader:
                emb = emb.to(device)
                labels = labels.to(device)
                loss = criterion(model(emb), labels)
                val_loss += float(loss.item()) * len(labels)
                val_total += len(labels)

        train_loss /= max(train_total, 1)
        val_loss /= max(val_total, 1)
        train_acc = train_correct / max(train_total, 1)
        entry = {
            "epoch": epoch,
            "train_loss": round(train_loss, 6),
            "train_accuracy": round(train_acc, 4),
            "val_loss": round(val_loss, 6),
            "lr": round(scheduler.get_last_lr()[0], 8),
        }

        val_metrics = evaluate(model, val_ds, device, top_k)
        entry.update({
            "val_top1": val_metrics["top1_accuracy"],
            f"val_top{top_k}": val_metrics[f"top{top_k}_accuracy"],
            "val_macro_recall": val_metrics["macro_recall"],
        })
        history.append(entry)
        print(
            f"  Epoch {epoch:3d} | train_loss={train_loss:.4f} | train_acc={train_acc:.4f} "
            f"| val_loss={val_loss:.4f} | val_top1={val_metrics['top1_accuracy']:.4f} "
            f"| val_top{top_k}={val_metrics[f'top{top_k}_accuracy']:.4f} | val_macro={val_metrics['macro_recall']:.4f}"
        )

        if val_loss < best_val_loss:
            best_val_loss = val_loss
            best_epoch = epoch
            epochs_without_improvement = 0
            torch.save(
                {
                    "model_state_dict": model.state_dict(),
                    "epoch": epoch,
                    "val_loss": val_loss,
                    "config": {
                        "kind": kind,
                        "input_dim": input_dim,
                        "hidden_dim": hidden_dim,
                        "dropout": dropout,
                        "num_classes": train_ds.num_classes,
                        "class_weights": use_class_weights,
                    },
                    "group_mapping": mapping,
                    "vibe_to_idx": train_ds.vibe_to_idx,
                },
                output_dir / "best_model.pt",
            )
        else:
            epochs_without_improvement += 1
            if epochs_without_improvement >= patience:
                print(f"  Early stopping at epoch {epoch} (patience={patience})")
                break

    best = torch.load(output_dir / "best_model.pt", weights_only=False)
    model.load_state_dict(best["model_state_dict"])
    val_metrics = evaluate(model, val_ds, device, top_k)
    test_metrics = evaluate(model, test_ds, device, top_k)

    print(f"\n{'=' * 60}")
    print(f"  FINAL TEST (best epoch {best_epoch}, {train_ds.num_classes} groups)")
    print(f"  Test Top-1: {test_metrics['top1_accuracy']:.4f}")
    print(f"  Test Top-{top_k}: {test_metrics[f'top{top_k}_accuracy']:.4f}")
    print(f"  Test Macro Recall: {test_metrics['macro_recall']:.4f}")
    print(f"  Val  Top-1: {val_metrics['top1_accuracy']:.4f}")
    print(f"{'=' * 60}")

    worst = sorted(test_metrics["per_group"].items(), key=lambda x: x[1]["recall"])[:10]
    best_groups = sorted(test_metrics["per_group"].items(), key=lambda x: x[1]["recall"], reverse=True)[:10]
    print("\n  Worst 10 groups (test recall):")
    for name, info in worst:
        print(f"    {name:30s} {info['recall']:.2%}  ({info['correct']}/{info['total']})")
    print("\n  Best 10 groups (test recall):")
    for name, info in best_groups:
        print(f"    {name:30s} {info['recall']:.2%}  ({info['correct']}/{info['total']})")

    report = {
        "best_epoch": best_epoch,
        "best_val_loss": best_val_loss,
        "num_groups": train_ds.num_classes,
        "loss": "cross_entropy",
        "classifier": kind,
        "test": test_metrics,
        "val": val_metrics,
        "history": history,
        "config": best["config"],
        "groups_yaml": str(groups_yaml),
        "dropped_samples": {
            "train": train_data["dropped_samples"],
            "val": val_data["dropped_samples"],
            "test": test_data["dropped_samples"],
        },
        "dropped_vibes": {
            "train": train_data["dropped_vibes"],
            "val": val_data["dropped_vibes"],
            "test": test_data["dropped_vibes"],
        },
    }
    (output_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nReport saved to {output_dir / 'report.json'}")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Train grouped vibe classifier with cross entropy.")
    parser.add_argument("--embedding-dir", type=Path, default=Path("data/embeddings/fashionsiglip_v1"))
    parser.add_argument("--groups-yaml", type=Path, default=Path("pipeline/taxonomy/vibe_groups_v2.yaml"))
    parser.add_argument("--output-dir", type=Path, default=Path("models/vibe_classifier_grouped_v1"))
    parser.add_argument("--classifier", choices=["linear", "mlp"], default="mlp")
    parser.add_argument("--hidden-dim", type=int, default=512)
    parser.add_argument("--dropout", type=float, default=0.2)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--epochs", type=int, default=80)
    parser.add_argument("--patience", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=512)
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--no-class-weights", action="store_true")
    args = parser.parse_args()

    train(
        embedding_dir=args.embedding_dir,
        groups_yaml=args.groups_yaml,
        output_dir=args.output_dir,
        kind=args.classifier,
        hidden_dim=args.hidden_dim,
        dropout=args.dropout,
        lr=args.lr,
        weight_decay=args.weight_decay,
        epochs=args.epochs,
        patience=args.patience,
        batch_size=args.batch_size,
        top_k=args.top_k,
        use_class_weights=not args.no_class_weights,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
