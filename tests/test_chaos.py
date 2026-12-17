"""Deterministic chaos, retry and failure-propagation tests.

No live observability stack is needed; telemetry tests use in-memory exporters
and are skipped when OpenTelemetry is not installed. Latency uses a fake sleep.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from chaos import MODES, apply_chaos, load_scenarios, resolve_scenario_name, select_scenario
from chaos.config import ChaosScenario
from santa_agent.__main__ import main as santa_main
from santa_agent.coordinator import SantaCoordinator
from santa_agent.retry import RetryPolicy
from services import DeliveryService, InventoryService, WeatherService
from services import reasons
from telemetry import setup_telemetry

try:
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from tests.test_telemetry import CapturingMetricExporter

    HAVE_OTEL = True
except ImportError:  # pragma: no cover
    HAVE_OTEL = False

DATA = Path(__file__).resolve().parent.parent / "data"
SCENARIOS = load_scenarios(DATA / "chaos_scenarios.json")


class FakeSleep:
    def __init__(self):
        self.calls: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.calls.append(round(seconds, 4))


def run(scenario: str | ChaosScenario, obs=None, retry: RetryPolicy | None = None, sleep=None):
    sc = SCENARIOS[scenario] if isinstance(scenario, str) else scenario
    sleep = sleep or FakeSleep()
    inv, wx, dlv = apply_chaos(
        sc,
        InventoryService.from_file(DATA / "inventory.json"),
        WeatherService.from_file(DATA / "weather.json"),
        DeliveryService(),
        sleep=sleep,
    )
    policy = retry or RetryPolicy.resolve({}, sc.retry.max_retries, sc.retry.delay_ms)
    lines: list[str] = []
    coordinator = SantaCoordinator(inv, wx, dlv, out=lines.append, instrumentation=obs,
                                   retry=policy, scenario=sc.name, sleep=sleep)
    summary = coordinator.run(DATA / "gifts.json")
    return summary, lines, sleep


def totals(s):
    return (s.planned, s.delivered, s.failed, s.retries, s.delivery_attempts)


class ScenarioConfigTests(unittest.TestCase):
    def test_all_named_scenarios_present(self):
        for name in ("happy-path", "snowstorm", "toy-shortage", "delivery-outage",
                     "rate-limit", "slow-services", "christmas-chaos"):
            self.assertIn(name, SCENARIOS)

    def test_chaos_off_by_default(self):
        self.assertEqual(resolve_scenario_name(None, {}), "happy-path")
        self.assertFalse(SCENARIOS["happy-path"].enabled)

    def test_modes_and_precedence(self):
        self.assertEqual(resolve_scenario_name(None, {"SANTA_CHAOS_MODE": "weather"}), "snowstorm")
        self.assertEqual(resolve_scenario_name(None, {"SANTA_CHAOS_MODE": "mixed"}), "christmas-chaos")
        self.assertEqual(resolve_scenario_name(None, {"SANTA_CHAOS_MODE": "mixed",
                                                      "SANTA_CHAOS_SCENARIO": "rate-limit"}), "rate-limit")
        self.assertEqual(resolve_scenario_name("snowstorm", {"SANTA_CHAOS_SCENARIO": "rate-limit"}), "snowstorm")
        for scenario in MODES.values():
            self.assertIn(scenario, SCENARIOS)

    def test_invalid_config_rejected(self):
        with self.assertRaises(ValueError):
            resolve_scenario_name(None, {"SANTA_CHAOS_MODE": "explode"})
        with self.assertRaises(ValueError):
            select_scenario(SCENARIOS, "nope")
        with self.assertRaises(ValueError):
            ChaosScenario.from_dict("bad", {"delivery": [{"reason": "gremlins"}]})
        with self.assertRaises(ValueError):
            ChaosScenario.from_dict("bad", {"latency": [{"service": "sleigh", "ms": 1}]})

    def test_latency_configuration(self):
        sc = SCENARIOS["slow-services"]
        self.assertEqual({(r.service, r.ms) for r in sc.latency},
                         {("inventory", 100), ("weather", 500), ("delivery", 1000)})

    def test_custom_scenario_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.json"
            p.write_text(json.dumps({"only-dallas": {"weather": [{"city": "Dallas", "condition": "Hail"}]}}))
            loaded = load_scenarios(p)
            self.assertIn("happy-path", loaded)  # always available
            s, _, _ = run(loaded["only-dallas"])
            self.assertEqual((s.delivered, s.failed), (9, 3))


class RetryPolicyTests(unittest.TestCase):
    def test_defaults_and_overrides(self):
        self.assertEqual(RetryPolicy.resolve({}), RetryPolicy(2, 100))
        self.assertEqual(RetryPolicy.resolve({}, 4, 10), RetryPolicy(4, 10))
        self.assertEqual(RetryPolicy.resolve({"SANTA_MAX_RETRIES": "1", "SANTA_RETRY_DELAY_MS": "5"}, 4, 10),
                         RetryPolicy(1, 5))
        with self.assertRaises(ValueError):
            RetryPolicy.resolve({"SANTA_MAX_RETRIES": "-1"})

    def test_should_retry(self):
        p = RetryPolicy(max_retries=2)
        self.assertTrue(p.should_retry(True, 1))
        self.assertTrue(p.should_retry(True, 2))
        self.assertFalse(p.should_retry(True, 3))
        self.assertFalse(p.should_retry(False, 1))


class ScenarioBehaviourTests(unittest.TestCase):
    def test_happy_path_unchanged(self):
        s, lines, sleep = run("happy-path")
        self.assertEqual(totals(s), (12, 12, 0, 0, 12))
        self.assertEqual(s.chaos_injections, 0)
        self.assertEqual(sleep.calls, [])
        self.assertIn("Success Rate:      100%", "\n".join(lines))

    def test_snowstorm(self):
        s, _, _ = run("snowstorm")
        self.assertEqual(totals(s), (12, 9, 3, 0, 12))
        self.assertEqual(s.failure_reasons, {reasons.UNSAFE_WEATHER: 3})
        self.assertEqual(set(s.failures), {"GIFT-004", "GIFT-007", "GIFT-010"})

    def test_toy_shortage_not_retried(self):
        s, _, _ = run("toy-shortage")
        self.assertEqual(totals(s), (12, 10, 2, 0, 12))
        self.assertEqual(s.failures, {"GIFT-006": "inventory_unavailable", "GIFT-011": "inventory_unavailable"})

    def test_delivery_outage_retry_exhausted(self):
        s, lines, sleep = run("delivery-outage")
        # 3 Dallas gifts x 3 attempts each.
        self.assertEqual(totals(s), (12, 9, 3, 6, 18))
        self.assertEqual(s.failure_reasons, {reasons.SERVICE_UNAVAILABLE: 3})
        self.assertEqual(sleep.calls, [0.1] * 6)
        self.assertIn("❌ GIFT-008 failed: service_unavailable (after 2 retries)", "\n".join(lines))

    def test_rate_limit_recovers(self):
        s, lines, _ = run("rate-limit")
        self.assertEqual(totals(s), (12, 12, 0, 6, 18))
        self.assertEqual(s.gifts_retried, 3)
        text = "\n".join(lines)
        self.assertIn("  🚚 Attempt 1: rate_limited\n  🔄 Retry 1\n  🚚 Attempt 2: rate_limited\n"
                      "  🔄 Retry 2\n  🚚 Attempt 3: delivered\n✅ GIFT-002 delivered after 2 retries", text)

    def test_slow_services_latency_only(self):
        s, _, sleep = run("slow-services")
        self.assertEqual(totals(s), (12, 12, 0, 0, 12))
        self.assertEqual(sorted(sleep.calls), sorted([0.1] * 12 + [0.5] * 3 + [1.0]))

    def test_christmas_chaos_frozen_results(self):
        s, lines, sleep = run("christmas-chaos")
        self.assertEqual(totals(s), (12, 9, 3, 5, 17))
        self.assertEqual((s.inventory_checks, s.weather_checks, s.gifts_retried, s.chaos_injections), (12, 12, 3, 11))
        self.assertEqual(s.failures, {"GIFT-009": "service_unavailable", "GIFT-010": "unsafe_weather",
                                      "GIFT-011": "inventory_unavailable"})
        self.assertEqual(s.failure_reasons, {"inventory_unavailable": 1, "service_unavailable": 1,
                                             "unsafe_weather": 1})
        # 3 slow Dallas weather checks, 1 timeout delay, 5 retry delays.
        self.assertEqual(sorted(sleep.calls), sorted([0.25] * 3 + [0.3] + [0.1] * 5))
        text = "\n".join(lines)
        self.assertIn("✅ GIFT-002 delivered after 2 retries", text)
        self.assertIn("✅ GIFT-006 delivered after 1 retry", text)
        self.assertIn("✅ GIFT-007 delivered", text)  # storm arrives on Chicago's 3rd check
        self.assertIn("❌ GIFT-010 failed: unsafe_weather", text)
        self.assertIn("Success Rate:      75%", text)

    def test_deterministic_repeatability(self):
        def strip(lines):
            return [l for l in lines if not l.startswith("Mission Duration")]

        a, la, _ = run("christmas-chaos")
        b, lb, _ = run("christmas-chaos")
        self.assertEqual(a, b)
        self.assertEqual(strip(la), strip(lb))

    def test_retry_disabled_turns_retryable_into_failure(self):
        s, _, _ = run("rate-limit", retry=RetryPolicy(max_retries=0, delay_ms=0))
        self.assertEqual(totals(s), (12, 9, 3, 0, 12))
        self.assertEqual(s.failure_reasons, {reasons.RATE_LIMITED: 3})

    def test_non_retryable_delivery_error(self):
        sc = ChaosScenario.from_dict("x", {"delivery": [{"gift_id": "GIFT-001", "reason": "delivery_error"}]})
        s, _, _ = run(sc)
        self.assertEqual(totals(s), (12, 11, 1, 0, 12))
        self.assertEqual(s.failures, {"GIFT-001": "delivery_error"})


class FailureReasonTests(unittest.TestCase):
    def test_reasons_in_results(self):
        sc = SCENARIOS["christmas-chaos"]
        sleep = FakeSleep()
        inv, wx, dlv = apply_chaos(sc, InventoryService.from_file(DATA / "inventory.json"),
                                   WeatherService.from_file(DATA / "weather.json"), DeliveryService(), sleep)
        r = inv.check("Drone")
        self.assertEqual((r.available, r.code, r.chaos), (False, "inventory_unavailable", ("inventory_unavailable",)))
        for _ in range(2):
            self.assertTrue(wx.check("Chicago").delivery_safe)
        storm = wx.check("Chicago")
        self.assertEqual((storm.delivery_safe, storm.code, storm.condition), (False, "unsafe_weather", "Snowstorm"))
        self.assertEqual(reasons.RETRYABLE, {"rate_limited", "timeout", "service_unavailable"})

    def test_cli_list_and_unknown(self):
        import contextlib
        import io

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(santa_main(["--list-scenarios"]), 0)
            self.assertEqual(santa_main(["--scenario", "does-not-exist"]), 2)
        self.assertIn("christmas-chaos", buf.getvalue())


@unittest.skipUnless(HAVE_OTEL, "opentelemetry not installed")
class ChaosTelemetryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spans = InMemorySpanExporter()
        cls.metrics = CapturingMetricExporter()
        obs = setup_telemetry({"SANTA_TELEMETRY_ENABLED": "true"},
                              span_exporter=cls.spans, metric_exporter=cls.metrics)
        cls.summary, _, _ = run("christmas-chaos", obs=obs)
        obs.shutdown()
        cls.points = cls.metrics.points()
        cls.finished = cls.spans.get_finished_spans()

    def total(self, name, **labels):
        return sum(v for a, v, _ in self.points.get(name, []) if all(a.get(k) == x for k, x in labels.items()))

    def test_metric_increments(self):
        self.assertEqual(self.total("santa_gifts_delivered_total"), 9)
        self.assertEqual(self.total("santa_gifts_failed_total"), 3)
        self.assertEqual(self.total("santa_gifts_failed_total", reason="unsafe_weather"), 1)
        self.assertEqual(self.total("santa_delivery_retries_total"), 5)
        self.assertEqual(self.total("santa_delivery_retries_total", reason="rate_limited"), 2)
        self.assertEqual(self.total("santa_gifts_retried_total"), 3)
        self.assertEqual(self.total("santa_gifts_retried_total", outcome="failed"), 1)
        self.assertEqual(self.total("santa_delivery_attempts_total"), 17)
        self.assertEqual(self.total("santa_chaos_injections_total"), 11)
        self.assertEqual(self.total("santa_chaos_injections_total", reason="latency"), 3)
        self.assertEqual(self.total("santa_service_failures_total", service="delivery", reason="service_unavailable"), 3)
        self.assertEqual(self.total("santa_missions_total", scenario="christmas-chaos", status="partial"), 1)

    def test_retry_spans_and_status(self):
        gift = {s.attributes["gift.id"]: s for s in self.finished if s.name == "gift.process"}
        def attempts(gid):
            sid = gift[gid].context.span_id
            return sorted((s for s in self.finished if s.name == "delivery.execute" and s.parent.span_id == sid),
                          key=lambda s: s.attributes["delivery.attempt"])

        rl = attempts("GIFT-002")
        self.assertEqual([s.attributes["delivery.attempt"] for s in rl], [1, 2, 3])
        self.assertEqual([s.status.is_ok for s in rl], [False, False, True])
        self.assertEqual(rl[0].attributes["failure.reason"], "rate_limited")
        self.assertEqual(rl[0].status.description, "rate_limited")
        self.assertTrue(rl[0].attributes["chaos.injected"])
        self.assertEqual(gift["GIFT-002"].attributes["gift.retries"], 2)
        self.assertTrue(gift["GIFT-002"].status.is_ok)
        self.assertEqual(sum(1 for e in gift["GIFT-002"].events if e.name == "delivery.retry"), 2)

        out = attempts("GIFT-009")
        self.assertTrue(all(not s.status.is_ok for s in out))
        self.assertEqual(gift["GIFT-009"].attributes["gift.failure_reason"], "service_unavailable")
        self.assertFalse(gift["GIFT-009"].status.is_ok)

    def test_weather_and_mission_spans(self):
        storm = [s for s in self.finished if s.name == "weather.check" and s.attributes.get("failure.reason")]
        self.assertEqual(len(storm), 1)
        self.assertEqual(storm[0].attributes["weather.condition"], "Snowstorm")
        mission = next(s for s in self.finished if s.name == "santa.mission")
        self.assertEqual(mission.attributes["chaos.scenario"], "christmas-chaos")
        self.assertEqual(mission.attributes["mission.retries"], 5)
        self.assertFalse(mission.status.is_ok)


if __name__ == "__main__":
    unittest.main()
