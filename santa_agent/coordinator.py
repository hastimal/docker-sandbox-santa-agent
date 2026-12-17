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
from telemetry import NoopInstrumentation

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
        instrumentation: NoopInstrumentation | None = None,
    ):
        self.inventory = inventory
        self.weather = weather
        self.delivery = delivery
        self.out = out
        self.obs = instrumentation or NoopInstrumentation()

    def process(self, gift: GiftRequest, summary: MissionSummary) -> GiftOutcome:
        """Run one gift through inventory.check -> weather.check -> delivery.execute."""
        with self.obs.gift(gift) as gift_step:
            with self.obs.service("inventory", "check", gift.city) as s:
                inv = self.inventory.check(gift.gift)
                s.set(inventory__available=inv.available, inventory__stock_remaining=inv.stock_remaining,
                      inventory__item=inv.requested_item)
                s.result(inv.available, inv.reason)
            summary.inventory_checks += 1

            with self.obs.service("weather", "check", gift.city) as s:
                wx = self.weather.check(gift.city)
                s.set(weather__condition=wx.condition, weather__temperature=wx.temperature,
                      weather__delivery_safe=wx.delivery_safe)
                s.result(wx.delivery_safe, wx.reason)
            summary.weather_checks += 1

            with self.obs.service("delivery", "execute", gift.city) as s:
                dlv = self.delivery.execute(gift, inv, wx)
                s.set(delivery__success=dlv.success, delivery__status=dlv.delivery_status)
                s.result(dlv.success, dlv.reason)
            summary.delivery_attempts += 1

            gift.status = GiftStatus.DELIVERED if dlv.success else GiftStatus.FAILED
            gift.reason = dlv.reason
            gift_step.set(gift__status=gift.status.value, gift__failure_reason=dlv.reason)
            gift_step.result(dlv.success, dlv.reason)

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

        with self.obs.mission(summary.planned) as mission:
            for gift in plan:
                self.out(f"🎁 {gift.gift_id} → {gift.city} → {gift.gift} (for {gift.recipient}, {gift.priority.value})\n")
                self.report(self.process(gift, summary))
            mission.set(mission__gifts_delivered=summary.delivered, mission__gifts_failed=summary.failed)
            mission.result(summary.failed == 0, f"{summary.failed} gifts failed" if summary.failed else None)

        self.out("🎅 Mission Complete\n")
        self.out(f"Planned:           {summary.planned}")
        self.out(f"Delivered:         {summary.delivered}")
        self.out(f"Failed:            {summary.failed}")
        self.out(f"Success Rate:      {summary.success_rate:.0f}%\n")
        self.out(f"Inventory Checks:  {summary.inventory_checks}")
        self.out(f"Weather Checks:    {summary.weather_checks}")
        self.out(f"Delivery Attempts: {summary.delivery_attempts}")
        self.out(f"Mission Duration:  {mission.seconds * 1000:.1f} ms")
        return summary
