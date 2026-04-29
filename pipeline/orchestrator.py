"""
Vibe AI Pipeline Orchestrator
=============================
Runs the full data → training pipeline in configurable stages:

    scrape → label → mine_compatibility → train → evaluate

Usage:
    python -m pipeline.orchestrator --config pipeline/configs/run_config.yaml
    python -m pipeline.orchestrator --config pipeline/configs/run_config.yaml --stage scrape
    python -m pipeline.orchestrator --config pipeline/configs/run_config.yaml --stage train --dry-run

Each run generates a unique experiment ID and logs all results to
docs/ai-stylist/training_logs.md for reproducibility.
"""

import argparse
import asyncio
import json
import logging
import os
import sys
import uuid
import yaml
from datetime import datetime
from pathlib import Path

# Ensure project root is importable
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("pipeline.orchestrator")


# ── Helpers ────────────────────────────────────────────────────────────

def load_config(path: str) -> dict:
    with open(path, "r") as f:
        return yaml.safe_load(f)


def save_experiment_log(run_id: str, config: dict, results: dict):
    """Append experiment results to the training log markdown."""
    log_path = PROJECT_ROOT / "docs" / "ai-stylist" / "training_logs.md"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    entry = f"""
---

## Experiment: {run_id}
**Date:** {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}

### Configuration
```yaml
{yaml.dump(config, default_flow_style=False)}
```

### Results
```json
{json.dumps(results, indent=2)}
```
"""
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(entry)

    logger.info(f"Experiment logged to {log_path}")


def update_model_registry(run_id: str, model_path: str, metrics: dict, config: dict):
    """Update models/registry.json with the new model entry."""
    registry_path = PROJECT_ROOT / "models" / "registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)

    if registry_path.exists():
        with open(registry_path, "r") as f:
            registry = json.load(f)
    else:
        registry = {"active_model": None, "models": {}}

    registry["models"][run_id] = {
        "path": model_path,
        "architecture": config.get("base_model", {}).get("architecture", "TypeAwareNet"),
        "training_data": {
            "polyvore_split": config.get("data", {}).get("polyvore_split", "nondisjoint"),
            "brand_data": config.get("data", {}).get("brand_data_paths", []),
        },
        "metrics": metrics,
        "created_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
    }

    # Auto-promote if this is the first or best model
    if registry["active_model"] is None:
        registry["active_model"] = run_id

    with open(registry_path, "w") as f:
        json.dump(registry, f, indent=2)

    logger.info(f"Model registry updated: {registry_path}")


# ── Stage Runners ──────────────────────────────────────────────────────

async def run_scrape(config: dict, dry_run: bool = False):
    """Stage 1: Scrape brand websites for outfit data."""
    from pipeline.scraper.zara_scraper import ZaraScraper

    scrape_cfg = config["stages"]["scrape"]
    brands = scrape_cfg.get("brands", ["zara"])
    max_products = scrape_cfg.get("max_products_per_brand", 50)
    headless = scrape_cfg.get("headless", True)

    results = {}
    for brand in brands:
        config_path = PROJECT_ROOT / "pipeline" / "scraper" / "configs" / f"{brand}.yaml"
        if not config_path.exists():
            logger.warning(f"No config for brand '{brand}', skipping")
            continue

        logger.info(f"Scraping {brand} (max {max_products} items)...")

        if brand == "zara":
            scraper = ZaraScraper(brand, str(config_path))
        elif brand == "hm":
            from pipeline.scraper.hm_scraper import HmScraper
            scraper = HmScraper(brand, str(config_path))
        else:
            logger.warning(f"Scraper for '{brand}' not implemented")
            continue

        await scraper.run(
            max_products=max_products,
            dry_run=dry_run,
            headless=headless,
        )

        results[brand] = {
            "products_scraped": len(scraper.scraped_items),
            "compatibility_pairs": len(scraper.compatibility_pairs),
            "output_dir": scraper.output_dir,
        }
        logger.info(f"  → {brand}: {results[brand]['products_scraped']} products")

    return results


def run_label(config: dict, dry_run: bool = False):
    """Stage 2: Label scraped items using VLM (Ollama)."""
    from pipeline.labeler.vlm_labeler import VLMLabeler

    label_cfg = config["stages"]["label"]
    model_name = label_cfg.get("model", "qwen2.5vl:32b")
    max_items = label_cfg.get("max_items", 50)

    labeler = VLMLabeler(model_name=model_name)

    results = {}
    brands = config["stages"]["scrape"].get("brands", ["zara"])

    for brand in brands:
        brand_dir = PROJECT_ROOT / "data" / "brand_scrapes" / brand
        if not brand_dir.exists():
            logger.warning(f"No scrape data for {brand}")
            continue

        # Find latest scrape
        date_dirs = sorted([d for d in brand_dir.iterdir() if d.is_dir()])
        if not date_dirs:
            continue

        latest = date_dirs[-1]
        products_file = latest / "raw_products.json"
        if not products_file.exists():
            continue

        with open(products_file, "r") as f:
            data = json.load(f)

        items = data.get("items", [])[:max_items]
        logger.info(f"Labeling {len(items)} items from {brand} ({latest.name})...")

        if dry_run:
            results[brand] = {"labeled": 0, "skipped": len(items), "dry_run": True}
            continue

        labeled = []
        for item in items:
            images = item.get("images", {}).get("product", [])
            if not images:
                continue

            image_path = str(latest / "images" / images[0])
            if not os.path.exists(image_path):
                continue

            label = labeler.label_item(image_path)
            if label:
                item["label"] = label
                item["vlm_model"] = model_name
                labeled.append(item)

        # Save
        output_file = latest / "labeled_products.json"
        with open(output_file, "w") as f:
            json.dump({"items": labeled}, f, indent=2)

        results[brand] = {"labeled": len(labeled), "total": len(items)}
        logger.info(f"  → {brand}: {len(labeled)}/{len(items)} labeled")

    return results


