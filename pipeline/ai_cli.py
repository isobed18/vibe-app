from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


from pipeline.paths import IMAGE_EXTENSIONS


def run_module(module: str, args: list[str]) -> int:
    command = [sys.executable, "-m", module, *args]
    print(" ".join(command))
    return subprocess.call(command)


def count_images(root: Path) -> dict[str, int]:
    if not root.exists():
        return {}
    counts = {}
    for vibe_dir in sorted(path for path in root.iterdir() if path.is_dir()):
        counts[vibe_dir.name] = sum(
            1
            for path in vibe_dir.rglob("*")
            if path.suffix.lower() in IMAGE_EXTENSIONS
        )
    return counts


def count_segmentation_json(root: Path) -> int:
    if not root.exists():
        return 0
    return sum(1 for _ in root.rglob("*_sam2_masks.json"))


def read_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def running_ai_processes() -> list[dict]:
    if os.name != "nt":
        return []
    script = r"""
Get-CimInstance Win32_Process |
  Where-Object { $_.CommandLine -match 'pipeline\.scraper|pipeline\.segmentation|pipeline\.vlm|pipeline\.train' } |
  Select-Object ProcessId,Name,CommandLine |
  ConvertTo-Json -Depth 3
"""
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        check=False,
    )
    if not result.stdout.strip():
        return []
    payload = json.loads(result.stdout)
    return payload if isinstance(payload, list) else [payload]


