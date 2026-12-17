"""Tests for incremental missions (MissionSession) and the game HTTP API.

The HTTP tests start the real server on an ephemeral localhost port in a
thread. Telemetry is disabled (or in-memory) and sleeps are faked, so no
observability stack is needed.
"""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from santa_agent.game_server import GameState, make_handler
from santa_agent.session import MissionSession, SessionError, available_scenarios
from telemetry import setup_telemetry
from tests.test_chaos import run as batch_run

try:
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from tests.test_telemetry import CapturingMetricExporter

    HAVE_OTEL = True
except ImportError:  # pragma: no cover
    HAVE_OTEL = False

NO_TELEMETRY = {"SANTA_TELEMETRY_ENABLED": "false"}
FROZEN = {"planned": 12, "delivered": 9, "failed": 3, "success_rate": 75,
          "attempts": 17, "retries": 5, "chaos_injections": 11}


def session(scenario="christmas-chaos", **kw) -> MissionSession:
    kw.setdefault("env", NO_TELEMETRY)
    kw.setdefault("sleep", lambda s: None)
    return MissionSession(scenario, **kw)


def play(s: MissionSession) -> list[dict]:
    steps = []
    while not s.run.done:
        steps.append(s.next())
    return steps


class MissionSessionTests(unittest.TestCase):
    def test_start_state(self):
        st = session().state()
        self.assertEqual((st["planned"], st["processed"], st["remaining"]), (12, 0, 12))
        self.assertEqual(st["next_gift"]["id"], "GIFT-001")
        self.assertEqual(len(st["stops"]), 12)
        self.assertIsNone(st["success_rate"])
        self.assertFalse(st["done"])

    def test_next_processes_exactly_one_gift(self):
        s = session()
        r = s.next()
        self.assertEqual(r["gift"]["gift"]["id"], "GIFT-001")
        self.assertEqual((r["state"]["processed"], r["state"]["delivered"]), (1, 1))
        self.assertEqual(r["state"]["next_gift"]["id"], "GIFT-002")
        self.assertTrue(any("GIFT-001" in line for line in r["log"]))

    def test_christmas_chaos_incremental_frozen_values(self):
        s = session()
        steps = play(s)
        final = steps[-1]["state"]
        self.assertEqual({k: final[k] for k in FROZEN}, FROZEN)
        self.assertTrue(final["done"] and final["finished"])
        self.assertEqual(final["failures"], {"inventory_unavailable": 1, "service_unavailable": 1, "unsafe_weather": 1})

    def test_happy_path_incremental(self):
        final = play(session("happy-path"))[-1]["state"]
        self.assertEqual((final["delivered"], final["failed"], final["attempts"], final["retries"],
                          final["chaos_injections"], final["success_rate"]), (12, 0, 12, 0, 0, 100))

    def test_matches_batch_mode(self):
        for scenario in available_scenarios():
            with self.subTest(scenario=scenario):
                batch, _, _ = batch_run(scenario)
                inc = session(scenario)
                play(inc)
                s = inc.summary
                self.assertEqual(
                    (s.planned, s.delivered, s.failed, s.delivery_attempts, s.retries, s.chaos_injections,
                     s.inventory_checks, s.weather_checks, s.failures),
                    (batch.planned, batch.delivered, batch.failed, batch.delivery_attempts, batch.retries,
                     batch.chaos_injections, batch.inventory_checks, batch.weather_checks, batch.failures))

    def test_retries_and_failures_in_gift_results(self):
        by_id = {r["gift"]["gift"]["id"]: r["gift"] for r in play(session())}
        rl = by_id["GIFT-002"]
        self.assertEqual([a["status"] for a in rl["attempts"]], ["rate_limited", "rate_limited", "delivered"])
        self.assertTrue(rl["delivered"])
        self.assertEqual(rl["retries"], 2)
        self.assertEqual([a["status"] for a in by_id["GIFT-006"]["attempts"]], ["timeout", "delivered"])
        out = by_id["GIFT-009"]
        self.assertEqual((out["delivered"], out["reason"], out["retries"]), (False, "service_unavailable", 2))
        storm = by_id["GIFT-010"]
        self.assertEqual((storm["weather"]["condition"], storm["weather"]["safe"], storm["reason"]),
                         ("Snowstorm", False, "unsafe_weather"))
        self.assertEqual(by_id["GIFT-011"]["inventory"]["code"], "inventory_unavailable")
        self.assertIn("latency", by_id["GIFT-008"]["weather"]["chaos"])

    def test_live_success_rate(self):
        rates = [r["state"]["success_rate"] for r in play(session())]
        self.assertEqual(rates[0], 100)
        self.assertEqual(rates[-1], 75)

    def test_next_after_complete_rejected(self):
        s = session("happy-path")
        play(s)
        with self.assertRaises(SessionError):
            s.next()

    def test_unknown_scenario(self):
        with self.assertRaises(ValueError):
            session("nope")

    def test_abort_marks_finished(self):
        s = session()
        s.next()
        s.abort()
        self.assertTrue(s.run.finished)
        s.abort()  # idempotent

    def test_frontend_fixture_matches_backend(self):
        """web/tests use this fixture; it must equal what the API really returns."""
        fixture = json.loads((Path(__file__).parent / "fixtures" / "christmas_chaos_steps.json").read_text())
        steps = play(session())
        self.assertEqual(len(fixture), len(steps))
        for f, r in zip(fixture, steps):
            self.assertEqual(f["gift"], r["gift"])
            self.assertEqual(f["state"], {k: r["state"][k] for k in f["state"]})


