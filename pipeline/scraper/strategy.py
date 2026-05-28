from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


DEFAULT_STRATEGY_PATH = Path("pipeline/scraper/source_strategy.yaml")


@dataclass(frozen=True)
class SourceStrategy:
    raw: dict

    @property
    def reject_title_terms(self) -> list[str]:
        return [str(term).lower() for term in self.raw.get("reject_title_terms", [])]

    @property
    def high_precision_templates(self) -> list[str]:
        return list(self.raw.get("query_templates", {}).get("high_precision", []))

    def training_allowed(self, provider: str) -> bool:
        provider_cfg = self.raw.get("providers", {}).get(provider, {})
        return bool(provider_cfg.get("training_allowed", False))

    def build_queries(self, vibe_name: str) -> list[str]:
        return [
            template.format(vibe_name=vibe_name)
            for template in self.high_precision_templates
        ]

    def title_is_rejected(self, title: str | None) -> bool:
        if not title:
            return False
        lowered = title.lower()
        return any(term in lowered for term in self.reject_title_terms)


def load_source_strategy(path: str | Path = DEFAULT_STRATEGY_PATH) -> SourceStrategy:
    strategy_path = Path(path)
    data = yaml.safe_load(strategy_path.read_text(encoding="utf-8"))
    return SourceStrategy(raw=data)

