"""Santa coordinator: load -> plan -> (inventory, weather, delivery with retries) per gift -> summary."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from services import DeliveryResult, InventoryResult, WeatherResult
from telemetry import NoopInstrumentation

from .loader import load_gifts
from .models import GiftRequest, GiftStatus, MissionSummary
from .planner import plan_deliveries
from .retry import RetryPolicy

WEATHER_ICONS = {"clear": "🌤", "rain": "🌧", "windy": "💨", "snow": "🌨", "snowstorm": "❄️", "blizzard": "❄️"}


@dataclass
class GiftOutcome:
    gift: GiftRequest
    inventory: InventoryResult
    weather: WeatherResult
    attempts: list[DeliveryResult] = field(default_factory=list)

    @property
    def delivery(self) -> DeliveryResult:
        return self.attempts[-1]

    @property
    def retries(self) -> int:
        return len(self.attempts) - 1


class SantaCoordinator:
    def __init__(
        self,
        inventory,
        weather,
        delivery,
        out: Callable[[str], None] = print,
        instrumentation: NoopInstrumentation | None = None,
        retry: RetryPolicy | None = None,
        scenario: str = "happy-path",
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.inventory = inventory
        self.weather = weather
        self.delivery = delivery
        self.out = out
        self.obs = instrumentation or NoopInstrumentation()
        self.retry = retry or RetryPolicy()
        self.scenario = scenario
        self.sleep = sleep

    def _chaos(self, service: str, city: str, result, summary: MissionSummary, step) -> None:
        if result.chaos:
            step.set(chaos__injected=True, chaos__effects=",".join(result.chaos))
            for effect in result.chaos:
                summary.chaos_injections += 1
                self.obs.chaos(service, effect, city)

    def process(self, gift: GiftRequest, summary: MissionSummary) -> GiftOutcome:
        """Run one gift through inventory.check -> weather.check -> delivery.execute (with retries)."""
        with self.obs.gift(gift) as gift_step:
            with self.obs.service("inventory", "check", gift.city) as s:
                inv = self.inventory.check(gift.gift, city=gift.city, gift_id=gift.gift_id)
                s.set(inventory__available=inv.available, inventory__stock_remaining=inv.stock_remaining,
                      inventory__item=inv.requested_item, failure__reason=inv.code)
                s.result(inv.available, inv.code)
                self._chaos("inventory", gift.city, inv, summary, s)
            summary.inventory_checks += 1

            with self.obs.service("weather", "check", gift.city) as s:
                wx = self.weather.check(gift.city, gift_id=gift.gift_id)
                s.set(weather__condition=wx.condition, weather__temperature=wx.temperature,
                      weather__delivery_safe=wx.delivery_safe, failure__reason=wx.code)
                s.result(wx.delivery_safe, wx.code)
                self._chaos("weather", gift.city, wx, summary, s)
            summary.weather_checks += 1

            outcome = GiftOutcome(gift, inv, wx)
            attempt = 0
            while True:
                attempt += 1
                with self.obs.service("delivery", "execute", gift.city, attempt=attempt) as s:
                    dlv = self.delivery.execute(gift, inv, wx, attempt=attempt)
                    s.set(delivery__success=dlv.success, delivery__status=dlv.delivery_status,
                          delivery__attempt=attempt, delivery__retryable=dlv.retryable, failure__reason=dlv.code)
                    s.result(dlv.success, dlv.code)
                    self._chaos("delivery", gift.city, dlv, summary, s)
                summary.delivery_attempts += 1
                outcome.attempts.append(dlv)
                if dlv.success or not self.retry.should_retry(dlv.retryable, attempt):
                    break
                summary.retries += 1
                self.obs.retry(gift.city, dlv.code)
                self.sleep(self.retry.delay_ms / 1000)

            gift.status = GiftStatus.DELIVERED if dlv.success else GiftStatus.FAILED
            gift.reason = dlv.code
            gift_step.set(gift__status=gift.status.value, gift__failure_reason=dlv.code,
                          gift__attempts=len(outcome.attempts), gift__retries=outcome.retries)
            gift_step.retries = outcome.retries
            gift_step.result(dlv.success, dlv.code)

        if outcome.retries:
            summary.gifts_retried += 1
        if dlv.success:
            summary.delivered += 1
        else:
            summary.failed += 1
            summary.failures[gift.gift_id] = dlv.code or "unknown"
        return outcome

    def report(self, o: GiftOutcome) -> None:
        inv = "available" if o.inventory.available else f"unavailable — {o.inventory.code}"
        icon = WEATHER_ICONS.get(o.weather.condition.lower(), "🌤")
        wx = o.weather.condition + ("" if o.weather.delivery_safe else f" / unsafe — {o.weather.code}")
        slow = {"inventory": o.inventory, "weather": o.weather}
        self.out(f"  📦 Inventory: {inv}" + (" 🐢" if "latency" in slow["inventory"].chaos else ""))
        self.out(f"  {icon} Weather: {wx}" + (" 🐢" if "latency" in slow["weather"].chaos else ""))
        if len(o.attempts) == 1:
            d = o.delivery
            self.out(f"  🚚 Delivery: {d.delivery_status}" + (" 🐢" if "latency" in d.chaos else ""))
        else:
            for i, d in enumerate(o.attempts, start=1):
                self.out(f"  🚚 Attempt {i}: {d.delivery_status}")
                if i < len(o.attempts):
                    self.out(f"  🔄 Retry {i}")
        plural = "retry" if o.retries == 1 else "retries"
        if o.delivery.success:
            suffix = f" after {o.retries} {plural}" if o.retries else ""
            self.out(f"✅ {o.gift.gift_id} delivered{suffix}\n")
        else:
            suffix = f" (after {o.retries} {plural})" if o.retries else ""
            self.out(f"❌ {o.gift.gift_id} failed: {o.delivery.code}{suffix}\n")

    # A mission can run all at once (run) or one gift at a time (begin / step /
    # finish), e.g. driven by the game. Both paths use the same code below.
    def begin(self, gifts_file: str | Path, live: bool = False) -> "MissionRun":
        self.out("🎅 Santa Mission Started" + (f" — Scenario: {self.scenario}" if self.scenario != "happy-path" else "") + "\n")
        plan = plan_deliveries(load_gifts(gifts_file))
        summary = MissionSummary(planned=len(plan), scenario=self.scenario)
        self.out(f"Gifts planned: {summary.planned}\n")
        mission = self.obs.start_mission(summary.planned, self.scenario, live=live)
        return MissionRun(plan=plan, summary=summary, mission=mission)

    def step(self, run: "MissionRun") -> GiftOutcome:
        """Process the next planned gift of an open mission."""
        if run.done:
            raise RuntimeError("mission has no gifts left")
        gift = run.plan[run.index]
        with self.obs.active(run.mission):
            self.out(f"🎁 {gift.gift_id} → {gift.city} → {gift.gift} (for {gift.recipient}, {gift.priority.value})")
            outcome = self.process(gift, run.summary)
            self.report(outcome)
        run.index += 1
        return outcome

    def finish(self, run: "MissionRun", status: str | None = None) -> MissionSummary:
        """Close the mission span, record mission metrics and print the summary."""
        if run.finished:
            return run.summary
        summary, mission = run.summary, run.mission
        mission.set(mission__gifts_delivered=summary.delivered, mission__gifts_failed=summary.failed,
                    mission__retries=summary.retries, mission__chaos_injections=summary.chaos_injections,
                    mission__status=status)
        if status == "aborted":
            mission.result(False, f"aborted after {run.index} of {summary.planned} gifts")
        else:
            mission.result(summary.failed == 0, f"{summary.failed} gifts failed" if summary.failed else None)
        self.obs.finish_mission(mission)
        run.finished = True
        run.seconds = mission.seconds

        self.out("🎅 Mission Complete\n")
        self.out(f"Planned:           {summary.planned}")
        self.out(f"Delivered:         {summary.delivered}")
        self.out(f"Failed:            {summary.failed}")
        self.out(f"Success Rate:      {summary.success_rate:.0f}%\n")
        self.out(f"Inventory Checks:  {summary.inventory_checks}")
        self.out(f"Weather Checks:    {summary.weather_checks}")
        self.out(f"Delivery Attempts: {summary.delivery_attempts}")
        self.out(f"Retries:           {summary.retries}")
        if summary.chaos_injections:
            self.out(f"Chaos Injections:  {summary.chaos_injections}")
        self.out(f"Mission Duration:  {mission.seconds * 1000:.1f} ms")
        if summary.failures:
            self.out("\nFailures:")
            for code, count in summary.failure_reasons.items():
                self.out(f"  {code:<22} {count}")
        return summary

    def run(self, gifts_file: str | Path) -> MissionSummary:
        run = self.begin(gifts_file)
        try:
            while not run.done:
                self.step(run)
        finally:
            if not run.finished and not run.done:
                self.finish(run, status="aborted")
        return self.finish(run)


@dataclass
class MissionRun:
    """State of one mission: the plan, running totals and the open mission span."""

    plan: list[GiftRequest]
    summary: MissionSummary
    mission: object
    index: int = 0
    finished: bool = False
    seconds: float = 0.0

    @property
    def done(self) -> bool:
        return self.index >= len(self.plan)

    @property
    def next_gift(self) -> GiftRequest | None:
        return None if self.done else self.plan[self.index]
