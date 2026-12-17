"""Chaos injector: wraps the real services and applies a scenario's rules.

The wrappers keep the service interfaces, so the coordinator does not know
whether chaos is active. Every injected effect is listed in the result's
`chaos` field (e.g. ("latency",) or ("unsafe_weather",)) so it can be counted.
"""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Callable

from services import DeliveryService, InventoryService, WeatherService
from services.delivery_service import DeliveryResult
from services.inventory_service import InventoryResult
from services.reasons import UNSAFE_WEATHER, is_retryable
from services.weather_service import WeatherResult

from .config import ChaosScenario

Sleep = Callable[[float], None]


def _latency(scenario: ChaosScenario, sleep: Sleep, service: str, city=None, gift_id=None) -> tuple[str, ...]:
    total = sum(r.ms for r in scenario.latency if r.matches(service, city, gift_id))
    if total:
        sleep(total / 1000)
        return ("latency",)
    return ()


class ChaosInventoryService:
    def __init__(self, inner: InventoryService, scenario: ChaosScenario, sleep: Sleep = time.sleep):
        self.inner, self.scenario, self.sleep = inner, scenario, sleep
        self._overridden = {f.item for f in scenario.inventory}
        for fault in scenario.inventory:
            inner.set_stock(fault.item, fault.stock)

    def check(self, item: str, city: str | None = None, gift_id: str | None = None) -> InventoryResult:
        chaos = _latency(self.scenario, self.sleep, "inventory", city, gift_id)
        result = self.inner.check(item)
        if item in self._overridden and not result.available:
            chaos += (result.code,)
        return replace(result, chaos=chaos) if chaos else result


class ChaosWeatherService:
    def __init__(self, inner: WeatherService, scenario: ChaosScenario, sleep: Sleep = time.sleep):
        self.inner, self.scenario, self.sleep = inner, scenario, sleep
        self._checks: dict[str, int] = {}

    def check(self, city: str, gift_id: str | None = None) -> WeatherResult:
        chaos = _latency(self.scenario, self.sleep, "weather", city, gift_id)
        self._checks[city] = n = self._checks.get(city, 0) + 1
        result = self.inner.check(city)
        for fault in self.scenario.weather:
            if fault.city == city and n >= fault.from_check:
                reason = None if fault.delivery_safe else fault.reason or f"unsafe weather: {fault.condition}"
                result = WeatherResult(
                    city=city,
                    condition=fault.condition,
                    temperature=fault.temperature_f if fault.temperature_f is not None else result.temperature,
                    delivery_safe=fault.delivery_safe,
                    reason=reason,
                    code=None if fault.delivery_safe else UNSAFE_WEATHER,
                )
                chaos += (UNSAFE_WEATHER if not fault.delivery_safe else "weather_override",)
                break
        return replace(result, chaos=chaos) if chaos else result


class ChaosDeliveryService:
    def __init__(self, inner: DeliveryService, scenario: ChaosScenario, sleep: Sleep = time.sleep):
        self.inner, self.scenario, self.sleep = inner, scenario, sleep

    def execute(self, gift, inventory, weather, attempt: int = 1) -> DeliveryResult:
        chaos = _latency(self.scenario, self.sleep, "delivery", gift.city, gift.gift_id)
        if inventory.available and weather.delivery_safe:
            for fault in self.scenario.delivery:
                if fault.matches(gift.gift_id, gift.city) and fault.fails(attempt):
                    if fault.latency_ms:
                        self.sleep(fault.latency_ms / 1000)
                    return DeliveryResult(
                        success=False, gift_id=gift.gift_id, city=gift.city, recipient=gift.recipient,
                        delivery_status=fault.reason, reason=f"delivery: {fault.reason}", code=fault.reason,
                        retryable=is_retryable(fault.reason), attempt=attempt, chaos=chaos + (fault.reason,),
                    )
        result = self.inner.execute(gift, inventory, weather, attempt=attempt)
        return replace(result, chaos=chaos) if chaos else result


def apply_chaos(
    scenario: ChaosScenario,
    inventory: InventoryService,
    weather: WeatherService,
    delivery: DeliveryService,
    sleep: Sleep = time.sleep,
):
    """Return (inventory, weather, delivery), wrapped only when the scenario injects something."""
    if not scenario.enabled:
        return inventory, weather, delivery
    return (
        ChaosInventoryService(inventory, scenario, sleep),
        ChaosWeatherService(weather, scenario, sleep),
        ChaosDeliveryService(delivery, scenario, sleep),
    )
