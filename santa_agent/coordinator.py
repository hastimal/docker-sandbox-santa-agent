"""Santa coordinator: load -> plan -> process -> summarize."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Sequence

from .delivery import DEFAULT_STEPS
from .loader import load_gifts
from .models import DeliveryResult, GiftRequest, GiftStatus, MissionSummary
from .planner import plan_deliveries

Step = Callable[[GiftRequest], DeliveryResult]


class SantaCoordinator:
    def __init__(self, steps: Sequence[Step] = DEFAULT_STEPS, out: Callable[[str], None] = print):
        self.steps = list(steps)
        self.out = out

    def process(self, gift: GiftRequest) -> DeliveryResult:
        """Run each step in order; the first failure stops the gift."""
        result = DeliveryResult(gift_id=gift.gift_id, success=True)
        for step in self.steps:
            result = step(gift)
            if not result.success:
                break
        gift.status = GiftStatus.DELIVERED if result.success else GiftStatus.FAILED
        gift.reason = result.reason
        return result

    def run(self, gifts_file: str | Path) -> MissionSummary:
        self.out("🎅 Santa Mission Started\n")
        plan = plan_deliveries(load_gifts(gifts_file))
        summary = MissionSummary(planned=len(plan))
        self.out(f"Gifts planned: {summary.planned}\n")

        for gift in plan:
            self.out(f"🎁 {gift.gift_id} → {gift.city} → {gift.gift} (for {gift.recipient}, {gift.priority.value})")
            result = self.process(gift)
            if result.success:
                summary.delivered += 1
                self.out("✅ Delivered\n")
            else:
                summary.failed += 1
                summary.failures.append(result)
                self.out(f"❌ Failed: {result.reason or 'unknown'}\n")

        self.out("🎅 Mission Complete\n")
        self.out(f"Planned:   {summary.planned}")
        self.out(f"Delivered: {summary.delivered}")
        self.out(f"Failed:    {summary.failed}")
        self.out(f"Success:   {summary.success_rate:.0f}%")
        return summary
