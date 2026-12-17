"""Simulated delivery service: the final step for each gift."""

from __future__ import annotations

from dataclasses import dataclass

from santa_agent.models import GiftRequest

from .inventory_service import InventoryResult
from .weather_service import WeatherResult


@dataclass(frozen=True)
class DeliveryResult:
    success: bool
    gift_id: str
    city: str
    recipient: str
    delivery_status: str  # "delivered" | "skipped"
    reason: str | None = None


class DeliveryService:
    def execute(
        self, gift: GiftRequest, inventory: InventoryResult, weather: WeatherResult
    ) -> DeliveryResult:
        def result(success: bool, status: str, reason: str | None = None) -> DeliveryResult:
            return DeliveryResult(success, gift.gift_id, gift.city, gift.recipient, status, reason)

        if not inventory.available:
            return result(False, "skipped", f"inventory: {inventory.reason}")
        if not weather.delivery_safe:
            return result(False, "skipped", f"weather: {weather.reason}")
        return result(True, "delivered")