@unittest.skipUnless(HAVE_OTEL, "opentelemetry not installed")
class SessionTelemetryTests(unittest.TestCase):
    def test_same_trace_structure_as_batch(self):
        spans, metrics = InMemorySpanExporter(), CapturingMetricExporter()

        def factory(env):
            return setup_telemetry({"SANTA_TELEMETRY_ENABLED": "true"}, span_exporter=spans, metric_exporter=metrics)

        s = session(telemetry_factory=factory)
        play(s)
        finished = spans.get_finished_spans()
        counts = {}
        for sp in finished:
            counts[sp.name] = counts.get(sp.name, 0) + 1
        self.assertEqual(counts, {"santa.mission": 1, "gift.process": 12, "inventory.check": 12,
                                  "weather.check": 12, "delivery.execute": 17})
        self.assertEqual(len({sp.context.trace_id for sp in finished}), 1)
        mission = next(sp for sp in finished if sp.name == "santa.mission")
        for g in (sp for sp in finished if sp.name == "gift.process"):
            self.assertEqual(g.parent.span_id, mission.context.span_id)
        self.assertEqual(s.state()["trace_id"], format(mission.context.trace_id, "032x"))
        p = metrics.points()
        self.assertEqual(sum(v for _, v, _ in p["santa_gifts_delivered_total"]), 9)
        self.assertEqual(sum(v for _, v, _ in p["santa_delivery_retries_total"]), 5)
        statuses = {a["status"] for a, _, _ in p["santa_mission_last_run_timestamp_seconds"]}
        self.assertEqual(statuses, {"running", "partial"})

    def test_each_mission_is_a_new_instance(self):
        ids = set()
        for _ in range(2):
            spans = InMemorySpanExporter()
            s = session("happy-path", telemetry_factory=lambda env: setup_telemetry(
                {"SANTA_TELEMETRY_ENABLED": "true"}, span_exporter=spans,
                metric_exporter=CapturingMetricExporter()))
            play(s)
            ids.add(spans.get_finished_spans()[0].resource.attributes["service.instance.id"])
        self.assertEqual(len(ids), 2)


class GameApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state = GameState(session_factory=lambda sc: session(sc))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.state))
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, method, path, body=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    def j(self, *a, **kw):
        code, body = self.call(*a, **kw)
        return code, json.loads(body)

    def setUp(self):
        self.j("POST", "/api/mission/reset")

    def test_health_and_scenarios(self):
        self.assertEqual(self.j("GET", "/api/health"), (200, {"ok": True}))
        code, body = self.j("GET", "/api/scenarios")
        self.assertEqual(code, 200)
        self.assertIn("christmas-chaos", body["scenarios"])
        self.assertEqual(body["default"], "christmas-chaos")

    def test_full_mission_over_http(self):
        code, st = self.j("POST", "/api/mission/start", {"scenario": "christmas-chaos"})
        self.assertEqual((code, st["planned"]), (200, 12))
        for _ in range(12):
            code, r = self.j("POST", "/api/mission/next")
            self.assertEqual(code, 200)
        self.assertEqual({k: r["state"][k] for k in FROZEN}, FROZEN)
        code, st = self.j("GET", "/api/mission/status")
        self.assertTrue(st["done"])
        code, err = self.j("POST", "/api/mission/next")
        self.assertEqual(code, 409)

    def test_reset_and_status(self):
        self.j("POST", "/api/mission/start", {"scenario": "happy-path"})
        self.j("POST", "/api/mission/next")
        self.assertEqual(self.j("POST", "/api/mission/reset"), (200, {"active": False}))
        self.assertEqual(self.j("GET", "/api/mission/status"), (200, {"active": False}))
        self.assertEqual(self.j("POST", "/api/mission/next")[0], 409)

    def test_restart_replaces_mission(self):
        self.j("POST", "/api/mission/start", {"scenario": "christmas-chaos"})
        self.j("POST", "/api/mission/next")
        code, st = self.j("POST", "/api/mission/start", {"scenario": "christmas-chaos"})
        self.assertEqual((st["processed"], st["delivered"]), (0, 0))

    def test_input_validation(self):
        bad = [{"scenario": "nope"}, {"scenario": "../etc/passwd"}, {"scenario": 7}, {"scenario": ""}]
        for body in bad:
            with self.subTest(body=body):
                self.assertEqual(self.j("POST", "/api/mission/start", body)[0], 400)
        self.assertEqual(self.j("POST", "/api/mission/start", raw=b"not json")[0], 400)
        self.assertEqual(self.j("POST", "/api/mission/start", raw=b"[1,2]")[0], 400)
        self.assertEqual(self.j("POST", "/api/mission/start", raw=b"x" * 5000)[0], 400)
        self.assertEqual(self.j("POST", "/api/unknown")[0], 404)
        self.assertEqual(self.call("DELETE", "/api/mission/reset")[0], 405)

    def test_default_scenario_is_christmas_chaos(self):
        code, st = self.j("POST", "/api/mission/start", {})
        self.assertEqual(st["scenario"], "christmas-chaos")

    def test_static_files_and_traversal(self):
        code, body = self.call("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn(b"Santa", body)
        self.assertEqual(self.call("GET", "/app.js")[0], 200)
        self.assertEqual(self.call("GET", "/../README.md")[0], 404)
        self.assertEqual(self.call("GET", "/%2e%2e/README.md")[0], 404)


if __name__ == "__main__":
    unittest.main()
