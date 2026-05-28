"""Train vibe classifier with grouped vibes (117 → ~30 macro groups).

Loads pre-extracted embeddings, remaps vibe labels using vibe_groups.yaml,
then trains with the same triplet mining pipeline.

Usage:
    python -m pipeline.train.train_vibe_triplet_grouped
    python -m pipeline.train.train_vibe_triplet_grouped --embedding-dir data/embeddings/fashionsiglip_v1 --epochs 100
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
import yaml

from pipeline.train.train_vibe_triplet import (
    VibeProjectionHead,
    BalancedVibeSampler,
    batch_hard_triplet_loss,
    evaluate_knn,
    compute_val_loss,
)


def load_group_mapping(groups_yaml: Path) -> dict[str, str]:
    """Returns {original_vibe: group_name}."""
    data = yaml.safe_load(groups_yaml.read_text(encoding="utf-8"))
    mapping = {}
    for group_name, members in data["groups"].items():
        for vibe in members:
            mapping[vibe] = group_name
    return mapping


def remap_dataset(pt_path: Path, mapping: dict[str, str]) -> dict:
    """Load embeddings, drop unmapped vibes, then remap labels to macro groups."""
    data = torch.load(pt_path, weights_only=False)

    keep_indices = [i for i, vibe in enumerate(data["vibes"]) if vibe in mapping]
    if not keep_indices:
        raise ValueError(f"No samples from {pt_path} matched {len(mapping)} grouped vibes.")

    dropped_counts: dict[str, int] = {}
    for vibe in data["vibes"]:
        if vibe not in mapping:
            dropped_counts[vibe] = dropped_counts.get(vibe, 0) + 1

    index_tensor = torch.tensor(keep_indices, dtype=torch.long)
    original_vibes = [data["vibes"][i] for i in keep_indices]
    grouped_vibes = [mapping[v] for v in original_vibes]
    unique_groups = sorted(set(grouped_vibes))
    group_to_idx = {g: i for i, g in enumerate(unique_groups)}
    group_indices = torch.tensor([group_to_idx[g] for g in grouped_vibes], dtype=torch.long)
    paths = data.get("paths", [])

    return {
        "embeddings": data["embeddings"].index_select(0, index_tensor),
        "vibe_indices": group_indices,
        "vibes": grouped_vibes,
        "original_vibes": original_vibes,
        "paths": [paths[i] for i in keep_indices] if paths else [],
        "vibe_to_idx": group_to_idx,
        "idx_to_vibe": {i: g for g, i in group_to_idx.items()},
        "embedding_dim": data["embeddings"].shape[1],
        "num_samples": len(keep_indices),
        "num_vibes": len(unique_groups),
        "dropped_samples": len(data["vibes"]) - len(keep_indices),
        "dropped_vibes": dropped_counts,
    }


class GroupedEmbeddingDataset(torch.utils.data.Dataset):
    def __init__(self, data: dict):
        self.embeddings = data["embeddings"]
        self.vibe_indices = data["vibe_indices"]
        self.vibe_to_idx = data["vibe_to_idx"]
        self.idx_to_vibe = data["idx_to_vibe"]
        self.num_vibes = data["num_vibes"]

    def __len__(self):
        return len(self.embeddings)

    def __getitem__(self, index):
        return self.embeddings[index], self.vibe_indices[index]


def train(
    embedding_dir: Path,
    groups_yaml: Path,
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

    mapping = load_group_mapping(groups_yaml)
    print(f"Group mapping: {len(mapping)} vibes -> {len(set(mapping.values()))} groups")

    train_data = remap_dataset(embedding_dir / "train.pt", mapping)
    val_data = remap_dataset(embedding_dir / "val.pt", mapping)
    test_data = remap_dataset(embedding_dir / "test.pt", mapping)

    train_ds = GroupedEmbeddingDataset(train_data)
    val_ds = GroupedEmbeddingDataset(val_data)
    test_ds = GroupedEmbeddingDataset(test_data)

    input_dim = train_data["embedding_dim"]
    print(f"Input dim: {input_dim}, Groups: {train_ds.num_vibes}, Train: {len(train_ds)}, Val: {len(val_ds)}, Test: {len(test_ds)}")
    print(f"Groups: {sorted(train_ds.vibe_to_idx.keys())}")
    print(f"Dropped unmapped samples: train={train_data['dropped_samples']}, val={val_data['dropped_samples']}, test={test_data['dropped_samples']}")

    model = VibeProjectionHead(input_dim, hidden_dim, output_dim, dropout).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)

    effective_vibes_per_batch = min(vibes_per_batch, train_ds.num_vibes)
    if effective_vibes_per_batch != vibes_per_batch:
        print(f"Using vibes_per_batch={effective_vibes_per_batch} because only {train_ds.num_vibes} groups are present.")

    sampler = BalancedVibeSampler(train_ds, effective_vibes_per_batch, samples_per_vibe)
    train_loader = torch.utils.data.DataLoader(train_ds, batch_sampler=sampler, num_workers=0)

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
        val_loss = compute_val_loss(model, val_ds, device, margin, effective_vibes_per_batch, samples_per_vibe)

        entry = {"epoch": epoch, "train_loss": round(avg_train_loss, 6), "val_loss": round(val_loss, 6)}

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
                "config": {"input_dim": input_dim, "hidden_dim": hidden_dim, "output_dim": output_dim, "dropout": dropout, "margin": margin},
                "group_mapping": mapping,
                "vibe_to_idx": train_ds.vibe_to_idx,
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
    print(f"  FINAL TEST (best epoch {best['epoch']}, {train_ds.num_vibes} groups)")
    print(f"  Test Top-1: {test_metrics['top1_accuracy']:.4f}")
    print(f"  Test Top-{eval_k}: {test_metrics[f'top{eval_k}_accuracy']:.4f}")
    print(f"  Val  Top-1: {val_metrics['top1_accuracy']:.4f}")
    print(f"{'='*60}")

    worst = sorted(test_metrics["per_vibe"].items(), key=lambda x: x[1]["accuracy"])[:10]
    best_v = sorted(test_metrics["per_vibe"].items(), key=lambda x: x[1]["accuracy"], reverse=True)[:10]
    print("\n  Worst 10 groups (test):")
    for vname, info in worst:
        print(f"    {vname:30s} {info['accuracy']:.2%}  ({info['correct']}/{info['total']})")
    print("\n  Best 10 groups (test):")
    for vname, info in best_v:
        print(f"    {vname:30s} {info['accuracy']:.2%}  ({info['correct']}/{info['total']})")

    report = {
        "best_epoch": best["epoch"],
        "best_val_loss": best["val_loss"],
        "num_groups": train_ds.num_vibes,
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
    parser = argparse.ArgumentParser(description="Train grouped vibe classifier with triplet mining.")
    parser.add_argument("--embedding-dir", type=Path, default=Path("data/embeddings/fashionsiglip_v1"))
    parser.add_argument("--groups-yaml", type=Path, default=Path("pipeline/taxonomy/vibe_groups.yaml"))
    parser.add_argument("--output-dir", type=Path, default=Path("models/vibe_triplet_grouped_v1"))
    parser.add_argument("--hidden-dim", type=int, default=256)
    parser.add_argument("--output-dim", type=int, default=128)
    parser.add_argument("--dropout", type=float, default=0.1)
    parser.add_argument("--margin", type=float, default=0.3)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--patience", type=int, default=10)
    parser.add_argument("--vibes-per-batch", type=int, default=31)
    parser.add_argument("--samples-per-vibe", type=int, default=8)
    parser.add_argument("--eval-k", type=int, default=5)
    parser.add_argument("--eval-every", type=int, default=5)
    args = parser.parse_args()

    train(
        embedding_dir=args.embedding_dir,
        groups_yaml=args.groups_yaml,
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
