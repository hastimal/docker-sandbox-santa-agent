"""Simulated delivery service: the final step for each gift."""

from __future__ import annotations

from dataclasses import dataclass

from santa_agent.models import GiftRequest

from .inventory_service import InventoryResult
from .reasons import is_retryable
from .weather_service import WeatherResult


@dataclass(frozen=True)
class DeliveryResult:
    success: bool
    gift_id: str
    city: str
    recipient: str
    delivery_status: str  # "delivered" | "skipped" | a failure code such as "rate_limited"
    reason: str | None = None
    code: str | None = None
    retryable: bool = False
    attempt: int = 1
    chaos: tuple[str, ...] = ()


class DeliveryService:
    def execute(
        self, gift: GiftRequest, inventory: InventoryResult, weather: WeatherResult, attempt: int = 1
    ) -> DeliveryResult:
        def result(success: bool, status: str, reason: str | None = None, code: str | None = None) -> DeliveryResult:
            return DeliveryResult(success, gift.gift_id, gift.city, gift.recipient, status, reason, code,
                                  retryable=is_retryable(code), attempt=attempt)

        if not inventory.available:
            return result(False, "skipped", f"inventory: {inventory.reason}", inventory.code)
        if not weather.delivery_safe:
            return result(False, "skipped", f"weather: {weather.reason}", weather.code)
        return result(True, "delivered")
