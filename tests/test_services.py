"""Deterministic tests for services and the Santa workflow.

Run:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from santa_agent.coordinator import SantaCoordinator
from santa_agent.models import GiftRequest, GiftStatus
from services import DeliveryService, InventoryService, WeatherService

DATA = Path(__file__).resolve().parent.parent / "data"


def gift(item="LEGO Set", city="Austin", gid="T-1") -> GiftRequest:
    return GiftRequest(gift_id=gid, recipient="Test", city=city, gift=item)


def coordinator(inventory=None, weather=None) -> SantaCoordinator:
    return SantaCoordinator(
        inventory=inventory or InventoryService.from_file(DATA / "inventory.json"),
        weather=weather or WeatherService.from_file(DATA / "weather.json"),
        delivery=DeliveryService(),
        out=lambda *_: None,
    )


class InventoryTests(unittest.TestCase):
    def test_lookup_reserves_stock(self):
        inv = InventoryService({"LEGO Set": 2})
        r = inv.check("LEGO Set")
        self.assertTrue(r.available)
        self.assertEqual((r.requested_item, r.stock_remaining), ("LEGO Set", 1))

    def test_out_of_stock(self):
        r = InventoryService({"Coal": 0}).check("Coal")
        self.assertFalse(r.available)
        self.assertEqual(r.reason, "out of stock")

    def test_unknown_item(self):
        r = InventoryService({}).check("Pony")
        self.assertFalse(r.available)
        self.assertIn("not carried", r.reason)

    def test_stock_runs_out(self):
        inv = InventoryService({"Sled": 1})
        self.assertTrue(inv.check("Sled").available)
        self.assertFalse(inv.check("Sled").available)


class WeatherTests(unittest.TestCase):
    def test_lookup(self):
        r = WeatherService.from_file(DATA / "weather.json").check("Chicago")
        self.assertEqual((r.city, r.condition, r.delivery_safe), ("Chicago", "Snow", True))
        self.assertIsNone(r.reason)

    def test_unsafe_city(self):
        r = WeatherService({"Austin": {"condition": "Blizzard", "delivery_safe": False}}).check("Austin")
        self.assertFalse(r.delivery_safe)
        self.assertIn("Blizzard", r.reason)

    def test_unknown_city(self):
        r = WeatherService({}).check("Atlantis")
        self.assertFalse(r.delivery_safe)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.ok_inv = InventoryService({"LEGO Set": 1}).check("LEGO Set")
        self.ok_wx = WeatherService({"Austin": {"condition": "Clear", "delivery_safe": True}}).check("Austin")

    def test_success(self):
        r = DeliveryService().execute(gift(), self.ok_inv, self.ok_wx)
        self.assertTrue(r.success)
        self.assertEqual((r.gift_id, r.city, r.recipient, r.delivery_status), ("T-1", "Austin", "Test", "delivered"))

    def test_unavailable_inventory(self):
        bad_inv = InventoryService({}).check("LEGO Set")
        r = DeliveryService().execute(gift(), bad_inv, self.ok_wx)
        self.assertFalse(r.success)
        self.assertEqual(r.delivery_status, "skipped")
        self.assertTrue(r.reason.startswith("inventory:"))

    def test_unsafe_weather(self):
        bad_wx = WeatherService({"Austin": {"condition": "Ice", "delivery_safe": False}}).check("Austin")
        r = DeliveryService().execute(gift(), self.ok_inv, bad_wx)
        self.assertFalse(r.success)
        self.assertTrue(r.reason.startswith("weather:"))


class MissionTests(unittest.TestCase):
    def test_standard_mission_all_delivered(self):
        s = coordinator().run(DATA / "gifts.json")
        self.assertEqual((s.planned, s.delivered, s.failed), (12, 12, 0))
        self.assertEqual((s.inventory_checks, s.weather_checks, s.delivery_attempts), (12, 12, 12))
        self.assertEqual(s.success_rate, 100.0)

    def test_mission_totals_with_failures(self):
        # Chicago unsafe (3 gifts) + Drone out of stock (1 Austin gift) -> 4 failures.
        wx = json.loads((DATA / "weather.json").read_text())
        wx["Chicago"] = {"condition": "Blizzard", "delivery_safe": False}
        stock = json.loads((DATA / "inventory.json").read_text())
        stock["Drone"] = 0
        s = coordinator(InventoryService(stock), WeatherService(wx)).run(DATA / "gifts.json")
        self.assertEqual((s.planned, s.delivered, s.failed), (12, 8, 4))
        self.assertEqual((s.inventory_checks, s.weather_checks, s.delivery_attempts), (12, 12, 12))
        self.assertAlmostEqual(s.success_rate, 100 * 8 / 12)
        self.assertEqual(set(s.failures), {"GIFT-004", "GIFT-007", "GIFT-010", "GIFT-011"})

    def test_gift_status_updated(self):
        c = coordinator(InventoryService({}))
        g = gift()
        from santa_agent.models import MissionSummary
        c.process(g, MissionSummary(planned=1))
        self.assertEqual(g.status, GiftStatus.FAILED)


if __name__ == "__main__":
    unittest.main()
