"""Delivery planning: decide the order in which gifts are delivered."""

from __future__ import annotations

from .models import GiftRequest, GiftStatus


def plan_deliveries(gifts: list[GiftRequest]) -> list[GiftRequest]:
    """Return gifts in delivery order (priority first, then gift_id).

    Deterministic so every run produces the same plan.
    """
    plan = sorted(gifts, key=lambda g: (g.priority.rank, g.gift_id))
    for gift in plan:
        gift.status = GiftStatus.PLANNED
    return plan
