"""Simulated inventory service backed by a static JSON stock file."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class InventoryResult:
    available: bool
    requested_item: str
    stock_remaining: int
    reason: str | None = None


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

    def check(self, item: str) -> InventoryResult:
        """Check availability and reserve one unit if in stock."""
        if item not in self._stock:
            return InventoryResult(False, item, 0, "item not carried in inventory")
        remaining = self._stock[item]
        if remaining <= 0:
            return InventoryResult(False, item, 0, "out of stock")
        self._stock[item] = remaining - 1
        return InventoryResult(True, item, remaining - 1)
