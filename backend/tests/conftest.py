from __future__ import annotations

import dataclasses

import pytest

from polybot.config import load_settings


@pytest.fixture
def settings(tmp_path, monkeypatch):
    """Mock-mode settings whose writable paths live in a temp directory."""
    monkeypatch.setenv("POLYBOT_MODE", "mock")
    monkeypatch.setenv("POLYBOT_SPELLCHECK", "off")
    s = load_settings()
    return dataclasses.replace(
        s,
        cache_path=tmp_path / "cache.sqlite",
        db_path=tmp_path / "polybot.sqlite",
        results_dir=tmp_path / "results",
    )