def command_info(args: argparse.Namespace) -> int:
    raw_counts = count_images(args.raw_root)
    segmentation_count = count_segmentation_json(args.segmentation_root)
    splits_manifest = read_json(args.splits_dir / "manifest.json")
    payload = {
        "raw_root": str(args.raw_root),
        "raw_total": sum(raw_counts.values()),
        "raw_vibes": dict(sorted(raw_counts.items(), key=lambda item: item[1], reverse=True)),
        "segmentation_root": str(args.segmentation_root),
        "segmentation_json_count": segmentation_count,
        "splits_manifest": splits_manifest,
        "running_ai_processes": running_ai_processes(),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def command_scrape_style(args: argparse.Namespace) -> int:
    return run_module(
        "pipeline.scraper.pinterest_gallerydl_scraper",
        [
            "--vibe",
            args.vibe,
            "--limit",
            str(args.limit),
            "--db",
            str(args.db),
            "--data-dir",
            str(args.data_dir),
            "--min-short-side",
            str(args.min_short_side),
        ],
    )


def command_scrape_continuous(args: argparse.Namespace) -> int:
    module_args = [
        "--vibes",
        *args.vibes,
        "--per-vibe-limit",
        str(args.per_vibe_limit),
        "--db",
        str(args.db),
        "--data-dir",
        str(args.data_dir),
        "--sleep-minutes",
        str(args.sleep_minutes),
        "--jitter-seconds",
        str(args.jitter_seconds),
        "--max-cycles",
        str(args.max_cycles),
    ]
    return run_module("pipeline.scraper.continuous_scrape", module_args)


def command_segmentation_probe(args: argparse.Namespace) -> int:
    module_args = [
        "--root",
        str(args.root),
        "--output-dir",
        str(args.output_dir),
        "--box-threshold",
        str(args.box_threshold),
    ]
    if args.image:
        module_args.extend(["--image", str(args.image)])
    if args.vibe:
        module_args.extend(["--vibe", args.vibe])
    return run_module("pipeline.segmentation.sam2_mask_preview", module_args)


def command_segmentation_batch(args: argparse.Namespace) -> int:
    base_args = [
        "-m",
        "pipeline.segmentation.batch_sam2_masks",
        "--root",
        str(args.root),
        "--output-dir",
        str(args.output_dir),
        "--num-shards",
        str(args.workers),
        "--no-preview",
        "--mask-format",
        args.mask_format,
    ]
    if args.limit:
        base_args.extend(["--limit", str(args.limit)])
    if args.vibes:
        base_args.extend(["--vibes", *args.vibes])
    if args.save_crops:
        base_args.append("--save-crops")
    if args.allow_download:
        base_args.append("--allow-download")
    if args.use_db:
        base_args.extend(["--use-db", str(args.use_db)])

    if not args.background:
        for shard_index in range(args.workers):
            code = subprocess.call(
                [sys.executable, *base_args, "--shard-index", str(shard_index)],
            )
            if code != 0:
                return code
        return 0

    args.log_dir.mkdir(parents=True, exist_ok=True)
    started = []
    for shard_index in range(args.workers):
        out_path = args.log_dir / f"segmentation_shard_{shard_index}_of_{args.workers}.out.log"
        err_path = args.log_dir / f"segmentation_shard_{shard_index}_of_{args.workers}.err.log"
        out_handle = out_path.open("a", encoding="utf-8")
        err_handle = err_path.open("a", encoding="utf-8")
        command = [sys.executable, *base_args, "--shard-index", str(shard_index)]
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        process = subprocess.Popen(
            command,
            stdout=out_handle,
            stderr=err_handle,
            creationflags=creationflags,
        )
        started.append(
            {
                "pid": process.pid,
                "shard_index": shard_index,
                "stdout": str(out_path),
                "stderr": str(err_path),
                "command": " ".join(command),
            }
        )
    print(json.dumps({"started": started}, ensure_ascii=False, indent=2))
    return 0


def command_vlm_score(args: argparse.Namespace) -> int:
    return run_module(
        "pipeline.vlm.score_single_vibe",
        ["--image", str(args.image), "--vibe", args.vibe, "--model", args.model],
    )


def command_vlm_compare(args: argparse.Namespace) -> int:
    return run_module(
        "pipeline.vlm.compare_segmentation_vlm_inputs",
        [
            "--root",
            str(args.root),
            "--vibes",
            *args.vibes,
            "--limit",
            str(args.limit),
            "--output-dir",
            str(args.output_dir),
            "--model",
            args.model,
        ],
    )


def command_vlm_report(args: argparse.Namespace) -> int:
    return run_module(
        "pipeline.vlm.render_vlm_input_comparison_report",
        ["--summary", str(args.summary), "--output", str(args.output)],
    )


def command_split(args: argparse.Namespace) -> int:
    return run_module(
        "pipeline.train.create_vibe_splits",
        [
            "--raw-root",
            str(args.raw_root),
            "--output-dir",
            str(args.output_dir),
            "--min-per-vibe",
            str(args.min_per_vibe),
            "--train-ratio",
            str(args.train_ratio),
            "--val-ratio",
            str(args.val_ratio),
            "--seed",
            str(args.seed),
        ],
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.ai_cli",
        description="Unified helper CLI for the WardrobeAware AI data pipeline.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    info = subparsers.add_parser("info", help="Show raw data counts, segmentation progress, splits, and running jobs.")
    info.add_argument("--raw-root", type=Path, default=Path("data/raw"))
    info.add_argument("--segmentation-root", type=Path, default=Path("data/item_pipeline/segmentation_v1"))
    info.add_argument("--splits-dir", type=Path, default=Path("data/splits/vibe_full_image_v1"))
    info.set_defaults(func=command_info)

    scrape_style = subparsers.add_parser("scrape-style", help="Scrape one vibe from Pinterest/gallery-dl.")
    scrape_style.add_argument("--vibe", required=True)
    scrape_style.add_argument("--limit", type=int, default=50)
    scrape_style.add_argument("--db", type=Path, default=Path("data/scraper.db"))
    scrape_style.add_argument("--data-dir", type=Path, default=Path("data/raw"))
    scrape_style.add_argument("--min-short-side", type=int, default=300)
    scrape_style.set_defaults(func=command_scrape_style)

    scrape_continuous = subparsers.add_parser("scrape-continuous", help="Continuously scrape a list of vibes.")
    scrape_continuous.add_argument("--vibes", nargs="+", required=True)
    scrape_continuous.add_argument("--per-vibe-limit", type=int, default=50)
    scrape_continuous.add_argument("--db", type=Path, default=Path("data/scraper.db"))
    scrape_continuous.add_argument("--data-dir", type=Path, default=Path("data/raw"))
    scrape_continuous.add_argument("--sleep-minutes", type=float, default=2.0)
    scrape_continuous.add_argument("--jitter-seconds", type=int, default=45)
    scrape_continuous.add_argument("--max-cycles", type=int, default=1)
    scrape_continuous.set_defaults(func=command_scrape_continuous)

    seg_probe = subparsers.add_parser("segmentation-probe", help="Run visual OWLv2 + SAM2 preview on one image.")
    seg_probe.add_argument("--image", type=Path)
    seg_probe.add_argument("--vibe")
    seg_probe.add_argument("--root", type=Path, default=Path("data/raw"))
    seg_probe.add_argument("--output-dir", type=Path, default=Path("data/mask_preview/cli_probe"))
    seg_probe.add_argument("--box-threshold", type=float, default=0.12)
    seg_probe.set_defaults(func=command_segmentation_probe)

    seg_batch = subparsers.add_parser("segmentation-batch", help="Run clean production segmentation artifact export.")
    seg_batch.add_argument("--root", type=Path, default=Path("data/raw"))
    seg_batch.add_argument("--output-dir", type=Path, default=Path("data/item_pipeline/segmentation_v1"))
    seg_batch.add_argument("--workers", type=int, default=3)
    seg_batch.add_argument("--limit", type=int, default=0)
    seg_batch.add_argument("--vibes", nargs="*")
    seg_batch.add_argument("--mask-format", choices=["npz", "npy"], default="npz")
    seg_batch.add_argument("--save-crops", action="store_true")
    seg_batch.add_argument("--allow-download", action="store_true")
    seg_batch.add_argument("--use-db", type=Path, default=None, help="Filter images through scraper DB, skipping rejected.")
    seg_batch.add_argument("--background", action="store_true")
    seg_batch.add_argument("--log-dir", type=Path, default=Path("logs/segmentation"))
    seg_batch.set_defaults(func=command_segmentation_batch)

    vlm_score = subparsers.add_parser("vlm-score", help="Score one image against one vibe with a local VLM.")
    vlm_score.add_argument("--image", type=Path, required=True)
    vlm_score.add_argument("--vibe", required=True)
    vlm_score.add_argument("--model", default="qwen2.5vl:7b")
    vlm_score.set_defaults(func=command_vlm_score)

    vlm_compare = subparsers.add_parser("vlm-compare", help="Compare VLM item prompt input modes.")
    vlm_compare.add_argument("--root", type=Path, default=Path("data/raw"))
    vlm_compare.add_argument("--vibes", nargs="+", default=["mens_streetwear", "rugby_prep", "coquette", "old_money"])
    vlm_compare.add_argument("--limit", type=int, default=4)
    vlm_compare.add_argument("--output-dir", type=Path, default=Path("data/vlm_input_comparison"))
    vlm_compare.add_argument("--model", default="qwen2.5vl:7b")
    vlm_compare.set_defaults(func=command_vlm_compare)

    vlm_report = subparsers.add_parser("vlm-report", help="Render readable HTML for VLM input comparison outputs.")
    vlm_report.add_argument("--summary", type=Path, default=Path("data/vlm_input_comparison/comparison_summary.json"))
    vlm_report.add_argument("--output", type=Path, default=Path("data/vlm_input_comparison/comparison_report.html"))
    vlm_report.set_defaults(func=command_vlm_report)

    split = subparsers.add_parser("split", help="Create stratified train/val/test JSONL manifests from raw vibe folders.")
    split.add_argument("--raw-root", type=Path, default=Path("data/raw"))
    split.add_argument("--output-dir", type=Path, default=Path("data/splits/vibe_full_image_v1"))
    split.add_argument("--min-per-vibe", type=int, default=30)
    split.add_argument("--train-ratio", type=float, default=0.8)
    split.add_argument("--val-ratio", type=float, default=0.1)
    split.add_argument("--seed", type=int, default=42)
    split.set_defaults(func=command_split)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
