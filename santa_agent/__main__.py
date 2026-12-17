"""Run the Santa mission:  python3 -m santa_agent"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from services import DeliveryService, InventoryService, WeatherService
from telemetry import setup_telemetry

from .coordinator import SantaCoordinator

REPO_ROOT = Path(__file__).resolve().parent.parent


def _path(env_key: str, default: str) -> Path:
    value = Path(os.environ.get(env_key) or default)
    return value if value.is_absolute() else REPO_ROOT / value


def main() -> int:
    obs = setup_telemetry()
    coordinator = SantaCoordinator(
        inventory=InventoryService.from_file(_path("SANTA_INVENTORY_FILE", "data/inventory.json")),
        weather=WeatherService.from_file(_path("SANTA_WEATHER_FILE", "data/weather.json")),
        delivery=DeliveryService(),
        instrumentation=obs,
    )
    try:
        summary = coordinator.run(_path("SANTA_GIFTS_FILE", "data/gifts.json"))
    finally:
        status = obs.shutdown()
    print("\nObservability:")
    print(f"  Traces:  {status['traces']}")
    print(f"  Metrics: {status['metrics']}")
    return 0 if summary.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
