"""Repository-relative paths, overridable through environment variables."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping

REPO_ROOT = Path(__file__).resolve().parent.parent

DEFAULTS = {
    "SANTA_GIFTS_FILE": "data/gifts.json",
    "SANTA_INVENTORY_FILE": "data/inventory.json",
    "SANTA_WEATHER_FILE": "data/weather.json",
    "SANTA_CHAOS_FILE": "data/chaos_scenarios.json",
}


def repo_path(env_key: str, env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    value = Path(env.get(env_key) or DEFAULTS[env_key])
    return value if value.is_absolute() else REPO_ROOT / value
