"""Static checks for the provisioned Grafana dashboard (no Grafana needed)."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "observability" / "grafana" / "dashboards" / "santa-command-center.json"
DATASOURCES = {"prometheus", "tempo"}


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dash = json.loads(DASHBOARD.read_text(encoding="utf-8"))
        cls.panels = [p for p in cls.dash["panels"] if p["type"] != "row"]

    def test_identity(self):
        self.assertEqual(self.dash["uid"], "santa-command-center")
        self.assertEqual(self.dash["title"], "🎅 Santa Command Center")

    def test_unique_ids_and_layout_fits(self):
        ids = [p["id"] for p in self.dash["panels"]]
        self.assertEqual(len(ids), len(set(ids)))
        for p in self.dash["panels"]:
            g = p["gridPos"]
            self.assertLessEqual(g["x"] + g["w"], 24, p["title"])

    def test_no_overlapping_panels(self):
        cells = {}
        for p in self.dash["panels"]:
            g = p["gridPos"]
            for y in range(g["y"], g["y"] + g["h"]):
                for x in range(g["x"], g["x"] + g["w"]):
                    self.assertNotIn((x, y), cells, f"{p['title']} overlaps {cells.get((x, y))}")
                    cells[(x, y)] = p["title"]

    def test_queries_use_known_datasources_and_metrics(self):
        known = re.compile(r"\b(santa_[a-z_]+|up)\b")
        for p in self.panels:
            if p["type"] == "text":
                continue
            self.assertIn(p["datasource"]["uid"], DATASOURCES, p["title"])
            self.assertTrue(p["targets"], p["title"])
            for t in p["targets"]:
                if p["datasource"]["type"] == "prometheus":
                    self.assertTrue(known.search(t["expr"]), (p["title"], t["expr"]))

    def test_mission_scoped_queries(self):
        """Mission KPIs must be filtered by $mission so earlier runs are not mixed in."""
        for p in self.panels:
            if p["datasource"].get("type") != "prometheus" if "datasource" in p else True:
                continue
            for t in p["targets"]:
                if "santa_" in t["expr"]:
                    self.assertIn("$mission", t["expr"], (p["title"], t["expr"]))

    def test_no_hardcoded_demo_values(self):
        for p in self.panels:
            for t in p.get("targets", []):
                expr = t.get("expr", "")
                self.assertIsNone(re.search(r"vector\((?!0\))", expr), (p["title"], expr))

    def test_mission_variable_has_no_commas_in_values(self):
        var = self.dash["templating"]["list"][0]
        self.assertEqual(var["name"], "mission")
        options = var["query"].split(",")
        self.assertEqual(len(options), 2)
        self.assertTrue(all(" : " in o for o in options))


if __name__ == "__main__":
    unittest.main()
