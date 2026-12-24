"""Runtime settings, read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

REPO_ROOT = Path(__file__).resolve().parents[2]

Mode = Literal["mock", "live"]
SpellSetting = Literal["auto", "on", "off"]

# Pinned model versions. Change deliberately and re-check the routing thresholds when you do.
DEFAULT_JEV_MODEL = "jev-1.16.0"
DEFAULT_LLM_MODEL = "claude-haiku-5-5"
DEFAULT_TRANSLATION_MODEL = "claude-sonnet-5-5"  # must differ from the judge

# USD per million tokens (input, output). Source: Anthropic pricing table, Nov 2026.
LLM_PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}
# Jev bills input tokens only. Standard rate $0.042/M (docs.typesafe.ai, Dec 2026). The 50%
# introductory discount ending 2026-12-31 is deliberately ignored so costs stay comparable.
JEV_PRICE_PER_MTOK = 0.042


@dataclass(frozen=True)
class Settings:
    mode: Mode = "mock"
    spellcheck: SpellSetting = "auto"
    data_dir: Path = REPO_ROOT / "data"
    llm_model: str = DEFAULT_LLM_MODEL
    llm_effort: str | None = None
    translation_model: str = DEFAULT_TRANSLATION_MODEL
    jev_model: str = DEFAULT_JEV_MODEL
    cache_path: Path = REPO_ROOT / "data" / "cache" / "api_cache.sqlite"
    db_path: Path = REPO_ROOT / "data" / "polybot.sqlite"
    results_dir: Path = REPO_ROOT / "results"
    fixtures_dir: Path = REPO_ROOT / "fixtures"
    tier_timeout_s: dict[str, float] = field(
        default_factory=lambda: {"rules": 30, "jev": 30, "llm": 90}
    )

    @property
    def is_mock(self) -> bool:
        return self.mode == "mock"


def load_settings() -> Settings:
    env = os.environ
    mode = env.get("POLYBOT_MODE", "mock").strip().lower()
    if mode not in ("mock", "live"):
        raise ValueError(f"POLYBOT_MODE must be 'mock' or 'live', got {mode!r}")
    spell = env.get("POLYBOT_SPELLCHECK", "auto").strip().lower()
    if spell not in ("auto", "on", "off"):
        raise ValueError(f"POLYBOT_SPELLCHECK must be auto, on or off, got {spell!r}")
    data_dir = Path(env.get("POLYBOT_DATA_DIR", REPO_ROOT / "data"))
    llm_model = env.get("LLM_MODEL", DEFAULT_LLM_MODEL)
    translation_model = env.get("TRANSLATION_MODEL", DEFAULT_TRANSLATION_MODEL)
    if translation_model == llm_model:
        raise ValueError(
            "TRANSLATION_MODEL must differ from LLM_MODEL so the judge never grades its own work"
        )
    return Settings(
        mode=mode,  # type: ignore[arg-type]
        spellcheck=spell,  # type: ignore[arg-type]
        data_dir=data_dir,
        llm_model=llm_model,
        llm_effort=env.get("LLM_EFFORT") or None,
        translation_model=translation_model,
        jev_model=env.get("JEV_MODEL", DEFAULT_JEV_MODEL),
        cache_path=Path(env.get("POLYBOT_CACHE", data_dir / "cache" / "api_cache.sqlite")),
        db_path=Path(env.get("POLYBOT_DB", data_dir / "polybot.sqlite")),
        results_dir=Path(env.get("POLYBOT_RESULTS_DIR", REPO_ROOT / "results")),
    )


def llm_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    if model not in LLM_PRICES:
        raise KeyError(f"No price for {model}; add it to LLM_PRICES")
    pin, pout = LLM_PRICES[model]
    return (input_tokens * pin + output_tokens * pout) / 1_000_000
