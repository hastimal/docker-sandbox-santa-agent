"""Simulated inventory service backed by a static JSON stock file."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .reasons import INVENTORY_UNAVAILABLE


@dataclass(frozen=True)
class InventoryResult:
    available: bool
    requested_item: str
    stock_remaining: int
    reason: str | None = None
    code: str | None = None          # machine-readable failure reason
    chaos: tuple[str, ...] = ()      # chaos injections applied to this call


class InventoryService:
    """Tracks stock in memory; each successful reservation decrements it."""

    def __init__(self, stock: dict[str, int]):
        self._stock = {str(k): int(v) for k, v in stock.items()}

    @classmethod
    def from_file(cls, path: str | Path) -> "InventoryService":
        with Path(path).open(encoding="utf-8") as fh:
            return cls(json.load(fh))

    def stock_of(self, item: str) -> int:
        return self._stock.get(item, 0)

    def set_stock(self, item: str, units: int) -> None:
        self._stock[item] = int(units)

    def check(self, item: str, city: str | None = None, gift_id: str | None = None) -> InventoryResult:
        """Check availability and reserve one unit if in stock."""
        if item not in self._stock:
            return InventoryResult(False, item, 0, "item not carried in inventory", INVENTORY_UNAVAILABLE)
        remaining = self._stock[item]
        if remaining <= 0:
            return InventoryResult(False, item, 0, "out of stock", INVENTORY_UNAVAILABLE)
        self._stock[item] = remaining - 1
        return InventoryResult(True, item, remaining - 1)
