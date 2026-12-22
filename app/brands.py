"""Per-brand configuration: tone, allowed actions and languages (good-to-have G2)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass

ALL_ACTIONS = ("reattempt", "address", "prepaid", "rto")
ALL_LANGS = ("en", "hi", "hinglish", "ta")


@dataclass(frozen=True)
class BrandConfig:
    tone: str = "friendly"
    allowed_actions: tuple[str, ...] = ALL_ACTIONS
    languages: tuple[str, ...] = ALL_LANGS

    def allows(self, action: str) -> bool:
        return action in self.allowed_actions


class BrandConfigs:
    def __init__(self, data: dict | None = None):
        data = data or {}
        self._default = self._make(data.get("default", {}), BrandConfig())
        self._brands = {k.lower(): self._make(v, self._default) for k, v in data.items() if not k.startswith("_") and k != "default"}

    @staticmethod
    def _make(d: dict, base: BrandConfig) -> BrandConfig:
        return BrandConfig(
            tone=d.get("tone", base.tone),
            allowed_actions=tuple(d.get("allowed_actions", base.allowed_actions)),
            languages=tuple(d.get("languages", base.languages)),
        )

    def get(self, brand: str | None) -> BrandConfig:
        return self._brands.get((brand or "").lower(), self._default)

    @classmethod
    def load(cls, path: str) -> "BrandConfigs":
        if path and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return cls(json.load(f))
        return cls()
