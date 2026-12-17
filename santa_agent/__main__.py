"""Run the Santa mission:  python3 -m santa_agent [--scenario NAME | --list-scenarios]"""

from __future__ import annotations

import argparse
import os
import sys

from chaos import apply_chaos, load_scenarios, resolve_scenario_name, select_scenario
from services import DeliveryService, InventoryService, WeatherService
from telemetry import setup_telemetry

from .coordinator import SantaCoordinator
from .paths import repo_path
from .retry import RetryPolicy


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="santa_agent", description="Run the Santa delivery mission.")
    parser.add_argument("--scenario", help="chaos scenario to run (default: happy-path, or SANTA_CHAOS_SCENARIO/SANTA_CHAOS_MODE)")
    parser.add_argument("--list-scenarios", action="store_true", help="list available chaos scenarios and exit")
    return parser.parse_args(argv)


def list_scenarios(scenarios) -> None:
    print("Available chaos scenarios:\n")
    width = max(len(n) for n in scenarios)
    for name, sc in scenarios.items():
        print(f"  {name:<{width}}  {sc.description}")
    print("\nRun one with: ./scripts/run_santa.sh --scenario <name>")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    scenarios = load_scenarios(repo_path("SANTA_CHAOS_FILE"))
    if args.list_scenarios:
        list_scenarios(scenarios)
        return 0
    try:
        scenario = select_scenario(scenarios, resolve_scenario_name(args.scenario, os.environ))
        retry = RetryPolicy.resolve(max_retries=scenario.retry.max_retries, delay_ms=scenario.retry.delay_ms)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    inventory, weather, delivery = apply_chaos(
        scenario,
        InventoryService.from_file(repo_path("SANTA_INVENTORY_FILE")),
        WeatherService.from_file(repo_path("SANTA_WEATHER_FILE")),
        DeliveryService(),
    )
    obs = setup_telemetry()
    coordinator = SantaCoordinator(
        inventory=inventory, weather=weather, delivery=delivery,
        instrumentation=obs, retry=retry, scenario=scenario.name,
    )
    try:
        summary = coordinator.run(repo_path("SANTA_GIFTS_FILE"))
    finally:
        status = obs.shutdown()
    print("\nObservability:")
    print(f"  Traces:  {status['traces']}")
    print(f"  Metrics: {status['metrics']}")
    return 0 if summary.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
