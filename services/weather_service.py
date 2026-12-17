"""Simulated weather service backed by a static JSON city file."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .reasons import UNSAFE_WEATHER


@dataclass(frozen=True)
class WeatherResult:
    city: str
    condition: str
    temperature: int | None
    delivery_safe: bool
    reason: str | None = None
    code: str | None = None
    chaos: tuple[str, ...] = ()


class WeatherService:
    def __init__(self, cities: dict[str, dict]):
        self._cities = cities

    @classmethod
    def from_file(cls, path: str | Path) -> "WeatherService":
        with Path(path).open(encoding="utf-8") as fh:
            return cls(json.load(fh))

    def check(self, city: str, gift_id: str | None = None) -> WeatherResult:
        data = self._cities.get(city)
        if data is None:
            return WeatherResult(city, "Unknown", None, False, "no weather data for city", UNSAFE_WEATHER)
        safe = bool(data.get("delivery_safe", False))
        condition = str(data.get("condition", "Unknown"))
        return WeatherResult(
            city=city,
            condition=condition,
            temperature=data.get("temperature_f"),
            delivery_safe=safe,
            reason=None if safe else data.get("reason") or f"unsafe weather: {condition}",
            code=None if safe else UNSAFE_WEATHER,
        )
