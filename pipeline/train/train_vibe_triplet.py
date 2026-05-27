"""Train a vibe classifier using online triplet mining on pre-extracted embeddings.

Pipeline:
  1. Load pre-extracted embeddings (.pt from extract_embeddings.py)
  2. Project through a small MLP head (frozen backbone, only head trains)
  3. Online batch-hard triplet mining — model finds its own hard negatives
  4. Evaluate with k-NN on val/test, per-vibe metrics, confusion matrix
  5. Early stopping on val loss

Usage:
    python -m pipeline.train.train_vibe_triplet
    python -m pipeline.train.train_vibe_triplet --embedding-dir data/embeddings/fashionsiglip_v1 --epochs 100 --patience 10
"""
from __future__ import annotations

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset, Sampler


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

class VibeProjectionHead(nn.Module):
    def __init__(self, input_dim: int, hidden_dim: int = 256, output_dim: int = 128, dropout: float = 0.1):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, output_dim),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return F.normalize(self.net(x), p=2, dim=-1)


# ---------------------------------------------------------------------------
# Dataset + Sampler
# ---------------------------------------------------------------------------

class EmbeddingDataset(Dataset):
    def __init__(self, pt_path: Path):
        data = torch.load(pt_path, weights_only=False)
        self.embeddings = data["embeddings"]
        self.vibe_indices = data["vibe_indices"]
        self.vibe_to_idx = data["vibe_to_idx"]
        self.idx_to_vibe = data.get("idx_to_vibe", {i: v for v, i in self.vibe_to_idx.items()})
        self.num_vibes = len(self.vibe_to_idx)

    def __len__(self) -> int:
        return len(self.embeddings)

    def __getitem__(self, index: int):
        return self.embeddings[index], self.vibe_indices[index]


class BalancedVibeSampler(Sampler):
    """Each batch contains P vibes x K samples per vibe (PK sampling).

    This guarantees every batch has positives and negatives for triplet mining.
    """

    def __init__(self, dataset: EmbeddingDataset, vibes_per_batch: int = 16, samples_per_vibe: int = 4, seed: int = 42):
        self.vibes_per_batch = vibes_per_batch
        self.samples_per_vibe = samples_per_vibe
        self.batch_size = vibes_per_batch * samples_per_vibe

        self.vibe_to_indices: dict[int, list[int]] = defaultdict(list)
        for idx, vibe_idx in enumerate(dataset.vibe_indices.tolist()):
            self.vibe_to_indices[vibe_idx].append(idx)

        self.eligible_vibes = [v for v, indices in self.vibe_to_indices.items() if len(indices) >= samples_per_vibe]
        self.generator = torch.Generator()
        self.generator.manual_seed(seed)
        self._epoch = 0

    def set_epoch(self, epoch: int):
        self._epoch = epoch
        self.generator.manual_seed(42 + epoch)

    def __iter__(self):
        g = self.generator
        vibes = self.eligible_vibes.copy()

        num_batches = len(vibes) // self.vibes_per_batch
        if num_batches == 0:
            num_batches = 1

        perm = torch.randperm(len(vibes), generator=g).tolist()
        vibes_shuffled = [vibes[i] for i in perm]

        for b in range(num_batches):
            batch_vibes = vibes_shuffled[b * self.vibes_per_batch: (b + 1) * self.vibes_per_batch]
            if len(batch_vibes) < 2:
                continue
            batch_indices = []
            for v in batch_vibes:
                pool = self.vibe_to_indices[v]
                selected = torch.randperm(len(pool), generator=g)[:self.samples_per_vibe].tolist()
                batch_indices.extend(pool[s] for s in selected)
            yield batch_indices

    def __len__(self) -> int:
        return max(1, len(self.eligible_vibes) // self.vibes_per_batch)


# ---------------------------------------------------------------------------
# Triplet Mining
# ---------------------------------------------------------------------------

def batch_hard_triplet_loss(projections: torch.Tensor, labels: torch.Tensor, margin: float = 0.3) -> torch.Tensor:
    """Online batch-hard triplet mining.

    For each anchor, finds:
      - hardest positive: same label, maximum distance
      - hardest negative: different label, minimum distance
    """
    dist_matrix = torch.cdist(projections, projections, p=2)

    labels_eq = labels.unsqueeze(0) == labels.unsqueeze(1)
    labels_neq = ~labels_eq

    eye = torch.eye(len(labels), device=projections.device, dtype=torch.bool)
    pos_mask = labels_eq & ~eye
    neg_mask = labels_neq

    hardest_pos_dist, _ = (dist_matrix * pos_mask.float() + (~pos_mask).float() * -1e9).max(dim=1)
    hardest_neg_dist, _ = (dist_matrix + (~neg_mask).float() * 1e9).min(dim=1)

    has_valid = pos_mask.any(dim=1) & neg_mask.any(dim=1)
    if not has_valid.any():
        return torch.tensor(0.0, device=projections.device, requires_grad=True)

    triplet_loss = F.relu(hardest_pos_dist[has_valid] - hardest_neg_dist[has_valid] + margin)
    return triplet_loss.mean()


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------

@torch.inference_mode()
def evaluate_knn(
    model: VibeProjectionHead,
    train_dataset: EmbeddingDataset,
    eval_dataset: EmbeddingDataset,
    device: str,
    k: int = 5,
    batch_size: int = 512,
) -> dict:
    model.eval()

    train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=False)
    train_projs = []
    train_labels = []
    for emb, lab in train_loader:
        train_projs.append(model(emb.to(device)).cpu())
        train_labels.append(lab)
    train_projs = torch.cat(train_projs, dim=0)
    train_labels = torch.cat(train_labels, dim=0)

    eval_loader = DataLoader(eval_dataset, batch_size=batch_size, shuffle=False)
    correct_1 = 0
    correct_k = 0
    total = 0
    per_vibe_correct: dict[int, int] = defaultdict(int)
    per_vibe_total: dict[int, int] = defaultdict(int)

    for emb, lab in eval_loader:
        proj = model(emb.to(device)).cpu()
        dists = torch.cdist(proj, train_projs, p=2)
        _, topk_indices = dists.topk(k, largest=False)
        topk_labels = train_labels[topk_indices]

        pred_1 = topk_labels[:, 0]
        pred_k, _ = topk_labels.mode(dim=1)

        correct_1 += (pred_1 == lab).sum().item()
        correct_k += (pred_k == lab).sum().item()
        total += len(lab)

        for i in range(len(lab)):
            v = lab[i].item()
            per_vibe_total[v] += 1
            if pred_k[i].item() == v:
                per_vibe_correct[v] += 1

    acc_1 = correct_1 / total if total > 0 else 0
    acc_k = correct_k / total if total > 0 else 0

    per_vibe_acc = {}
    for v in sorted(per_vibe_total.keys()):
        vname = eval_dataset.idx_to_vibe.get(v, str(v))
        per_vibe_acc[vname] = {
            "correct": per_vibe_correct.get(v, 0),
            "total": per_vibe_total[v],
            "accuracy": per_vibe_correct.get(v, 0) / per_vibe_total[v],
        }

    return {
        "top1_accuracy": round(acc_1, 4),
        f"top{k}_accuracy": round(acc_k, 4),
        "total_samples": total,
        "per_vibe": per_vibe_acc,
    }


