"""Gift delivery step.

Deterministic in this version: every valid gift is delivered. Future checks
(inventory, weather, delivery APIs, retries) plug in as additional steps.
"""

from __future__ import annotations

from typing import Callable, Protocol

from .models import DeliveryResult, GiftRequest


class DeliveryStep(Protocol):
    def __call__(self, gift: GiftRequest) -> DeliveryResult: ...


def deliver(gift: GiftRequest) -> DeliveryResult:
    return DeliveryResult(gift_id=gift.gift_id, success=True)


DEFAULT_STEPS: list[Callable[[GiftRequest], DeliveryResult]] = [deliver]
