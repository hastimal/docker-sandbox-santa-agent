"""Data models for the Santa mission."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Priority(str, Enum):
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"

    @property
    def rank(self) -> int:
        return {"high": 0, "normal": 1, "low": 2}[self.value]


class GiftStatus(str, Enum):
    PENDING = "pending"
    PLANNED = "planned"
    DELIVERED = "delivered"
    FAILED = "failed"


@dataclass
class GiftRequest:
    gift_id: str
    recipient: str
    city: str
    gift: str
    priority: Priority = Priority.NORMAL
    status: GiftStatus = GiftStatus.PENDING
    reason: str | None = None

    @classmethod
    def from_dict(cls, raw: dict) -> "GiftRequest":
        missing = [k for k in ("gift_id", "recipient", "city", "gift") if not raw.get(k)]
        if missing:
            raise ValueError(f"gift request missing fields {missing}: {raw}")
        return cls(
            gift_id=str(raw["gift_id"]),
            recipient=str(raw["recipient"]),
            city=str(raw["city"]),
            gift=str(raw["gift"]),
            priority=Priority(str(raw.get("priority", "normal")).lower()),
        )


@dataclass
class DeliveryResult:
    gift_id: str
    success: bool
    reason: str | None = None


@dataclass
class MissionSummary:
    planned: int = 0
    delivered: int = 0
    failed: int = 0
    failures: list[DeliveryResult] = field(default_factory=list)

    @property
    def success_rate(self) -> float:
        return 100.0 * self.delivered / self.planned if self.planned else 0.0