@torch.inference_mode()
def compute_val_loss(
    model: VibeProjectionHead,
    dataset: EmbeddingDataset,
    device: str,
    margin: float,
    vibes_per_batch: int,
    samples_per_vibe: int,
) -> float:
    model.eval()
    sampler = BalancedVibeSampler(dataset, vibes_per_batch, samples_per_vibe)
    loader = DataLoader(dataset, batch_sampler=sampler, num_workers=0)
    total_loss = 0.0
    n_batches = 0
    for emb, lab in loader:
        proj = model(emb.to(device))
        loss = batch_hard_triplet_loss(proj, lab.to(device), margin)
        total_loss += loss.item()
        n_batches += 1
    return total_loss / max(n_batches, 1)


# ---------------------------------------------------------------------------
# Training loop
# ---------------------------------------------------------------------------

def train(
    embedding_dir: Path,
    output_dir: Path,
    hidden_dim: int,
    output_dim: int,
    dropout: float,
    margin: float,
    lr: float,
    weight_decay: float,
    epochs: int,
    patience: int,
    vibes_per_batch: int,
    samples_per_vibe: int,
    eval_k: int,
    eval_every: int,
) -> dict:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Device: {device}")

    train_ds = EmbeddingDataset(embedding_dir / "train.pt")
    val_ds = EmbeddingDataset(embedding_dir / "val.pt")
    test_ds = EmbeddingDataset(embedding_dir / "test.pt")

    input_dim = train_ds.embeddings.shape[1]
    print(f"Input dim: {input_dim}, Vibes: {train_ds.num_vibes}, Train: {len(train_ds)}, Val: {len(val_ds)}, Test: {len(test_ds)}")

    model = VibeProjectionHead(input_dim, hidden_dim, output_dim, dropout).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)

    sampler = BalancedVibeSampler(train_ds, vibes_per_batch, samples_per_vibe)
    train_loader = DataLoader(train_ds, batch_sampler=sampler, num_workers=0)

    best_val_loss = float("inf")
    epochs_without_improvement = 0
    history = []
    output_dir.mkdir(parents=True, exist_ok=True)

    for epoch in range(1, epochs + 1):
        model.train()
        sampler.set_epoch(epoch)
        epoch_loss = 0.0
        n_batches = 0

        for emb, lab in train_loader:
            emb, lab = emb.to(device), lab.to(device)
            proj = model(emb)
            loss = batch_hard_triplet_loss(proj, lab, margin)

            optimizer.zero_grad()
            loss.backward()
            optimizer.step()

            epoch_loss += loss.item()
            n_batches += 1

        scheduler.step()
        avg_train_loss = epoch_loss / max(n_batches, 1)

        val_loss = compute_val_loss(model, val_ds, device, margin, vibes_per_batch, samples_per_vibe)

        entry = {"epoch": epoch, "train_loss": round(avg_train_loss, 6), "val_loss": round(val_loss, 6), "lr": round(scheduler.get_last_lr()[0], 8)}

        if epoch % eval_every == 0 or epoch == 1:
            val_metrics = evaluate_knn(model, train_ds, val_ds, device, k=eval_k)
            entry["val_top1"] = val_metrics["top1_accuracy"]
            entry[f"val_top{eval_k}"] = val_metrics[f"top{eval_k}_accuracy"]
            print(f"  Epoch {epoch:3d} | train_loss={avg_train_loss:.4f} | val_loss={val_loss:.4f} | val_top1={val_metrics['top1_accuracy']:.4f} | val_top{eval_k}={val_metrics[f'top{eval_k}_accuracy']:.4f}")
        else:
            print(f"  Epoch {epoch:3d} | train_loss={avg_train_loss:.4f} | val_loss={val_loss:.4f}")

        history.append(entry)

        if val_loss < best_val_loss:
            best_val_loss = val_loss
            epochs_without_improvement = 0
            torch.save({
                "model_state_dict": model.state_dict(),
                "epoch": epoch,
                "val_loss": val_loss,
                "config": {
                    "input_dim": input_dim,
                    "hidden_dim": hidden_dim,
                    "output_dim": output_dim,
                    "dropout": dropout,
                    "margin": margin,
                },
            }, output_dir / "best_model.pt")
        else:
            epochs_without_improvement += 1
            if epochs_without_improvement >= patience:
                print(f"  Early stopping at epoch {epoch} (patience={patience})")
                break

    print("\nLoading best model for final evaluation...")
    best = torch.load(output_dir / "best_model.pt", weights_only=False)
    model.load_state_dict(best["model_state_dict"])

    test_metrics = evaluate_knn(model, train_ds, test_ds, device, k=eval_k)
    val_metrics = evaluate_knn(model, train_ds, val_ds, device, k=eval_k)

    print(f"\n{'='*60}")
    print(f"  FINAL TEST RESULTS (best model from epoch {best['epoch']})")
    print(f"  Test Top-1 Accuracy: {test_metrics['top1_accuracy']:.4f}")
    print(f"  Test Top-{eval_k} Accuracy: {test_metrics[f'top{eval_k}_accuracy']:.4f}")
    print(f"  Val  Top-1 Accuracy: {val_metrics['top1_accuracy']:.4f}")
    print(f"{'='*60}")

    worst_vibes = sorted(test_metrics["per_vibe"].items(), key=lambda x: x[1]["accuracy"])[:10]
    best_vibes = sorted(test_metrics["per_vibe"].items(), key=lambda x: x[1]["accuracy"], reverse=True)[:10]
    print("\n  Worst 10 vibes (test):")
    for vname, info in worst_vibes:
        print(f"    {vname:30s} {info['accuracy']:.2%}  ({info['correct']}/{info['total']})")
    print("\n  Best 10 vibes (test):")
    for vname, info in best_vibes:
        print(f"    {vname:30s} {info['accuracy']:.2%}  ({info['correct']}/{info['total']})")

    report = {
        "best_epoch": best["epoch"],
        "best_val_loss": best["val_loss"],
        "test": test_metrics,
        "val": val_metrics,
        "history": history,
        "config": best["config"],
    }
    (output_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nReport saved to {output_dir / 'report.json'}")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Train vibe classifier with online triplet mining.")
    parser.add_argument("--embedding-dir", type=Path, default=Path("data/embeddings/fashionsiglip_v1"))
    parser.add_argument("--output-dir", type=Path, default=Path("models/vibe_triplet_v1"))
    parser.add_argument("--hidden-dim", type=int, default=256)
    parser.add_argument("--output-dim", type=int, default=128)
    parser.add_argument("--dropout", type=float, default=0.1)
    parser.add_argument("--margin", type=float, default=0.3)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--patience", type=int, default=10)
    parser.add_argument("--vibes-per-batch", type=int, default=32)
    parser.add_argument("--samples-per-vibe", type=int, default=8)
    parser.add_argument("--eval-k", type=int, default=5)
    parser.add_argument("--eval-every", type=int, default=5)
    args = parser.parse_args()

    train(
        embedding_dir=args.embedding_dir,
        output_dir=args.output_dir,
        hidden_dim=args.hidden_dim,
        output_dim=args.output_dim,
        dropout=args.dropout,
        margin=args.margin,
        lr=args.lr,
        weight_decay=args.weight_decay,
        epochs=args.epochs,
        patience=args.patience,
        vibes_per_batch=args.vibes_per_batch,
        samples_per_vibe=args.samples_per_vibe,
        eval_k=args.eval_k,
        eval_every=args.eval_every,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
