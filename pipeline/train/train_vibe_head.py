from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset

from pipeline.train.vibe_head import VibeCompatibilityHead


LABELS = {"non_compatible": 0, "compatible": 1, "uncertain": 2}


class EmbeddingPairDataset(Dataset):
    def __init__(self, jsonl_path: Path):
        self.rows = [
            json.loads(line)
            for line in jsonl_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int) -> dict:
        row = self.rows[index]
        return {
            "image_embedding": torch.tensor(row["image_embedding"], dtype=torch.float32),
            "vibe_embedding": torch.tensor(row["vibe_embedding"], dtype=torch.float32),
            "label": torch.tensor(LABELS[row["label"]], dtype=torch.long),
        }


def train_head(train_jsonl: Path, output_path: Path, epochs: int, batch_size: int, lr: float) -> dict:
    dataset = EmbeddingPairDataset(train_jsonl)
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=True)
    embedding_dim = len(dataset[0]["image_embedding"])
    model = VibeCompatibilityHead(embedding_dim=embedding_dim)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr)

    history = []
    for epoch in range(epochs):
        total_loss = 0.0
        correct = 0
        total = 0
        for batch in loader:
            logits = model(batch["image_embedding"], batch["vibe_embedding"])
            loss = F.cross_entropy(logits, batch["label"])
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            total_loss += float(loss.item()) * len(batch["label"])
            correct += int((logits.argmax(dim=-1) == batch["label"]).sum().item())
            total += len(batch["label"])
        history.append({"epoch": epoch + 1, "loss": total_loss / total, "accuracy": correct / total})

    output_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"model_state_dict": model.state_dict(), "history": history}, output_path)
    return {"status": "completed", "output_path": str(output_path), "history": history}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--train-jsonl", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("models/vibe_head.pt"))
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--lr", type=float, default=1e-3)
    args = parser.parse_args()

    print(json.dumps(train_head(args.train_jsonl, args.output, args.epochs, args.batch_size, args.lr), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

