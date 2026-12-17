"""Chaos scenario model and loading.

A scenario is a named, fully deterministic set of fault rules (no randomness):

  weather    override a city's conditions, optionally only from its Nth check
  inventory  override an item's stock
  delivery   make delivery attempts fail with a reason, for the first N attempts
             (or every attempt when fail_attempts is omitted)
  latency    add a fixed delay to a service call, optionally for one city/gift
  retry      retry policy override for this scenario

Selection (first match wins):
  --scenario NAME           CLI
  SANTA_CHAOS_SCENARIO      scenario name
  SANTA_CHAOS_MODE          off | weather | inventory | delivery | latency | rate-limit | mixed
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from services.reasons import DELIVERY_FAULTS

DEFAULT_SCENARIO = "happy-path"

MODES = {
    "off": "happy-path",
    "weather": "snowstorm",
    "inventory": "toy-shortage",
    "delivery": "delivery-outage",
    "latency": "slow-services",
    "rate-limit": "rate-limit",
    "mixed": "christmas-chaos",
}

SERVICES = ("inventory", "weather", "delivery")


@dataclass(frozen=True)
class WeatherFault:
    city: str
    condition: str
    delivery_safe: bool = False
    reason: str | None = None
    temperature_f: int | None = None
    from_check: int = 1  # applies from the Nth weather check for this city (1 = always)


@dataclass(frozen=True)
class InventoryFault:
    item: str
    stock: int


@dataclass(frozen=True)
class DeliveryFault:
    reason: str
    city: str | None = None
    gift_id: str | None = None
    fail_attempts: int | None = None  # None: every attempt fails
    latency_ms: int = 0               # delay before the failure (e.g. a timeout)

    def matches(self, gift_id: str, city: str) -> bool:
        return (self.city is None or self.city == city) and (self.gift_id is None or self.gift_id == gift_id)

    def fails(self, attempt: int) -> bool:
        return self.fail_attempts is None or attempt <= self.fail_attempts


@dataclass(frozen=True)
class LatencyRule:
    service: str
    ms: int
    city: str | None = None
    gift_id: str | None = None

    def matches(self, service: str, city: str | None, gift_id: str | None) -> bool:
        return (self.service == service
                and (self.city is None or self.city == city)
                and (self.gift_id is None or self.gift_id == gift_id))


@dataclass(frozen=True)
class RetryConfig:
    max_retries: int | None = None
    delay_ms: int | None = None


@dataclass(frozen=True)
class ChaosScenario:
    name: str
    description: str = ""
    weather: tuple[WeatherFault, ...] = ()
    inventory: tuple[InventoryFault, ...] = ()
    delivery: tuple[DeliveryFault, ...] = ()
    latency: tuple[LatencyRule, ...] = ()
    retry: RetryConfig = field(default_factory=RetryConfig)

    @property
    def enabled(self) -> bool:
        return bool(self.weather or self.inventory or self.delivery or self.latency)

    @classmethod
    def from_dict(cls, name: str, raw: Mapping) -> "ChaosScenario":
        def build(kind, items):
            try:
                return tuple(kind(**item) for item in items or ())
            except TypeError as exc:
                raise ValueError(f"scenario '{name}': invalid {kind.__name__} rule: {exc}") from None

        scenario = cls(
            name=name,
            description=str(raw.get("description", "")),
            weather=build(WeatherFault, raw.get("weather")),
            inventory=build(InventoryFault, raw.get("inventory")),
            delivery=build(DeliveryFault, raw.get("delivery")),
            latency=build(LatencyRule, raw.get("latency")),
            retry=RetryConfig(**(raw.get("retry") or {})),
        )
        for d in scenario.delivery:
            if d.reason not in DELIVERY_FAULTS:
                raise ValueError(f"scenario '{name}': unknown delivery reason '{d.reason}' "
                                 f"(expected one of {sorted(DELIVERY_FAULTS)})")
        for rule in scenario.latency:
            if rule.service not in SERVICES:
                raise ValueError(f"scenario '{name}': unknown latency service '{rule.service}'")
        return scenario


HAPPY_PATH = ChaosScenario(name=DEFAULT_SCENARIO, description="No chaos. Every gift is delivered.")


def load_scenarios(path: str | Path) -> dict[str, ChaosScenario]:
    with Path(path).open(encoding="utf-8") as fh:
        raw = json.load(fh)
    scenarios = {name: ChaosScenario.from_dict(name, body) for name, body in raw.items()}
    scenarios.setdefault(DEFAULT_SCENARIO, HAPPY_PATH)
    return scenarios


def resolve_scenario_name(cli_name: str | None, env: Mapping[str, str]) -> str:
    if cli_name:
        return cli_name
    if env.get("SANTA_CHAOS_SCENARIO"):
        return env["SANTA_CHAOS_SCENARIO"]
    mode = (env.get("SANTA_CHAOS_MODE") or "off").strip().lower()
    if mode not in MODES:
        raise ValueError(f"unknown SANTA_CHAOS_MODE '{mode}' (expected one of {', '.join(MODES)})")
    return MODES[mode]


def select_scenario(scenarios: Mapping[str, ChaosScenario], name: str) -> ChaosScenario:
    if name not in scenarios:
        raise ValueError(f"unknown chaos scenario '{name}' (available: {', '.join(scenarios)})")
    return scenarios[name]
