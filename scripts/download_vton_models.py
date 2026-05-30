"""
Download weights for the alternative Virtual Try-On models.

The code repos are already cloned under external_models/ (FitDiT, Leffa). This
fetches their (large, multi-GB) weights via huggingface_hub. Run on the GPU box.

    python scripts/download_vton_models.py --model fitdit
    python scripts/download_vton_models.py --model leffa

After downloading, switch with:
    python scripts/switch_vton.py fitdit --restart
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = ROOT / "external_models"


def _hf_login():
    """Authenticate to Hugging Face using a token from the environment.

    NEVER hardcode the token. Provide it via the HF_TOKEN env var (or in the
    gitignored .env) before running this script:
        setx HF_TOKEN "hf_xxx"      # Windows, new shells
        $env:HF_TOKEN="hf_xxx"      # PowerShell, current shell
    """
    token = os.getenv("HF_TOKEN")
    if not token:
        env = ROOT / ".env"
        if env.exists():
            for line in env.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("HF_TOKEN="):
                    token = line.split("=", 1)[1].strip().strip('"').strip("'")
                    break
    if token:
        from huggingface_hub import login
        login(token=token)

# HuggingFace repos that host the weights.
FITDIT_REPO = "BoyuanJiang/FitDiT"          # → external_models/FitDiT/weights
LEFFA_REPO = "franciszzj/Leffa"             # → external_models/Leffa/ckpts


def download(repo_id: str, local_dir: Path):
    from huggingface_hub import snapshot_download
    local_dir.mkdir(parents=True, exist_ok=True)
    print(f"downloading {repo_id} → {local_dir} (this is large)...")
    snapshot_download(repo_id=repo_id, local_dir=str(local_dir), local_dir_use_symlinks=False)
    print("done:", local_dir)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, choices=["fitdit", "leffa"])
    args = ap.parse_args()

    _hf_login()  # uses HF_TOKEN env / .env, never a hardcoded token

    if args.model == "fitdit":
        download(FITDIT_REPO, EXTERNAL / "FitDiT" / "weights")
        print("Set FITDIT_MODEL_ROOT if you used a custom path.")
    else:
        download(LEFFA_REPO, EXTERNAL / "Leffa" / "ckpts")
        print("Note: Leffa inference code is in its GitHub repo; ensure external_models/Leffa/leffa exists.")


if __name__ == "__main__":
    main()
