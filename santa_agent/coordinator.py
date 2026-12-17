"""Santa coordinator: load -> plan -> (inventory, weather, delivery) per gift -> summary."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from services import (
    DeliveryResult,
    DeliveryService,
    InventoryResult,
    InventoryService,
    WeatherResult,
    WeatherService,
)

from .loader import load_gifts
from .models import GiftRequest, GiftStatus, MissionSummary
from .planner import plan_deliveries


@dataclass(frozen=True)
class GiftOutcome:
    gift: GiftRequest
    inventory: InventoryResult
    weather: WeatherResult
    delivery: DeliveryResult


class SantaCoordinator:
    def __init__(
        self,
        inventory: InventoryService,
        weather: WeatherService,
        delivery: DeliveryService,
        out: Callable[[str], None] = print,
    ):
        self.inventory = inventory
        self.weather = weather
        self.delivery = delivery
        self.out = out

    def process(self, gift: GiftRequest, summary: MissionSummary) -> GiftOutcome:
        """Run one gift through inventory.check -> weather.check -> delivery.execute."""
        inv = self.inventory.check(gift.gift)
        summary.inventory_checks += 1
        wx = self.weather.check(gift.city)
        summary.weather_checks += 1
        dlv = self.delivery.execute(gift, inv, wx)
        summary.delivery_attempts += 1

        gift.status = GiftStatus.DELIVERED if dlv.success else GiftStatus.FAILED
        gift.reason = dlv.reason
        if dlv.success:
            summary.delivered += 1
        else:
            summary.failed += 1
            summary.failures[gift.gift_id] = dlv.reason or "unknown"
        return GiftOutcome(gift, inv, wx, dlv)

    def report(self, o: GiftOutcome) -> None:
        inv = "available" if o.inventory.available else f"unavailable ({o.inventory.reason})"
        wx = o.weather.condition + ("" if o.weather.delivery_safe else f" — unsafe ({o.weather.reason})")
        self.out(f"  📦 Inventory: {inv}")
        self.out(f"  🌤  Weather: {wx}")
        self.out(f"  🚚 Delivery: {o.delivery.delivery_status}\n")
        if o.delivery.success:
            self.out(f"✅ {o.gift.gift_id} delivered\n")
        else:
            self.out(f"❌ {o.gift.gift_id} failed: {o.delivery.reason}\n")

    def run(self, gifts_file: str | Path) -> MissionSummary:
        self.out("🎅 Santa Mission Started\n")
        plan = plan_deliveries(load_gifts(gifts_file))
        summary = MissionSummary(planned=len(plan))
        self.out(f"Gifts planned: {summary.planned}\n")

        for gift in plan:
            self.out(f"🎁 {gift.gift_id} → {gift.city} → {gift.gift} (for {gift.recipient}, {gift.priority.value})\n")
            self.report(self.process(gift, summary))

        self.out("🎅 Mission Complete\n")
        self.out(f"Planned:           {summary.planned}")
        self.out(f"Delivered:         {summary.delivered}")
        self.out(f"Failed:            {summary.failed}")
        self.out(f"Success Rate:      {summary.success_rate:.0f}%\n")
        self.out(f"Inventory Checks:  {summary.inventory_checks}")
        self.out(f"Weather Checks:    {summary.weather_checks}")
        self.out(f"Delivery Attempts: {summary.delivery_attempts}")
        return summary