def run_mine_compatibility(config: dict, dry_run: bool = False):
    """Stage 3: Mine compatibility pairs from labeled data."""
    from pipeline.compatibility_miner import CompatibilityMiner

    mine_cfg = config["stages"]["mine_compatibility"]
    min_confidence = mine_cfg.get("min_confidence", 0.7)

    miner = CompatibilityMiner(min_confidence=min_confidence)
    brands = config["stages"]["scrape"].get("brands", ["zara"])

    total_pairs = 0
    results = {}

    for brand in brands:
        brand_dir = PROJECT_ROOT / "data" / "brand_scrapes" / brand
        if not brand_dir.exists():
            continue

        date_dirs = sorted([d for d in brand_dir.iterdir() if d.is_dir()])
        if not date_dirs:
            continue

        latest = str(date_dirs[-1])
        pairs = miner.mine_from_brand_data(latest)
        total_pairs += len(pairs)
        results[brand] = {"pairs_mined": len(pairs)}
        logger.info(f"  → {brand}: {len(pairs)} compatibility pairs")

    return {"total_pairs": total_pairs, "per_brand": results}


def run_train(config: dict, dry_run: bool = False):
    """Stage 4: Train/fine-tune the compatibility model."""
    train_cfg = config["stages"]["train"]
    experiment_config_path = train_cfg.get("config", "pipeline/trainer/configs/experiment_template.yaml")
    epochs = train_cfg.get("epochs", 10)

    logger.info(f"Training with config: {experiment_config_path}, epochs: {epochs}")

    if dry_run:
        return {"status": "dry_run", "epochs": epochs}

    # Load experiment config
    exp_config = load_config(str(PROJECT_ROOT / experiment_config_path))
    exp_config["training"]["epochs"] = epochs

    try:
        from pipeline.trainer.trainer import VibeTrainer

        trainer = VibeTrainer(exp_config)
        metrics = trainer.train()
        return {"status": "completed", "metrics": metrics}
    except ImportError:
        logger.error("Trainer not yet implemented, returning placeholder")
        return {"status": "skipped", "reason": "trainer not implemented"}


def run_evaluate(config: dict, dry_run: bool = False):
    """Stage 5: Evaluate the trained model."""
    eval_cfg = config["stages"]["evaluate"]
    test_split = eval_cfg.get("test_split", "data/polyvore_outfits/nondisjoint/valid.json")

    logger.info(f"Evaluating on: {test_split}")

    if dry_run:
        return {"status": "dry_run"}

    # TODO: Plug in actual evaluation logic from recommender/inference.py
    return {"status": "placeholder", "note": "Evaluation pipeline pending implementation"}


# ── Main ───────────────────────────────────────────────────────────────

async def run_pipeline(config: dict, stage: str | None = None, dry_run: bool = False):
    """Execute the full pipeline or a single stage."""
    run_id = f"vibe_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}_{uuid.uuid4().hex[:6]}"
    logger.info(f"═══ Pipeline Run: {run_id} ═══")

    stages_order = ["scrape", "label", "mine_compatibility", "train", "evaluate"]
    all_results = {"run_id": run_id, "stages": {}}

    for stage_name in stages_order:
        # Skip if specific stage requested
        if stage and stage_name != stage:
            continue

        # Skip if disabled in config
        stage_cfg = config.get("stages", {}).get(stage_name, {})
        if not stage_cfg.get("enabled", True) and not stage:
            logger.info(f"  ⏭ Skipping {stage_name} (disabled)")
            continue

        logger.info(f"  ▶ Running stage: {stage_name}")

        try:
            if stage_name == "scrape":
                result = await run_scrape(config, dry_run)
            elif stage_name == "label":
                result = run_label(config, dry_run)
            elif stage_name == "mine_compatibility":
                result = run_mine_compatibility(config, dry_run)
            elif stage_name == "train":
                result = run_train(config, dry_run)
            elif stage_name == "evaluate":
                result = run_evaluate(config, dry_run)
            else:
                result = {"error": f"Unknown stage: {stage_name}"}

            all_results["stages"][stage_name] = result
            logger.info(f"  ✅ {stage_name} completed")

        except Exception as e:
            logger.error(f"  ❌ {stage_name} failed: {e}")
            all_results["stages"][stage_name] = {"error": str(e)}
            # Continue to next stage — don't break the pipeline

    # Log results
    save_experiment_log(run_id, config, all_results)

    # Update model registry if training produced a model
    train_result = all_results["stages"].get("train", {})
    if train_result.get("status") == "completed" and train_result.get("metrics"):
        model_path = train_result.get("model_path", f"models/{run_id}.pth")
        update_model_registry(run_id, model_path, train_result["metrics"], config)

    logger.info(f"═══ Pipeline Run {run_id} Complete ═══")
    return all_results


def main():
    parser = argparse.ArgumentParser(description="Vibe AI Pipeline Orchestrator")
    parser.add_argument("--config", required=True, help="Path to pipeline run config YAML")
    parser.add_argument("--stage", choices=["scrape", "label", "mine_compatibility", "train", "evaluate"],
                        help="Run only a specific stage")
    parser.add_argument("--dry-run", action="store_true", help="Simulate without actual execution")
    args = parser.parse_args()

    config = load_config(args.config)
    asyncio.run(run_pipeline(config, stage=args.stage, dry_run=args.dry_run))


if __name__ == "__main__":
    main()
